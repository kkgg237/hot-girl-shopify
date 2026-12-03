"""Background invoice parsing jobs for the Streamlit UI.

Transcribing an invoice takes 1-2 minutes. Running it inside a Streamlit
script run froze the page, and a refresh threw the work away. Instead the UI
calls `start_job()`, which runs transcribe.transcribe() on a daemon thread
inside the Streamlit server process, and polls `get_job()` / `list_jobs()`
to draw progress.

Job state is written to disk (buyee/state/parse_jobs/<id>.json, gitignored)
on every progress step, so it survives page refreshes and is visible from any
browser tab. A job that was running when the server restarted is reported as
"interrupted" (the thread died with the old process).
"""
from __future__ import annotations

import json
import os
import threading
import time
import traceback
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

BASE = Path(__file__).parent
OUTPUT = BASE / "output"
JOBS_DIR = BASE / "buyee" / "state" / "parse_jobs"
LOG_PATH = BASE / "logs" / "parse_jobs.log"

ACTIVE_STATES = ("queued", "running")

# Re-entrant: start_job() holds it while list_jobs() -> get_job() may write.
_lock = threading.RLock()


# ---------------------------------------------------------------------------
# Job records
# ---------------------------------------------------------------------------

def _path(job_id: str) -> Path:
    return JOBS_DIR / f"{job_id}.json"


def _write(job: dict) -> None:
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    job["updated_at"] = time.time()
    tmp = _path(job["id"]).with_suffix(".tmp")
    tmp.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(_path(job["id"]))  # atomic: readers never see a half-written file


def _update(job_id: str, **fields) -> None:
    with _lock:
        job = _read(job_id) or {"id": job_id}
        job.update(fields)
        _write(job)


def _read(job_id: str) -> Optional[dict]:
    try:
        return json.loads(_path(job_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def get_job(job_id: str) -> Optional[dict]:
    job = _read(job_id)
    if job and job.get("state") in ACTIVE_STATES and job.get("pid") != os.getpid():
        # Started by a previous server process that has since exited.
        job["state"] = "interrupted"
        job["error"] = "The app restarted while this invoice was being parsed. Start it again."
        with _lock:
            _write(job)
    return job


def list_jobs(max_age_hours: float = 12) -> list[dict]:
    """Recent jobs, newest first."""
    if not JOBS_DIR.exists():
        return []
    cutoff = time.time() - max_age_hours * 3600
    jobs = []
    for p in JOBS_DIR.glob("*.json"):
        job = get_job(p.stem)
        if job and job.get("started_at", 0) >= cutoff:
            jobs.append(job)
    return sorted(jobs, key=lambda j: j.get("started_at", 0), reverse=True)


def active_job_for(file_name: str) -> Optional[dict]:
    for job in list_jobs():
        if job.get("file_name") == file_name and job.get("state") in ACTIVE_STATES:
            return job
    return None


def dismiss(job_id: str) -> None:
    try:
        _path(job_id).unlink()
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------

def start_job(pdf_path: Path, fetch_photos: bool = True) -> str:
    """Start parsing `pdf_path` in the background and return the job id.

    If the same file is already being parsed, returns that job instead of
    starting a duplicate (double-clicks, two open tabs).
    """
    pdf_path = Path(pdf_path)
    with _lock:
        existing = active_job_for(pdf_path.name)
        if existing:
            return existing["id"]
        job_id = f"{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"
        _write({
            "id": job_id,
            "file_name": pdf_path.name,
            "file_path": str(pdf_path),
            "output": f"{pdf_path.stem}.json",
            "state": "queued",
            "step": "Starting",
            "detail": None,
            "started_at": time.time(),
            "finished_at": None,
            "error": None,
            "pid": os.getpid(),
        })
    t = threading.Thread(target=_run, args=(job_id, pdf_path, fetch_photos),
                         name=f"parse-{job_id}", daemon=True)
    t.start()
    return job_id


def _run(job_id: str, pdf_path: Path, fetch_photos: bool) -> None:
    import anthropic
    from transcribe import transcribe

    def progress(step: str, detail: Optional[str] = None) -> None:
        _update(job_id, state="running", step=step, detail=detail)

    try:
        progress("Starting")
        client = anthropic.Anthropic(timeout=180.0, max_retries=2)
        invoice = transcribe(pdf_path, client, progress=progress)

        progress("Saving")
        out = OUTPUT / f"{pdf_path.stem}.json"
        out.write_text(
            json.dumps(invoice.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        note = None
        if fetch_photos:
            note = _fetch_photos(job_id, invoice, out)
        _update(job_id, state="done", step="Done", detail=note,
                n_items=len(invoice.items), finished_at=time.time())
    except Exception as e:  # noqa: BLE001 — every failure must land in the job record
        _log(job_id, pdf_path, e)
        _update(job_id, state="failed", step="Failed", error=friendly_error(e),
                finished_at=time.time())


def _fetch_photos(job_id: str, invoice, out: Path) -> Optional[str]:
    """Best-effort first-photo fetch for Buyee items. Never fails the job."""
    try:
        from buyee.photo_scraper import fetch_invoice_photos, is_eligible
        eligible = sum(1 for it in invoice.items if is_eligible(it.source_id))
        if not eligible:
            return None
        _update(job_id, step="Fetching photos", detail=f"{eligible} item(s)")
        stats = fetch_invoice_photos(out)
        return f"Photos: {stats['downloaded']} new, {stats['skipped_existing']} cached."
    except Exception:  # noqa: BLE001
        return "Photos couldn't be fetched (the invoice itself is fine)."


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------

def friendly_error(e: Exception) -> str:
    """One-line, plain-English reason. Full traceback goes to logs/parse_jobs.log."""
    try:
        import anthropic
    except ImportError:  # pragma: no cover
        anthropic = None

    if anthropic is not None:
        if isinstance(e, anthropic.APITimeoutError):
            return "Claude took too long to respond. Try again."
        if isinstance(e, anthropic.APIConnectionError):
            return "Couldn't reach Claude (network problem). Try again in a moment."
        if isinstance(e, anthropic.AuthenticationError):
            return "The Anthropic API key was rejected. Check ANTHROPIC_API_KEY in .env."
        if isinstance(e, anthropic.RateLimitError):
            return "Hit the Anthropic rate limit. Wait a minute and try again."
        if isinstance(e, anthropic.APIStatusError):
            if e.status_code in (529, 503) or "overloaded" in str(e).lower():
                return "Claude is overloaded right now. Try again in a minute."
            if e.status_code == 400 and "too large" in str(e).lower():
                return "This file is too large for Claude. Split the PDF and upload the parts."
            return f"Claude returned an error (HTTP {e.status_code}). Try again; if it repeats, check logs/parse_jobs.log."

    msg = str(e)
    if "declined to transcribe" in msg:
        return "Claude declined to read this invoice. Try again; if it repeats, check it's the right PDF."
    if "truncated" in msg.lower():
        return ("This invoice has too many items to read in one go. "
                "Split the PDF into two halves and upload each.")
    if "didn't match Invoice schema" in msg or isinstance(e, json.JSONDecodeError):
        return ("Claude's reply couldn't be read as an invoice. Trying again usually works; "
                "details are in logs/parse_jobs.log.")
    if isinstance(e, ValueError) and "Unsupported file type" in msg:
        return msg
    return f"Parsing failed: {msg.splitlines()[0][:200] if msg else type(e).__name__}"


def _log(job_id: str, pdf_path: Path, e: Exception) -> None:
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(f"\n=== {datetime.now().isoformat(timespec='seconds')} job {job_id} file {pdf_path.name}\n")
            f.write("".join(traceback.format_exception(type(e), e, e.__traceback__)))
    except OSError:
        pass
