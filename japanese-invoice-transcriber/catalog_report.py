#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "pydantic>=2.0",
#   "python-dotenv>=1.0",
#   "pyyaml>=6.0",
#   "pillow",
#   "numpy",
# ]
# ///
"""Weekly Shopify catalogue report — report only, never changes a product.

Scans every product in the Shopify store and emails a grouped report:

  0. Ready to publish       has photos but not on the website; QA lists what to fix
                            before publishing (vendor/title, price, type, description,
                            size/measurements for clothing)
  1. Should be deleted      quantity 0 with no photos (on or off the website)
  3. Wrong vendor           vendor is the shop name ("past studies", except the
                            gift card) or a placeholder, and the title names a brand
  4. Should be Vintage      vendor/title brand is not a brand we keep (rules.yaml
                            designer_brands), or no brand at all but the vendor isn't
                            "Vintage" / the title doesn't start with Vintage
  5. Brand spelling         vendor or title spells a brand differently from the
                            canonical form (Georgio Armani, Saint Laurent, Burberry
                            Blue Label, M Missoni, Courreges, ...)
  6. Title wording          titles that break the house style: "Made in", letter
                            sizes, "Short Skirt", doubled words, ALL CAPS, era
                            qualifiers ("late 90's")

The rules come from the same code the invoice parser uses (pricing.canon_brand,
rules.yaml designer_brands / canonicalize), so the report and new listings agree.

    uv run catalog_report.py                       # scan, write HTML + CSV to logs/
    uv run catalog_report.py --send --to a@b.com   # ...and email it (Resend)

Scheduled on the VM by catalog-report.timer (Sundays 18:00 America/Chicago).
"""
from __future__ import annotations

import argparse
import base64
import csv
import difflib
import datetime as _dt
import html
import io
import json
import os
import re
import sys
import urllib.request
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(HERE / ".env")

from pricing import canon_brand, is_designer_brand  # noqa: E402
from shopify_inventory import get_shop, get_token  # noqa: E402
from shopify_push import _admin_product_url, _api_get, detect_brand_from_product  # noqa: E402
from catalog_fixes import describe, plan_changes  # noqa: E402

OUT_DIR = HERE / "logs" / "catalog_report"
EMAIL_ROWS_PER_GROUP = 60  # the CSV attachment always has every row
APP_URL = os.environ.get("APP_URL", "https://v2.paststudies-tools.com").rstrip("/")
MADE_IN = (r"\s*\bmade in\s+(?:the\s+)?(?:u\.?s\.?a\.?|u\.?k\.?|hong kong|south korea|new zealand|[a-z]+)\b")

GROUPS = [
    ("publish", "Ready to publish", "Has photos but isn't on the website. QA shows what to fix first; "
                                   "publishing makes it Active on the Online Store."),
    ("delete", "Should be deleted", "Quantity 0 with no photos: not on the website, or on it. "
                                    "Anything with photos is kept (see Ready to publish)."),
    ("wrong_vendor", "Wrong vendor", "Vendor is the shop name or a placeholder; the title names a brand."),
    ("vintage", "Should be Vintage", "Not a brand we keep, or no brand — vendor and title should say Vintage."),
    ("spelling", "Brand spelling", "Vendor or title spells the brand differently from the standard form."),
    ("wording", "Title wording", "Title breaks the house style."),
]

SHOP_NAME_VENDORS = {"past studies", "paststudies", "past studies vintage"}
PLACEHOLDER_VENDORS = {"vintage", "unknown", "unknown/vintage", "unbranded", "no brand", "n/a", ""}
# Diffusion lines that are written as the main house (owner's rule, RULES.md "House style").
# Owner (2026-12-03): house labels in titles ("Burberry London", "M Missoni") are
# fine for now — only the vendor must be the main designer. YSL titles still
# say "Yves Saint Laurent".
SUBLINE_TEXT = [
    (r"(?<!yves )\bsaint\s+laurent\b", "Yves Saint Laurent"),
]
LETTER_SIZE = re.compile(r"(?<![\w'])(XXS|XS|S|M|L|XL|XXL)(?![\w'])")
ERA_QUALIFIER = re.compile(r"\b(?:late|early|mid)[- ](?:\d0'?s|\d{4}'?s)\b", re.I)


def _acronyms() -> set[str]:
    try:
        from heuristics import RULES
        return {a.upper() for a in RULES.acronyms()}
    except Exception:
        return set()


ACRONYMS = _acronyms() | {"YSL", "DKNY", "BCBG", "CDG", "GG", "CC", "LV", "FF", "SS", "AW", "FW",
                          "USA", "UK", "II", "III", "MM", "PM", "GM", "BB", "PVC", "A-POC", "D&G", "XL",
                          "XXL", "XS", "XXS", "N.Y.", "NY", "JPG", "CK", "NYC", "VIP", "DSQUARED2",
                          "RRL", "APOC", "DVF", "MCM", "BCBGMAXAZRIA", "PVC", "UV", "TV", "LA", "DJ"}


def _alias_map() -> dict[str, str]:
    try:
        from heuristics import RULES
        return {k.lower(): v for k, v in RULES.brand_aliases().items()}
    except Exception:
        return {}


ALIASES = _alias_map()


def _brand_names() -> list[str]:
    """Every name that identifies a brand: alias keys, canonical names, designer list."""
    names = set(ALIASES) | {v.lower() for v in ALIASES.values()}
    try:
        from heuristics import RULES
        names |= {b.lower() for b in RULES.designer_brands}
    except Exception:
        pass
    return sorted((n for n in names if len(n) >= 3), key=len, reverse=True)


BRAND_NAMES = _brand_names()


def title_brand(title: str) -> str | None:
    """Canonical brand named in a title (longest match wins), or None."""
    low = f" {(title or '').lower()} "
    for n in BRAND_NAMES:
        if re.search(rf"(?<![a-z]){re.escape(n)}(?![a-z])", low):
            b = canon_brand(n)
            if b and is_designer_brand(b):
                return b
    return None
# Repeated words that are real names (brands from the alias table + known models).
DOUBLED_OK = {n for n in (set(ALIASES) | {v.lower() for v in ALIASES.values()})
              if re.search(r"\b(\w+)\s+\1\b", n)} | {"miu miu", "mala mala", "bora bora", "chi chi",
                                                        "pleats pleats"}  # "Pleats Pleats Please" is fine


# ---------------------------------------------------------------------------
# Shopify
# ---------------------------------------------------------------------------

def fetch_products() -> list[dict]:
    shop, token = get_shop(), get_token()
    if not shop or not token:
        raise SystemExit("Shopify not configured (SHOPIFY_* in .env)")
    fields = "id,title,vendor,status,handle,variants,product_type,tags,updated_at,published_at,image,body_html"
    path = f"/products.json?limit=250&fields={fields}"
    out: list[dict] = []
    while path:
        st, body, hdr = _api_get(shop, token, path)
        if st != 200:
            raise SystemExit(f"Shopify products fetch failed: HTTP {st} {str(body)[:200]}")
        out += body.get("products", [])
        m = re.search(r'<[^>]*/admin/api/[^/]+(/products\.json\?[^>]*)>;\s*rel="next"', hdr.get("link", ""))
        path = m.group(1) if m else None
    return out


def qty(p: dict) -> int:
    return sum((v.get("inventory_quantity") or 0) for v in p.get("variants") or [])


def is_on_site(p: dict) -> bool:
    return p.get("status") == "active" and bool(p.get("published_at"))


def publish_qa(p: dict, other_groups: set[str]) -> list[str]:
    """Problems that should be fixed before `p` goes on the website ([] = ready)."""
    from site_qa_scanner import check_missing_sizing_and_measurements, is_clothing_item, is_standardized_description
    probs = []
    if other_groups & {"wrong_vendor", "vintage", "spelling"}:
        probs.append("fix vendor/brand first")
    if "wording" in other_groups:
        probs.append("fix title wording first")
    prices = [float(v.get("price") or 0) for v in p.get("variants") or []]
    if not prices or max(prices) <= 0:
        probs.append("no price")
    body = p.get("body_html") or ""
    if not re.sub(r"<[^>]+>|&nbsp;|\s", "", body):
        probs.append("no description")
    elif is_clothing_item(p):
        if not is_standardized_description(body):
            probs.append("description not in the standard format")
        missing, _ = check_missing_sizing_and_measurements(body)
        if missing:
            probs.append("missing size/measurements")
    return probs


def has_photos(p: dict) -> bool:
    if "images" in p:
        return bool(p.get("images"))
    return bool(p.get("image"))


def is_gift_card(p: dict) -> bool:
    blob = f"{p.get('title', '')} {p.get('product_type', '')}".lower()
    return "gift card" in blob or "giftcard" in blob


# ---------------------------------------------------------------------------
# Checks — each returns (group, issue, suggestion) tuples
# ---------------------------------------------------------------------------

def check_product(p: dict) -> list[tuple[str, str, str, list[dict]]]:
    """Return (group, issue, suggestion, ops) for every problem on product `p`.
    `ops` are the exact edits catalog_fixes.apply_findings() would make."""
    found: list[tuple[str, str, str, list[dict]]] = []
    if is_gift_card(p):
        return found
    title = (p.get("title") or "").strip()
    vendor = (p.get("vendor") or "").strip()
    vlow = vendor.lower()
    status = p.get("status")
    q = qty(p)

    # 1 / 2 — stock
    # Owner's rules: sold-out live listings WITH photos stay; sold-out active
    # listings without photos that aren't on the website are fine too. Only
    # sold-out, photo-less listings that customers can see should go.
    # Owner's rules (2026-12-03): quantity 0 and NOT on the website -> delete;
    # quantity 0 on the website -> delete only if it has no photos.
    # Products WITH photos that aren't on the website are candidates to publish
    # (after QA), never to delete.
    on_site = is_on_site(p)
    if not on_site and has_photos(p):
        found.append(("publish", f"{status}, not on the website, quantity {q}", "Publish",
                      [{"op": "publish"}]))
    elif q <= 0 and not on_site:
        found.append(("delete", f"{status}, not on the website, quantity {q}, no photos", "Delete", [{"op": "delete"}]))
    elif q <= 0 and on_site and not has_photos(p):
        found.append(("delete", f"on the website, quantity {q}, no photos", "Delete", [{"op": "delete"}]))

    if status == "archived":
        return found  # don't nag about wording on archived items

    # 3 / 4 — vendor
    tb = title_brand(title)
    if vlow in SHOP_NAME_VENDORS or (vlow in PLACEHOLDER_VENDORS and vendor != "Vintage"):
        if tb and is_designer_brand(tb):
            found.append(("wrong_vendor", f'vendor "{vendor}", title names {tb}', f'Vendor → "{tb}"',
                          [{"op": "vendor", "value": tb}]))
        else:
            found.append(("vintage", f'vendor "{vendor}"', 'Vendor → "Vintage", title starts with Vintage',
                          [{"op": "vendor", "value": "Vintage"}, {"op": "title_vintage"}]))
    elif vendor and vendor != "Vintage" and not is_designer_brand(vendor):
        ops = [{"op": "vendor", "value": "Vintage"}]
        if title.lower().startswith(vlow):
            ops.append({"op": "title_sub", "pattern": rf"^{re.escape(vendor)}\b", "repl": "Vintage"})
        ops.append({"op": "title_vintage"})
        found.append(("vintage", f'"{vendor}" isn\'t a brand we keep', 'Vendor → "Vintage", title starts with Vintage', ops))
    elif vendor == "Vintage":
        if tb and is_designer_brand(tb):
            found.append(("wrong_vendor", f'vendor "Vintage", title names {tb}', f'Vendor → "{tb}"',
                          [{"op": "vendor", "value": tb}]))
        elif not re.match(r"^(?:\d{4}'?s?\s+|\d0['’]?s\s+|Y2K\s+)?Vintage\b", title, re.I):
            found.append(("vintage", "vendor is Vintage but the title doesn't say Vintage",
                          'Start the title with "Vintage"', [{"op": "title_vintage"}]))

    # 5 — spelling (vendor is always the full designer name)
    if vendor and vendor != "Vintage" and vlow not in SHOP_NAME_VENDORS | PLACEHOLDER_VENDORS:
        canon = canon_brand(vendor)
        if canon and canon != vendor and is_designer_brand(canon):
            found.append(("spelling", f'vendor "{vendor}"', f'Vendor → "{canon}"', [{"op": "vendor", "value": canon}]))
    tlow = title.lower()
    for pat, right in SUBLINE_TEXT:
        m = re.search(pat, tlow)
        if m:
            found.append(("spelling", f'title says "{title[m.start():m.end()]}"', f'Write "{right}"',
                          [{"op": "title_sub", "pattern": pat, "repl": right}]))
    for alias, right in ALIASES.items():
        # Only real misspellings ("hermes", "georgio armani"), not sub-line names
        # ("pleats please", "armani jeans") — those are legitimate in titles.
        if len(alias) < 6 or alias == right.lower() or right.lower() in tlow:
            continue
        if difflib.SequenceMatcher(None, alias, right.lower()).ratio() < 0.8:
            continue
        pat = rf"(?<![\w]){re.escape(alias)}(?![\w])"
        if re.search(pat, tlow):
            found.append(("spelling", f'title says "{alias}"', f'Write "{right}"',
                          [{"op": "title_sub", "pattern": pat, "repl": right}]))

    # 6 — wording
    if re.search(r"\bmade in\b", tlow):
        found.append(("wording", '"Made in …" in title', "Remove it",
                      [{"op": "title_sub", "pattern": MADE_IN, "repl": ""}]))
    if re.search(r"\bshort\s+skirt\b", tlow):
        found.append(("wording", '"Short Skirt"', 'Write "Mini Skirt"',
                      [{"op": "title_sub", "pattern": r"\bshort(?=\s+skirt\b)", "repl": "Mini"}]))
    for m in re.finditer(r"\b(\w+)\s+\1\b", title, re.I):
        if m.group(0).lower() in DOUBLED_OK:
            continue  # real names: "Miu Miu", "Mala Mala"
        w = re.escape(m.group(1))
        found.append(("wording", f'doubled word "{m.group(0)}"', f'Write "{m.group(1)}" once',
                      [{"op": "title_sub", "pattern": rf"\b({w})\s+{w}\b", "repl": r"\1"}]))
        break
    sized_ok = re.search(r"\b(shoes?|heels?|pumps|boots?|sandals?|flats|loafers|mules|sneakers|bag|tote|"
                         r"clutch|pouch|wallet|backpack|luggage|keepall|speedy|neverfull)\b", tlow)
    if not sized_ok:
        for m in LETTER_SIZE.finditer(title):
            if re.match(r"\s+missoni\b", title[m.end():], re.I):
                continue  # "M Missoni" is a sub-line, reported under spelling
            tok = re.escape(m.group(1))
            found.append(("wording", f'letter size "{m.group(1)}"', "Remove the size",
                          [{"op": "title_sub", "pattern": rf"(?<![\w'])(?:size\s+)?{tok}(?![\w'])", "repl": "", "flags": ""}]))
            break
    unbracketed = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", title)  # "[TOP ONLY]" markers are deliberate
    # 4+ letters: short all-caps words are usually real acronyms (BMW, AMF, USA)
    caps = [w for w in re.findall(r"[A-Za-z][A-Za-z&.'-]{3,}", unbracketed) if w.isupper() and w.upper() not in ACRONYMS]
    if caps:
        found.append(("wording", f"ALL CAPS: {', '.join(caps[:3])}", "Use normal capitals",
                      [{"op": "title_sub", "pattern": rf"\b{re.escape(w)}\b", "repl": w.capitalize(), "flags": ""}
                       for w in dict.fromkeys(caps)]))
    m = ERA_QUALIFIER.search(title)
    if m:
        found.append(("wording", f'era qualifier "{m.group(0)}"', "Use just the decade",
                      [{"op": "title_sub", "pattern": r"\b(?:late|early|mid)[- ](?=\d0'?s|\d{4}'?s)", "repl": ""}]))
    return found


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

def build_report(products: list[dict]) -> dict:
    shop = get_shop()
    groups: dict[str, list[dict]] = defaultdict(list)
    for p in products:
        found = check_product(p)
        others = {g for g, *_ in found if g != "publish"}
        for g, issue, suggestion, ops in found:
            change = describe(p, plan_changes(p, ops))
            extra = {}
            if g == "publish":
                probs = publish_qa(p, others)
                # Not a blocker (a quarter of live listings have none), just a note.
                note = "" if (p.get("product_type") or "").strip() else " · note: no product type"
                extra = {"qa_ok": not probs, "qa": ("OK" if not probs else "; ".join(probs)) + note}
            groups[g].append({**extra,
                "group": g, "id": p["id"], "title": p.get("title", ""), "vendor": p.get("vendor", ""),
                "status": p.get("status", ""), "quantity": qty(p), "issue": issue,
                "suggestion": suggestion, "change": change, "ops": ops,
                "admin_url": _admin_product_url(shop, p["id"]),
                "updated_at": (p.get("updated_at") or "")[:10],
            })
    for rows in groups.values():
        rows.sort(key=lambda r: (r["vendor"].lower(), r["title"].lower()))
    return {"generated": _dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "scanned": len(products),
            "by_status": {s: sum(1 for p in products if p.get("status") == s)
                          for s in ("active", "draft", "archived", "unlisted")},
            "groups": groups}


def to_csv(report: dict) -> str:
    buf = io.StringIO()
    cols = ["group", "issue", "change", "qa", "title", "vendor", "status", "quantity", "updated_at", "admin_url", "id"]
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    for key, _, _ in GROUPS:
        for r in report["groups"].get(key, []):
            w.writerow(r)
    return buf.getvalue()


def to_html(report: dict) -> str:
    e = html.escape
    total = sum(len(v) for v in report["groups"].values())
    parts = [
        "<!DOCTYPE html><html><body style=\"font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;"
        "color:#1a1a1a;max-width:900px;margin:0 auto;padding:16px\">",
        f"<h2 style=\"margin:0 0 4px\">Past Studies · Weekly catalogue report</h2>",
        f"<p style=\"color:#666;margin:0 0 16px\">{e(report['generated'])} · scanned {report['scanned']} products "
        f"({', '.join(f'{n} {s}' for s, n in report['by_status'].items() if n)}) · "
        f"{total} findings · report only, nothing was changed</p>",
        f"<p style=\"margin:0 0 16px\"><a href=\"{e(APP_URL)}/?mode=catalog\" style=\"background:#1a1a1a;color:#fff;"
        f"padding:8px 14px;border-radius:6px;text-decoration:none\">Review and fix in the app</a></p>",
        "<table style=\"border-collapse:collapse;margin-bottom:20px\">",
    ]
    for key, label, _ in GROUPS:
        n = len(report["groups"].get(key, []))
        parts.append(f"<tr><td style=\"padding:2px 16px 2px 0\"><a href=\"#{key}\">{e(label)}</a></td>"
                     f"<td style=\"text-align:right;font-weight:600\">{n}</td></tr>")
    parts.append("</table>")
    for key, label, blurb in GROUPS:
        rows = report["groups"].get(key, [])
        parts.append(f"<h3 id=\"{key}\" style=\"margin:24px 0 2px;border-top:1px solid #ddd;padding-top:12px\">"
                     f"{e(label)} ({len(rows)})</h3><p style=\"color:#666;margin:0 0 8px\">{e(blurb)}</p>")
        if not rows:
            parts.append("<p style=\"color:#2a7\">Nothing to fix.</p>")
            continue
        parts.append("<table style=\"border-collapse:collapse;width:100%;font-size:13px\">"
                     "<tr style=\"text-align:left;color:#666\"><th style=\"padding:4px\">Product</th>"
                     "<th style=\"padding:4px\">Vendor</th><th style=\"padding:4px\">Issue</th>"
                     "<th style=\"padding:4px\">Fix</th></tr>")
        for r in rows[:EMAIL_ROWS_PER_GROUP]:
            parts.append(
                "<tr style=\"border-top:1px solid #eee\">"
                f"<td style=\"padding:4px\"><a href=\"{e(r['admin_url'])}\">{e(r['title'])}</a>"
                f"<br><span style=\"color:#888\">{e(r['status'])} · qty {r['quantity']}</span></td>"
                f"<td style=\"padding:4px\">{e(r['vendor'])}</td>"
                f"<td style=\"padding:4px\">{e(r['issue'])}</td>"
                f"<td style=\"padding:4px\">{e(r['change'])}"
                + (f"<br><span style=\"color:{'#2a7' if r.get('qa_ok') else '#b60'}\">QA: {e(r['qa'])}</span>"
                   if 'qa' in r else "") + "</td></tr>")
        parts.append("</table>")
        if len(rows) > EMAIL_ROWS_PER_GROUP:
            parts.append(f"<p style=\"color:#666\">+ {len(rows) - EMAIL_ROWS_PER_GROUP} more in the attached CSV.</p>")
    parts.append("<p style=\"color:#999;margin-top:24px\">Rules: RULES.md (House style, Brands → Vintage). "
                 "Keep a label as a brand by adding it to designer_brands in heuristics/rules.yaml.</p>"
                 "</body></html>")
    return "".join(parts)


def send_email(to: list[str], subject: str, html_body: str, csv_text: str, csv_name: str) -> None:
    key = os.environ.get("RESEND_API_KEY")
    if not key:
        raise SystemExit("RESEND_API_KEY not set in .env — report saved but not emailed")
    payload = {
        "from": os.environ.get("RESEND_FROM", "Past Studies Reports <onboarding@resend.dev>"),
        "to": to, "subject": subject, "html": html_body,
        "attachments": [{"filename": csv_name,
                         "content": base64.b64encode(csv_text.encode("utf-8")).decode("ascii")}],
    }
    req = urllib.request.Request(
        "https://api.resend.com/emails", data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 "User-Agent": "PastStudiesCatalogReport/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            print(f"emailed ({resp.status}) to {len(to)} recipient(s)")
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Resend rejected the email: HTTP {e.code} {e.read().decode('utf-8', 'replace')[:300]}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--send", action="store_true", help="email the report")
    ap.add_argument("--to", default=os.environ.get("CATALOG_REPORT_TO", ""), help="comma-separated recipients")
    ap.add_argument("--from-file", help="use a saved products JSON instead of fetching (testing)")
    args = ap.parse_args()

    products = json.load(open(args.from_file)) if args.from_file else fetch_products()
    report = build_report(products)
    day = _dt.date.today().isoformat()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    html_body, csv_text = to_html(report), to_csv(report)
    (OUT_DIR / f"{day}.html").write_text(html_body, encoding="utf-8")
    (OUT_DIR / f"{day}.csv").write_text(csv_text, encoding="utf-8")
    (OUT_DIR / f"{day}.json").write_text(json.dumps(
        {"generated": report["generated"], "scanned": report["scanned"], "by_status": report["by_status"],
         "findings": [r for k, _, _ in GROUPS for r in report["groups"].get(k, [])]},
        ensure_ascii=False), encoding="utf-8")
    counts = {label: len(report["groups"].get(k, [])) for k, label, _ in GROUPS}
    print(f"scanned {report['scanned']} products:", counts)
    print(f"saved {OUT_DIR / (day + '.html')}")

    if args.send:
        to = [a.strip() for a in args.to.split(",") if a.strip()]
        if not to:
            raise SystemExit("no recipient: pass --to or set CATALOG_REPORT_TO")
        n = sum(counts.values())
        send_email(to, f"Past Studies catalogue report · {day} · {n} findings", html_body, csv_text,
                   f"catalogue-report-{day}.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
