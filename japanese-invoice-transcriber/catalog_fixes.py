"""Apply / undo the fixes proposed by catalog_report.py on Shopify products.

Every finding in a catalogue report carries `ops` — small, exact edits:

    {"op": "delete"}                                   delete the product (permanent)
    {"op": "archive"}                                  status -> archived
    {"op": "publish"}                                  status -> active + on the Online Store
    {"op": "vendor", "value": "Giorgio Armani"}        set the vendor
    {"op": "title_sub", "pattern": "...", "repl": "...", "flags": "i"}
                                                       regex replace in the title
    {"op": "title_vintage"}                            make the title start with "Vintage"
                                                       (after a leading era like "90's")

`apply_findings()` re-reads each product from Shopify first and applies the ops to
its *current* title/vendor, so a stale report never overwrites a later manual edit.
Every change is appended to logs/catalog_fixes.jsonl with before/after values;
`undo_batch()` restores a batch (deletes can't be undone).
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

HERE = Path(__file__).parent
LOG_PATH = HERE / "logs" / "catalog_fixes.jsonl"
REPORT_DIR = HERE / "logs" / "catalog_report"

_ERA_PREFIX = re.compile(r"^((?:\d{4}'?s?|\d0'?s|\d0’s|Y2K)\s+)", re.I)


# ---------------------------------------------------------------------------
# Pure helpers (no network) — also used by the report for previews
# ---------------------------------------------------------------------------

def tidy_title(t: str) -> str:
    t = re.sub(r"\s+", " ", t or "").strip()
    t = re.sub(r"\s+([,.;:])", r"\1", t)
    t = re.sub(r"^[,;:\-–\s]+|[,;:\-–\s]+$", "", t)
    return t


def apply_title_ops(title: str, ops: list[dict]) -> str:
    t = title or ""
    for op in ops:
        if op.get("op") == "title_sub":
            flags = re.I if "i" in op.get("flags", "i") else 0
            t = re.sub(op["pattern"], op.get("repl", ""), t, flags=flags)
        elif op.get("op") == "title_vintage":
            m = _ERA_PREFIX.match(t)
            head, rest = (m.group(1), t[m.end():]) if m else ("", t)
            if not rest.lower().startswith("vintage"):
                t = f"{head}Vintage {rest}"
    return tidy_title(t)


def plan_changes(product: dict, ops: list[dict]) -> dict:
    """What would change on `product` (dict with title/vendor/status).
    Returns {"delete": True} or {"title": ..., "vendor": ..., "status": ...} (changed keys only)."""
    if any(o.get("op") == "delete" for o in ops):
        return {"delete": True}
    out: dict = {}
    new_title = apply_title_ops(product.get("title", ""), ops)
    if new_title and new_title != product.get("title"):
        out["title"] = new_title
    vendors = [o["value"] for o in ops if o.get("op") == "vendor" and o.get("value")]
    if vendors and vendors[-1] != product.get("vendor"):
        out["vendor"] = vendors[-1]
    if any(o.get("op") == "archive" for o in ops) and product.get("status") != "archived":
        out["status"] = "archived"
    if any(o.get("op") == "publish" for o in ops):
        if product.get("status") != "active":
            out["status"] = "active"
        if not product.get("published_at"):
            out["published"] = True
    return out


def describe(product: dict, changes: dict) -> str:
    if changes.get("delete"):
        return "DELETE (permanent)"
    parts = []
    if "vendor" in changes:
        parts.append(f'vendor: {product.get("vendor") or "(blank)"} → {changes["vendor"]}')
    if "title" in changes:
        parts.append(f'title: {changes["title"]}')
    if "status" in changes:
        parts.append(f'status: {product.get("status")} → {changes["status"]}')
    if changes.get("published"):
        parts.append("publish to the website")
    return " · ".join(parts) or "no change needed"


# ---------------------------------------------------------------------------
# Reports on disk
# ---------------------------------------------------------------------------

def latest_report() -> Optional[dict]:
    files = sorted(REPORT_DIR.glob("*.json"))
    if not files:
        return None
    data = json.loads(files[-1].read_text(encoding="utf-8"))
    data["_path"] = str(files[-1])
    return data


# ---------------------------------------------------------------------------
# Shopify
# ---------------------------------------------------------------------------

def _shopify(method: str, path: str, body: Optional[dict] = None, retries: int = 4) -> tuple[int, dict]:
    from shopify_inventory import get_shop, get_token
    from shopify_push import DEFAULT_API_VERSION

    shop, token = get_shop(), get_token()
    if not shop or not token:
        return 0, {"error": "Shopify not configured"}
    url = f"https://{shop}/admin/api/{DEFAULT_API_VERSION}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, method=method, headers={
            "X-Shopify-Access-Token": token, "Content-Type": "application/json", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, (json.loads(raw) if raw.strip() else {})
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(float(e.headers.get("Retry-After") or 2 ** attempt))
                continue
            try:
                return e.code, json.loads(e.read().decode("utf-8", "replace") or "{}")
            except Exception:
                return e.code, {}
        except (urllib.error.URLError, OSError) as e:
            if attempt < retries - 1:
                time.sleep(2 ** attempt)
                continue
            return 0, {"error": str(e)}
    return 0, {"error": "retries exhausted"}


def _get_product(pid: int) -> Optional[dict]:
    st, body = _shopify("GET", f"/products/{pid}.json?fields=id,title,vendor,status,published_at")
    return body.get("product") if st == 200 else None


def _publish_online_store(pid: int) -> tuple[int, dict]:
    """Fallback if the REST `published` flag didn't take: publish via GraphQL."""
    q = "{ publications(first: 20) { nodes { id name } } }"
    st, body = _shopify("POST", "/graphql.json", {"query": q})
    pubs = ((body.get("data") or {}).get("publications") or {}).get("nodes") or []
    online = next((x["id"] for x in pubs if x.get("name") == "Online Store"), None)
    if st != 200 or not online:
        return 0, {"error": "couldn't find the Online Store channel"}
    m = ("mutation($id: ID!, $pub: ID!) { publishablePublish(id: $id, input: {publicationId: $pub}) "
         "{ userErrors { message } } }")
    st, body = _shopify("POST", "/graphql.json", {"query": m, "variables": {
        "id": f"gid://shopify/Product/{pid}", "pub": online}})
    errs = (((body.get("data") or {}).get("publishablePublish") or {}).get("userErrors") or [])
    return (200, body) if st == 200 and not errs else (0, {"error": str(errs or body)[:200]})


def _log(entry: dict) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------------------
# Apply / undo
# ---------------------------------------------------------------------------

def apply_findings(findings: list[dict], progress: Optional[Callable[[float, str], None]] = None,
                   dry_run: bool = False, pause_s: float = 0.55) -> dict:
    """Apply the ops of the selected findings, one write per product.
    Returns {"batch", "changed", "deleted", "unchanged", "failed": [...], "results": [...]}."""
    by_pid: dict[int, list[dict]] = {}
    for f in findings:
        by_pid.setdefault(int(f["id"]), []).extend(f.get("ops") or [])
    batch = f"{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
    out = {"batch": batch, "changed": 0, "deleted": 0, "unchanged": 0, "failed": [], "results": [], "dry_run": dry_run}
    n = len(by_pid)
    for i, (pid, ops) in enumerate(by_pid.items(), 1):
        cur = _get_product(pid)
        if cur is None:
            out["failed"].append({"id": pid, "error": "product not found (deleted already?)"})
            continue
        changes = plan_changes(cur, ops)
        label = cur.get("title", str(pid))
        if progress:
            progress(i / n, f"{i}/{n} · {label[:60]}")
        if not changes:
            out["unchanged"] += 1
            continue
        res = {"id": pid, "title": label, "change": describe(cur, changes)}
        if dry_run:
            out["results"].append(res)
            continue
        if changes.get("delete"):
            st, body = _shopify("DELETE", f"/products/{pid}.json")
        else:
            st, body = _shopify("PUT", f"/products/{pid}.json", {"product": {"id": pid, **changes}})
            if st == 200 and changes.get("published") and not (body.get("product") or {}).get("published_at"):
                st, body = _publish_online_store(pid)
        if st != 200:
            out["failed"].append({**res, "error": f"HTTP {st} {str(body)[:200]}"})
        else:
            before = {k: cur.get(k) for k in ("title", "vendor", "status")}
            before["published"] = bool(cur.get("published_at"))
            after = before if changes.get("delete") else {**before, **changes}
            _log({"batch": batch, "ts": datetime.now().isoformat(timespec="seconds"), "id": pid,
                  "before": before, "after": after, "deleted": bool(changes.get("delete"))})
            out["deleted" if changes.get("delete") else "changed"] += 1
            out["results"].append(res)
        time.sleep(pause_s)  # stay well under Shopify's 2 requests/second
    return out


def _read_log() -> list[dict]:
    if not LOG_PATH.exists():
        return []
    rows = []
    for line in LOG_PATH.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            pass
    return rows


def list_batches(limit: int = 10) -> list[dict]:
    rows = _read_log()
    undone = {r["undo_of"] for r in rows if r.get("undo_of")}
    batches: dict[str, dict] = {}
    for r in rows:
        if "batch" not in r:
            continue
        b = batches.setdefault(r["batch"], {"batch": r["batch"], "ts": r["ts"], "changed": 0, "deleted": 0})
        b["deleted" if r.get("deleted") else "changed"] += 1
    out = sorted(batches.values(), key=lambda b: b["ts"], reverse=True)[:limit]
    for b in out:
        b["undone"] = b["batch"] in undone
    return out


def undo_batch(batch: str, progress: Optional[Callable[[float, str], None]] = None) -> dict:
    """Restore title/vendor/status for a batch. Skips deleted products and products
    edited again since the fix (current values no longer match what we wrote)."""
    rows = [r for r in _read_log() if r.get("batch") == batch and not r.get("deleted")]
    out = {"restored": 0, "skipped": [], "failed": []}
    for i, r in enumerate(rows, 1):
        if progress:
            progress(i / max(1, len(rows)), f"{i}/{len(rows)}")
        cur = _get_product(int(r["id"]))
        if cur is None:
            out["skipped"].append({"id": r["id"], "why": "product no longer exists"})
            continue
        cur["published"] = bool(cur.get("published_at"))
        keys = [k for k in ("title", "vendor", "status", "published") if k in r["after"]]
        if any(cur.get(k) != r["after"].get(k) for k in keys):
            out["skipped"].append({"id": r["id"], "why": "edited again since the fix"})
            continue
        restore = {k: r["before"][k] for k in ("title", "vendor", "status", "published") if k in r["before"]}
        st, body = _shopify("PUT", f"/products/{r['id']}.json", {"product": {"id": int(r["id"]), **restore}})
        if st == 200:
            out["restored"] += 1
        else:
            out["failed"].append({"id": r["id"], "error": f"HTTP {st}"})
        time.sleep(0.55)
    _log({"undo_of": batch, "ts": datetime.now().isoformat(timespec="seconds"), **out})
    return out
