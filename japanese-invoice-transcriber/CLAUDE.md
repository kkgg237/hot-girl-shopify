# Notes for Claude (and future sessions)

## Telegram bot session continuity

A Telegram bot at `buyee/listen.py` accepts commands from the user's phone
while they're away from their laptop. Every action it takes is logged to:

```
buyee/state/telegram_log.jsonl
```

Each line is a structured JSON entry with `ts`, `kind`, and kind-specific
fields. Kinds you'll see:

- `command` — user invoked a text command. Fields: `verb`, `args`, `raw`.
- `rate_set` — handling or import tax rate changed. Fields: `which`, `old`, `new`, `invoice`.
- `override` — title/price/vendor override on a specific item. Fields: `field`, `source_id`, `old`, `new`, `invoice`.
- `enrich` — enrichment triggered. Fields: `invoice`, `only_ids`, `processed`, `enriched`, `cost`.
- `photos` — photo scrape triggered. Fields: `invoice`, `downloaded`, `eligible`.
- `transcribe` — invoice PDF received + processed. Fields: `file`, etc.

### When you should read it

If the user says anything like:
- "what did the bot do" / "what happened today" / "any updates from telegram"
- "did anything sync overnight"
- "are there any pending edits"
- "catch me up"

Then `Read` `buyee/state/telegram_log.jsonl` and summarize the recent
entries (last day or so). Group by kind, highlight any errors or
unexpected things.

If the file doesn't exist or is empty, say so — that means no bot
activity since you last looked.

### Don't echo secrets

The log itself shouldn't contain secrets, but any related files
(`.env`, `buyee/state/config.json`, `buyee/state/shopify_token.json`)
contain credentials. Don't print their contents in chat.

## Invoice parsing (as of 2026-12-03)

- Model: `transcribe.MODEL = "claude-sonnet-5-5"`, medium effort, server-side
  refusal fallback (beta endpoint). Chosen by benchmarking against published
  Shopify titles; Opus 4.7 was as accurate but ~2x slower and ~3x the cost.
- The UI parses on a background thread (`parse_jobs.py`); job records live in
  `buyee/state/parse_jobs/`, tracebacks in `logs/parse_jobs.log`. Restarting
  `invoice-streamlit` interrupts a running parse (the job offers Retry).
- `heuristics/rules.yaml` is read once at startup: after editing it (e.g.
  `designer_brands`), restart the service: `sudo systemctl restart invoice-streamlit`.
- Owner's rules (see RULES.md and heuristics/feedback.yaml 2026-12-03): minor
  labels → Vintage; nothing that isn't in the original listing; house-style titles.
- Changing title rules changes past titles too: run the snapshot tests and
  review the diff before regenerating with UPDATE_SNAPSHOTS=1.

## Weekly catalogue report (Sundays 18:00 Central)

`catalog_report.py` scans every Shopify product and emails a grouped, report-only
summary (never edits products): should be deleted (draft/archived, qty 0), sold
out but live, wrong vendor ("past studies" except the gift card), should be
Vintage, brand spelling, title wording. Full list attached as CSV; copies in
`logs/catalog_report/<date>.html|csv`.

- Schedule: `catalog-report.timer` on the VM (copies in `systemd/`). Recipient is
  `CATALOG_REPORT_TO` in the service unit. Run now: `sudo systemctl start catalog-report`.
- Manual: `uv run catalog_report.py` (no email) or `--send --to a@b.com`.
- Fixing: Website Audit → "Weekly report & fixes" (`catalog_fixes_ui.py`) loads the latest
  `logs/catalog_report/<date>.json`; `catalog_fixes.py` applies each finding's `ops` to the
  product's current title/vendor and logs before/after to `logs/catalog_fixes.jsonl` (undo).
- Email goes through Resend (`RESEND_API_KEY`); default sender onboarding@resend.dev
  only delivers to the Resend account's own address — set `RESEND_FROM` after
  verifying a domain to send elsewhere.
- Uses the parser's own rules (canon_brand, designer_brands), so fixing a rule
  changes both new listings and the report.

## Quick reference: what lives where

```
inputs/                 PDFs awaiting transcription
inputs/buyee/           Auto-downloaded from Buyee
inputs/telegram/        Sent via the Telegram bot
output/<stem>.json      Raw transcribed invoices (immutable)
output/edited_<stem>.json  Human-curated invoices (current working copies)
output/photos/<stem>/   Per-item thumbnails from Buyee auction pages
output/listings/        Per-item enrichment cache (web_search + photo vision)
heuristics/rules.yaml   Source of truth for title/category/etc rules
heuristics/feedback.yaml  Append-only user-feedback log
heuristics/description_templates.yaml  Per-category description copy formats (UI-managed via Copy formats tab)
buyee/state/            Local state (gitignored): cookies, indexes, logs, tokens
tests/                  Regression: anchors + snapshots
```

## Useful CLI references

- `uv run app.py` — start Streamlit UI on :8501
- `uv run --with playwright --with pydantic --with pyyaml --with anthropic --with python-dotenv python -m buyee listen` — start Telegram listener
- `uv run --with python-dotenv python -m shopify_inventory status` — Shopify integration health
- `uv run --with pytest --with pyyaml --with pydantic pytest tests/` — regression tests
