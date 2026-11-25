#!/usr/bin/env python3
"""Website QA Scanner for Past Studies Shopify Store.

Checks live active listings for:
1. Missing photos (images array empty)
2. Missing sizing & measurements (In-stock clothing items only)
3. Unstandardized descriptions (In-stock clothing with non-canonical HTML structure)
4. Visual QA: Non-standard photo backgrounds (Photo 1 corner RGB differs from #F2F1EF)

Multi-channel notification delivery:
- Telegram (via buyee config/listen)
- Discord (via webhook / ps-automations-notifs)
- Email (HTML report to kat@hysteric.shop via Resend API or SMTP)
"""

from __future__ import annotations

import argparse
import datetime as _dt
import html
import io
import json
import os
import re
import smtplib
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Optional

from dotenv import find_dotenv, load_dotenv
from PIL import Image
import numpy as np

HERE = Path(__file__).parent
load_dotenv(find_dotenv(usecwd=True) or str(HERE / ".env"), override=True)
sys.path.insert(0, str(HERE))

from shopify_inventory import get_shop, get_token
from shopify_push import _api_get

TARGET_RGB = np.array([242, 241, 239])  # Soft Warm Off-White #F2F1EF

PRIMARY_CLOTHING_WORDS = (
    "dress", "dresses", "top", "tops", "shirt", "shirts", "t-shirt", "tee", "tees",
    "blouse", "blouses", "skirt", "skirts", "pants", "jeans", "trousers", "shorts",
    "sweater", "sweaters", "cardigan", "cardigans", "blazer", "blazers", "jacket",
    "jackets", "coat", "coats", "overcoat", "trench", "duster", "parka", "suit",
    "suits", "set", "sets", "vest", "vests", "camisole", "cami", "corset", "corsets",
    "bodysuit", "bodysuits", "hoodie", "hoodies", "sweatshirt", "sweatshirts", "tank", "tanks"
)

NON_CLOTHING_PATTERNS = [
    r'\b(?:bag|bags|handbag|handbags|purse|purses|wallet|wallets|pouch|pochette|clutch|tote|backpack|duffle|duffel|satchel|hobo|crossbody|cardholder|card holder|card case|coin purse|vanity case|minaudiere)\b',
    r'\b(?:shoe|shoes|boot|boots|sandal|sandals|mule|mules|pump|pumps|heel|heels|sneaker|sneakers|flat|flats|loafer|loafers|clog|clogs|footwear|slipper|slippers|moccasin|moccasins|slingback|slingbacks)\b',
    r'\b(?:belt|belts|scarf|scarves|sunglasses|eyewear|glasses|necklace|necklaces|bracelet|bracelets|earring|earrings|brooch|bangle|ring|keychain|key ring|necktie|hairband|headband|umbrella)\b',
    r'\b(?:gift card|giftcard)\b'
]


def is_clothing_item(p: dict) -> bool:
    """Check if item is apparel/clothing (excludes bags, shoes, accessories, gift cards)."""
    p_type = (p.get("product_type") or "").strip().lower()
    title = (p.get("title") or "").strip().lower()
    tags_raw = p.get("tags") or []
    tags = " ".join(tags_raw).lower() if isinstance(tags_raw, list) else str(tags_raw).lower()
    combined = f" {p_type} {title} {tags} "

    for c_word in PRIMARY_CLOTHING_WORDS:
        if re.search(r'\b' + re.escape(c_word) + r'\b', combined):
            if not re.search(r'\b(?:shoe bag|dust bag|baguette|shoulder bag|tote bag|handbag|slingback|slingbacks)\b', combined):
                return True

    if p_type in ("bag", "bags", "handbag", "handbags", "shoes", "footwear", "accessory", "accessories", "belt", "jewelry", "gift card"):
        return False

    for pattern in NON_CLOTHING_PATTERNS:
        if re.search(pattern, combined):
            return False

    return True


def check_missing_sizing_and_measurements(body_html: str) -> tuple[bool, str]:
    """Check if a clothing product is missing BOTH a tagged size and measurements."""
    if not body_html or not body_html.strip():
        return True, "Empty product description"

    clean_html = html.unescape(body_html)
    normalized_text = re.sub(r'[”″″]', '"', clean_html)
    normalized_text = re.sub(r'[’′]', "'", normalized_text)

    # 1. Check TAGGED SIZE (restrict to content within same element/line, do not jump across </p> or next header)
    has_tagged_size = False
    tagged_match = re.search(r'TAGGED\s*SIZE\s*:\s*(?:<[^>]*>)*\s*([^<\n\r]+?)\s*(?:</p>|<br|</strong|</span|$)', normalized_text, re.I)
    if tagged_match:
        size_val = tagged_match.group(1).strip()
        size_val_clean = re.sub(r'<[^>]+>', '', size_val).replace('&nbsp;', '').replace(' ', '').strip()
        if size_val_clean and size_val_clean.upper() not in ('-', 'N/A', 'NONE', 'UNKNOWN', 'MEASUREMENTS:', 'MEASUREMENTS'):
            has_tagged_size = True

    # 2. Check MEASUREMENTS / DIMENSIONS
    has_measurements = False
    meas_number_pattern = r'(?:CHEST|LENGTH|WAIST|INSEAM|SHOULDERS?|SLEEVE|HIPS?|THIGH|RISE|HEM|BUST|PIT TO PIT|TOP LENGTH|BOTTOM LENGTH)\s*:\s*(?:<[^>]*>\s*)*\d+(?:\.\d+)?'
    if re.search(meas_number_pattern, normalized_text, re.I):
        has_measurements = True

    if not has_measurements:
        rows = re.findall(r'<tr\b[^>]*>\s*<td\b[^>]*>(.*?)</td>\s*<td\b[^>]*>(.*?)</td>\s*</tr>', normalized_text, re.I | re.S)
        for label_cell, val_cell in rows:
            label_text = re.sub(r'<[^>]+>', '', label_cell).replace('&nbsp;', '').strip().upper()
            val_text = re.sub(r'<[^>]+>', '', val_cell).replace('&nbsp;', '').strip()
            if label_text in ('CHEST', 'LENGTH', 'WAIST', 'HIPS', 'INSEAM', 'SHOULDER', 'SHOULDERS', 'SLEEVE', 'RISE', 'THIGH', 'HEM', 'BUST') and re.search(r'\d+', val_text):
                has_measurements = True
                break

    if not has_measurements:
        if re.search(r'\d+(?:\.\d+)?\s*(?:[\"\']|\bcm\b|\binch\b|\binches\b|\bin\b)', normalized_text, re.I):
            numbers = re.findall(r'\b\d+(?:\.\d+)?\b', normalized_text)
            for n in numbers:
                try:
                    num = float(n)
                    if 1 <= num <= 90 and num != 2000 and num != 1990:
                        has_measurements = True
                        break
                except ValueError:
                    pass

    if has_tagged_size or has_measurements:
        return False, "OK"

    return True, "Missing both TAGGED SIZE and valid MEASUREMENTS"


APPROVED_BG_PATH = Path(__file__).parent / "buyee" / "state" / "visual_qa_approved.json"


def load_approved_bg_ids() -> set[str]:
    """Load persistent set of product IDs approved in Visual QA."""
    if not APPROVED_BG_PATH.exists():
        return set()
    try:
        data = json.loads(APPROVED_BG_PATH.read_text(encoding="utf-8"))
        return set(str(pid) for pid in data.get("approved_ids", []))
    except Exception:
        return set()


def save_approved_bg_ids(approved_ids: set[str]) -> None:
    """Save approved Visual QA product IDs to disk."""
    APPROVED_BG_PATH.parent.mkdir(parents=True, exist_ok=True)
    APPROVED_BG_PATH.write_text(
        json.dumps({"approved_ids": sorted(list(approved_ids)), "updated_at": _dt.datetime.now().isoformat()}, indent=2),
        encoding="utf-8",
    )


def approve_bg_id(pid: str) -> set[str]:
    """Whitelist a product ID so it is excluded from future Visual QA flags."""
    approved = load_approved_bg_ids()
    approved.add(str(pid))
    save_approved_bg_ids(approved)
    return approved


def unapprove_bg_id(pid: str) -> set[str]:
    """Remove a product ID from the Visual QA whitelist."""
    approved = load_approved_bg_ids()
    approved.discard(str(pid))
    save_approved_bg_ids(approved)
    return approved


def is_standardized_description(body_html: str) -> bool:
    """Check if description matches Past Studies canonical HTML table structure."""
    if not body_html or not body_html.strip():
        return False
    body_lc = body_html.lower()
    has_table = "<table" in body_lc
    has_tagged_size = "tagged size:" in body_lc
    has_condition = "condition" in body_lc
    return has_table and has_tagged_size and has_condition


def standardize_description_html(body_html: str) -> str:
    """Convert unformatted/plain HTML description into canonical Past Studies table template."""
    if not body_html or not body_html.strip():
        return body_html

    clean = html.unescape(body_html)
    
    # 1. Normalize HTML line breaks and table cells
    text = re.sub(r'</(?:td|th)>', ' ', clean, flags=re.I)
    text = re.sub(r'<(?:br|/p|/div|/tr|/li)[^>]*>', '\n', text, flags=re.I)
    text = re.sub(r'<[^>]+>', ' ', text)
    text = text.replace('&nbsp;', ' ').replace('\xa0', ' ')
    
    raw_lines = [re.sub(r'\s+', ' ', line).strip() for line in text.split('\n') if line.strip()]

    # 2. Merge split key-value measurement lines (e.g. ['Bust:', '42"'] -> 'Bust: 42"')
    meas_keys_pat = r'^(?:bust|chest|pit to pit|length|shoulder to hem|shoulder to seam|sleeve|shoulder|waist|hips?|inseam|rise)\s*:?$'
    lines = []
    i = 0
    while i < len(raw_lines):
        line = raw_lines[i]
        if i + 1 < len(raw_lines) and re.match(meas_keys_pat, line, re.I):
            next_line = raw_lines[i+1]
            if re.match(r'^[0-9.]+\s*(?:\"|\'|in|cm|inch|inches|”|″)?$', next_line, re.I):
                lines.append(f"{line.rstrip(':')}: {next_line}")
                i += 2
                continue
        lines.append(line)
        i += 1

    tagged_size = ""
    found_meas = {}
    extra_notes = []

    meas_key_map = [
        ("CHEST", [r'chest', r'bust', r'pit to pit']),
        ("LENGTH", [r'shoulder to hem', r'shoulder to seam', r'top length', r'total length', r'length']),
        ("SHOULDER", [r'shoulder to shoulder', r'shoulder']),
        ("SLEEVE", [r'sleeve length', r'sleeve']),
        ("WAIST", [r'waist']),
        ("HIPS", [r'hips?', r'hip']),
        ("INSEAM", [r'inseam']),
        ("RISE", [r'rise']),
    ]

    for line_u in lines:
        if not line_u:
            continue

        if re.match(r'^(MEASUREMENTS|DIMENSIONS|DETAILS|SIZING NOTES)\s*:?$', line_u, re.I):
            continue

        line_clean_meas = re.sub(r'\s*\([^)]*\)', '', line_u)

        # Check Tagged Size
        if not tagged_size:
            m_ts = re.search(r'(?:TAGGED\s*SIZE|MARKED\s*SIZE|TAGGED)\s*:\s*(.+)', line_u, re.I)
            if m_ts:
                val = m_ts.group(1).strip()
                if val.upper() not in ('MEASUREMENTS:', 'MEASUREMENTS'):
                    tagged_size = val
                    continue
            m_sz = re.search(r'\bSize\s*:?\s*([A-Za-z0-9/\-\s]+(?:\([^\)]+\))?)', line_u, re.I)
            if m_sz:
                val = m_sz.group(1).strip()
                if val.upper() not in ('MEASUREMENTS:', 'MEASUREMENTS'):
                    tagged_size = val
                    prefix = line_u[:m_sz.start()].strip(', ')
                    if prefix:
                        extra_notes.append(prefix)
                    continue

        # Check Measurements
        matched_meas = False
        for std_key, synonyms in meas_key_map:
            if std_key in found_meas:
                continue
            for syn in synonyms:
                pattern = rf'\b{syn}\b\s*:?\s*([0-9.]+\s*(?:\"|\'|in|cm|inch|inches|”|″)?)'
                m_m = re.search(pattern, line_clean_meas, re.I)
                if m_m:
                    val = m_m.group(1).strip()
                    val = re.sub(r'[”″]', '"', val)
                    if re.match(r'^\d+(\.\d+)?$', val):
                        val += '"'
                    found_meas[std_key] = val
                    matched_meas = True
                    break
            if matched_meas:
                break

        if matched_meas:
            continue

        # Condition Notes
        m_cn = re.search(r'(?:CONDITION\s*NOTES|Notes)\s*:\s*(.+)', line_u, re.I)
        if m_cn:
            val = m_cn.group(1).strip()
            if val:
                extra_notes.append(val)
            continue

        if not re.search(r'^(MEASUREMENTS|TAGGED SIZE|CONDITION NOTES|DIMENSIONS|DETAILS|MATERIAL)', line_u, re.I):
            if tagged_size and line_u.lower().startswith('size '):
                continue
            extra_notes.append(line_u)

    cond_notes = ". ".join(extra_notes) if extra_notes else ""

    rows_html = ""
    for k, v in found_meas.items():
        rows_html += f"    <tr><td><strong>{k}</strong></td><td>{v}</td></tr>\n"

    standard_html = f"""<p><strong>TAGGED SIZE:</strong> {tagged_size}</p>
<p><strong>MEASUREMENTS:</strong></p>
<table>
  <tbody>
{rows_html}  </tbody>
</table>
<p><strong>CONDITION NOTES:</strong> {cond_notes}</p>"""

    return standard_html


def check_single_image_bg(item: dict) -> tuple[dict, bool, str]:
    """Sample outer top corner RGB against #F2F1EF."""
    img_url = item.get("img_url", "")
    if not img_url:
        return item, False, "No photo"
    try:
        req = urllib.request.Request(img_url, headers={"User-Agent": "Mozilla/5.0"})
        raw = urllib.request.urlopen(req, timeout=4).read()
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        arr = np.array(img)
        tl = arr[0:30, 0:30].mean(axis=(0, 1))
        tr = arr[0:30, -30:].mean(axis=(0, 1))
        diff_tl = np.linalg.norm(tl - TARGET_RGB)
        diff_tr = np.linalg.norm(tr - TARGET_RGB)
        if diff_tl > 7.0 or diff_tr > 7.0:
            return item, False, f"Background diff: TL {diff_tl:.1f}, TR {diff_tr:.1f}"
        return item, True, "OK"
    except Exception as e:
        return item, True, f"Image fetch bypass ({e})"


def run_site_qa_scan(scope: str = "live", max_pages: int = 50, since_minutes: Optional[int] = None) -> dict:
    shop = get_shop()
    token = get_token()
    if not shop or not token:
        return {"error": "Shopify credentials missing", "scanned": 0}

    url_path = (
        "products.json?limit=250"
        "&fields=id,title,handle,vendor,product_type,status,images,tags,created_at,published_at,body_html,variants"
    )

    page = 0
    scanned = 0
    now_utc = _dt.datetime.now(_dt.timezone.utc)
    cutoff_time = now_utc - _dt.timedelta(minutes=since_minutes) if since_minutes else None

    no_photos: list[dict] = []
    missing_measurements: list[dict] = []
    unstandardized_descriptions: list[dict] = []
    bg_candidates: list[dict] = []

    while url_path and page < max_pages:
        page += 1
        status, data, headers = _api_get(shop, token, url_path)
        if status != 200:
            break
        products = data.get("products", [])
        if not products:
            break

        for p in products:
            status_val = (p.get("status") or "").lower()
            published_at_str = p.get("published_at")
            is_live = status_val == "active" and bool(published_at_str)

            if scope == "live" and not is_live:
                continue

            if cutoff_time and published_at_str:
                try:
                    pub_dt = _dt.datetime.fromisoformat(published_at_str.replace("Z", "+00:00"))
                    if pub_dt < cutoff_time:
                        continue
                except Exception:
                    pass

            scanned += 1
            title = p.get("title", "")
            handle = p.get("handle", "")
            images = p.get("images") or []
            variants = p.get("variants") or []
            total_qty = sum(v.get("inventory_quantity", 0) for v in variants if isinstance(v, dict))

            admin_url = f"https://admin.shopify.com/store/{shop.split('.')[0]}/products/{p.get('id')}"
            product_url = f"https://paststudies.shop/products/{handle}"

            item_info = {
                "id": p.get("id"),
                "title": title,
                "vendor": p.get("vendor", ""),
                "admin_url": admin_url,
                "product_url": product_url,
                "published_at": published_at_str,
                "total_qty": total_qty,
            }

            if not images:
                no_photos.append(item_info)
                continue

            if is_clothing_item(p) and total_qty > 0:
                body_html = p.get("body_html", "")
                is_missing_meas, meas_reason = check_missing_sizing_and_measurements(body_html)
                if is_missing_meas:
                    missing_measurements.append({**item_info, "reason": meas_reason})
                elif not is_standardized_description(body_html):
                    unstandardized_descriptions.append({
                        **item_info,
                        "body_html": body_html,
                        "img_url": images[0].get("src", "") if images else "",
                        "reason": "Non-standard HTML structure"
                    })

            bg_candidates.append({**item_info, "img_url": images[0].get("src", "")})

        link = headers.get("link", "") or headers.get("Link", "")
        next_url = None
        for u, rel in re.findall(r'<([^>]+)>;\s*rel="(\w+)"', link):
            if rel == "next":
                next_url = u
                break
        if not next_url:
            break

        match = re.search(r'/admin/api/[^/]+/(.*)', next_url)
        if match:
            url_path = match.group(1)
        else:
            break

    approved_bg_ids = load_approved_bg_ids()
    bg_candidates = [item for item in bg_candidates if str(item["id"]) not in approved_bg_ids]

    non_standard_bg: list[dict] = []
    if bg_candidates:
        with ThreadPoolExecutor(max_workers=15) as executor:
            futures = [executor.submit(check_single_image_bg, item) for item in bg_candidates]
            for fut in as_completed(futures):
                item, is_ok, bg_reason = fut.result()
                if not is_ok:
                    non_standard_bg.append({**item, "reason": bg_reason})

    return {
        "scanned": scanned,
        "no_photos": no_photos,
        "missing_measurements": missing_measurements,
        "unstandardized_descriptions": unstandardized_descriptions,
        "non_standard_bg": non_standard_bg,
        "error": None,
    }


def format_qa_plain_text(res: dict, title_prefix: str = "Past Studies · Store QA Audit") -> str:
    """Format minimal plain-text message."""
    now = _dt.datetime.now().strftime("%a %b %-d · %H:%M")
    lines = [f"{title_prefix} · {now}"]

    if res.get("error"):
        lines.append(f"\nScan error: {res['error']}")
        return "\n".join(lines)

    scanned = res.get("scanned", 0)
    no_photos = res.get("no_photos", [])
    missing_meas = res.get("missing_measurements", [])
    unstd_desc = res.get("unstandardized_descriptions", [])
    non_std_bg = res.get("non_standard_bg", [])

    lines.append(
        f"\nTotal Live Products Checked: {scanned:,}"
        f"\n  - No photos: {len(no_photos):,}"
        f"\n  - Missing sizing/measurements (In-Stock Clothing): {len(missing_meas):,}"
        f"\n  - Unstandardized descriptions (In-Stock Clothing): {len(unstd_desc):,}"
        f"\n  - Visual QA (#F2F1EF Background): {len(non_std_bg):,}"
    )

    max_items = 10

    if no_photos:
        lines.append(f"\nNO-PHOTO LISTINGS ({len(no_photos)}):")
        for item in no_photos[:max_items]:
            lines.append(f"- {item['title'][:60]}")
            lines.append(f"  {item['admin_url']}")

    if missing_meas:
        lines.append(f"\nMISSING SIZING & MEASUREMENTS — IN-STOCK CLOTHING ({len(missing_meas)}):")
        for item in missing_meas[:max_items]:
            lines.append(f"- {item['title'][:60]}")
            lines.append(f"  Reason: {item['reason']}")
            lines.append(f"  {item['admin_url']}")

    if unstd_desc:
        lines.append(f"\nUNSTANDARDIZED DESCRIPTIONS — IN-STOCK CLOTHING ({len(unstd_desc)}):")
        for item in unstd_desc[:max_items]:
            lines.append(f"- {item['title'][:60]}")
            lines.append(f"  Reason: {item['reason']}")
            lines.append(f"  https://v2.paststudies-tools.com/?pid={item['id']}")

    if non_std_bg:
        lines.append(f"\nVISUAL QA — BACKGROUND DIFF ({len(non_std_bg)}):")
        for item in non_std_bg[:max_items]:
            lines.append(f"- {item['title'][:60]}")
            lines.append(f"  Reason: {item['reason']}")
            lines.append(f"  {item['admin_url']}")

    if not no_photos and not missing_meas and not unstd_desc and not non_std_bg:
        lines.append("\nAll live items passed QA checks.")

    return "\n".join(lines)


def format_qa_email_html(res: dict, title_prefix: str = "Past Studies · Store QA Audit") -> str:
    """Format minimal, elegant HTML email document for Past Studies."""
    now_str = _dt.datetime.now().strftime("%B %d, %Y · %H:%M")
    scanned = res.get("scanned", 0)
    no_photos = res.get("no_photos", [])
    missing_meas = res.get("missing_measurements", [])
    unstd_desc = res.get("unstandardized_descriptions", [])
    non_std_bg = res.get("non_standard_bg", [])

    meas_rows_html = ""
    for item in missing_meas:
        meas_rows_html += f"""
        <tr>
          <td style="padding: 10px 12px; border-bottom: 1px solid #EEEEEE; font-size: 13px;">
            <a href="{item['product_url']}" target="_blank" style="color: #111111; font-weight: 600; text-decoration: none;">{item['title']}</a>
          </td>
          <td style="padding: 10px 12px; border-bottom: 1px solid #EEEEEE; color: #666666; font-size: 12px;">
            {item['reason']}
          </td>
          <td style="padding: 10px 12px; border-bottom: 1px solid #EEEEEE; text-align: right; white-space: nowrap;">
            <a href="{item['admin_url']}" target="_blank" style="color: #111111; font-size: 12px; font-weight: 600; text-decoration: underline;">Shopify</a>
          </td>
        </tr>
        """

    unstd_rows_html = ""
    for item in unstd_desc:
        tools_url = f"https://v2.paststudies-tools.com/?mode=unstandardized&pid={item['id']}"
        unstd_rows_html += f"""
        <tr>
          <td style="padding: 10px 12px; border-bottom: 1px solid #EEEEEE; font-size: 13px;">
            <a href="{item['product_url']}" target="_blank" style="color: #111111; font-weight: 600; text-decoration: none;">{item['title']}</a>
          </td>
          <td style="padding: 10px 12px; border-bottom: 1px solid #EEEEEE; color: #666666; font-size: 12px;">
            {item['reason']}
          </td>
          <td style="padding: 10px 12px; border-bottom: 1px solid #EEEEEE; text-align: right; white-space: nowrap;">
            <a href="{tools_url}" target="_blank" style="background-color: #111111; color: #FFFFFF; padding: 4px 8px; border-radius: 3px; font-size: 11px; font-weight: 600; text-decoration: none; display: inline-block; margin-right: 6px;">Standardize in Tools</a>
            <a href="{item['admin_url']}" target="_blank" style="color: #666666; font-size: 11px; text-decoration: underline;">Shopify</a>
          </td>
        </tr>
        """

    bg_rows_html = ""
    for item in non_std_bg:
        img_tag = f'<img src="{item.get("img_url")}" width="36" height="48" style="object-fit: cover; border-radius: 2px; border: 1px solid #E5E5E5;">' if item.get("img_url") else ''
        tools_url = f"https://v2.paststudies-tools.com/?mode=visual_qa&pid={item['id']}"
        bg_rows_html += f"""
        <tr>
          <td style="padding: 10px 12px; border-bottom: 1px solid #EEEEEE; width: 44px;">
            {img_tag}
          </td>
          <td style="padding: 10px 12px; border-bottom: 1px solid #EEEEEE; font-size: 13px;">
            <a href="{item['product_url']}" target="_blank" style="color: #111111; font-weight: 600; text-decoration: none;">{item['title']}</a>
          </td>
          <td style="padding: 10px 12px; border-bottom: 1px solid #EEEEEE; color: #666666; font-size: 12px;">
            {item['reason']}
          </td>
          <td style="padding: 10px 12px; border-bottom: 1px solid #EEEEEE; text-align: right; white-space: nowrap;">
            <a href="{tools_url}" target="_blank" style="background-color: #111111; color: #FFFFFF; padding: 4px 8px; border-radius: 3px; font-size: 11px; font-weight: 600; text-decoration: none; display: inline-block; margin-right: 6px;">Visual QA Tool</a>
            <a href="{item['admin_url']}" target="_blank" style="color: #111111; font-size: 12px; font-weight: 600; text-decoration: underline;">Shopify</a>
          </td>
        </tr>
        """

    meas_section = f"""
    <div style="margin-top: 28px;">
      <div style="font-size: 12px; font-weight: 700; color: #111111; text-transform: uppercase; letter-spacing: 1px; margin-bottom: 10px;">
        Missing Sizing & Measurements — In-Stock Clothing ({len(missing_meas)})
      </div>
      <table style="width: 100%; border-collapse: collapse; background: #FFFFFF; border: 1px solid #E5E5E5;">
        <thead>
          <tr style="background-color: #FAFAFA; text-align: left; font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px; color: #777777;">
            <th style="padding: 8px 12px; border-bottom: 1px solid #E5E5E5;">Product</th>
            <th style="padding: 8px 12px; border-bottom: 1px solid #E5E5E5;">Detail</th>
            <th style="padding: 8px 12px; border-bottom: 1px solid #E5E5E5; text-align: right;">Action</th>
          </tr>
        </thead>
        <tbody>
          {meas_rows_html}
        </tbody>
      </table>
    </div>
    """ if missing_meas else ''

    unstd_section = f"""
    <div style="margin-top: 28px;">
      <div style="font-size: 12px; font-weight: 700; color: #111111; text-transform: uppercase; letter-spacing: 1px; margin-bottom: 10px; overflow: hidden;">
        <span style="float: left;">Unstandardized Descriptions — In-Stock Clothing ({len(unstd_desc)})</span>
        <a href="https://v2.paststudies-tools.com/?mode=unstandardized" target="_blank" style="float: right; background-color: #111111; color: #FFFFFF; padding: 3px 8px; border-radius: 3px; font-size: 11px; font-weight: 600; text-decoration: none;">Fix All in Tools →</a>
      </div>
      <table style="width: 100%; border-collapse: collapse; background: #FFFFFF; border: 1px solid #E5E5E5;">
        <thead>
          <tr style="background-color: #FAFAFA; text-align: left; font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px; color: #777777;">
            <th style="padding: 8px 12px; border-bottom: 1px solid #E5E5E5;">Product</th>
            <th style="padding: 8px 12px; border-bottom: 1px solid #E5E5E5;">Detail</th>
            <th style="padding: 8px 12px; border-bottom: 1px solid #E5E5E5; text-align: right;">Action</th>
          </tr>
        </thead>
        <tbody>
          {unstd_rows_html}
        </tbody>
      </table>
    </div>
    """ if unstd_desc else ''

    bg_section = f"""
    <div style="margin-top: 28px;">
      <div style="font-size: 12px; font-weight: 700; color: #111111; text-transform: uppercase; letter-spacing: 1px; margin-bottom: 10px; overflow: hidden;">
        <span style="float: left;">Visual QA — Background Diff ({len(non_std_bg)})</span>
        <a href="https://v2.paststudies-tools.com/?mode=visual_qa" target="_blank" style="float: right; background-color: #111111; color: #FFFFFF; padding: 3px 8px; border-radius: 3px; font-size: 11px; font-weight: 600; text-decoration: none;">Review Visual QA →</a>
      </div>
      <table style="width: 100%; border-collapse: collapse; background: #FFFFFF; border: 1px solid #E5E5E5;">
        <thead>
          <tr style="background-color: #FAFAFA; text-align: left; font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px; color: #777777;">
            <th style="padding: 8px 12px; border-bottom: 1px solid #E5E5E5;">Photo</th>
            <th style="padding: 8px 12px; border-bottom: 1px solid #E5E5E5;">Product</th>
            <th style="padding: 8px 12px; border-bottom: 1px solid #E5E5E5;">Detail</th>
            <th style="padding: 8px 12px; border-bottom: 1px solid #E5E5E5; text-align: right;">Action</th>
          </tr>
        </thead>
        <tbody>
          {bg_rows_html}
        </tbody>
      </table>
    </div>
    """ if non_std_bg else ''

    html_doc = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title_prefix}</title>
</head>
<body style="margin: 0; padding: 24px 0; background-color: #FAF9F6; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color: #111111;">
  <div style="max-width: 640px; margin: 0 auto; background-color: #FFFFFF; border: 1px solid #E5E5E5; padding: 28px;">
    
    <!-- Header -->
    <div style="border-bottom: 1px solid #111111; padding-bottom: 16px; margin-bottom: 20px;">
      <div style="font-size: 11px; font-weight: 700; letter-spacing: 1.5px; text-transform: uppercase; color: #666666;">Past Studies</div>
      <div style="font-size: 18px; font-weight: 700; margin-top: 4px; letter-spacing: 0.5px; text-transform: uppercase;">Store QA Audit</div>
      <div style="font-size: 11px; color: #888888; margin-top: 4px;">{now_str}</div>
    </div>

    <!-- Summary Line -->
    <div style="font-size: 13px; color: #444444; background: #FAFAFA; padding: 12px 16px; border: 1px solid #EEEEEE; margin-bottom: 20px;">
      <strong>Live Products Checked:</strong> {scanned:,} &nbsp;&middot;&nbsp; 
      <strong>Missing Sizing:</strong> {len(missing_meas)} &nbsp;&middot;&nbsp; 
      <strong>Unstandardized:</strong> {len(unstd_desc)} &nbsp;&middot;&nbsp; 
      <strong>Visual QA Diff:</strong> {len(non_std_bg)}
    </div>

    {meas_section}
    {unstd_section}
    {bg_section}

    <!-- Footer -->
    <div style="margin-top: 32px; padding-top: 16px; border-top: 1px solid #EEEEEE; font-size: 11px; color: #888888; text-align: left;">
      Past Studies Automated QA &middot; <a href="https://paststudies.shop" style="color: #111111; text-decoration: underline;">paststudies.shop</a>
    </div>

  </div>
</body>
</html>
"""
    return html_doc


def send_missing_measurements_notification(missing_meas: list[dict]) -> bool:
    """Send text/Telegram notification to the Shop phone with titles and direct Shopify admin links."""
    if not missing_meas:
        return True
    
    msg_lines = [f"Missing Sizing & Measurements ({len(missing_meas)} items):"]
    for item in missing_meas:
        title = item.get("title", "Item")
        admin_url = item.get("admin_url", "")
        msg_lines.append(f"• {title}\n  {admin_url}")
    
    msg_text = "\n\n".join(msg_lines)
    
    ok = send_telegram_notif(msg_text)
    if not ok:
        ok = send_discord_notif(msg_text)
    return ok


def send_telegram_notif(plain_text: str) -> bool:
    """Deliver report text to authorized Telegram chat."""
    try:
        from buyee.config import load_config
        from buyee.listen import send_message
        cfg = load_config()
        if cfg.telegram_token and cfg.telegram_authorized_chat_id:
            res = send_message(cfg.telegram_token, cfg.telegram_authorized_chat_id, plain_text)
            return bool(res and res.get("ok"))
    except Exception as e:
        print(f"[site_qa_scanner] Telegram send failed: {e}", file=sys.stderr)
    return False


def send_discord_notif(plain_text: str) -> bool:
    """Deliver report text via Discord Webhook."""
    webhook_url = os.environ.get("DISCORD_WEBHOOK_URL")
    if not webhook_url:
        return False
    try:
        chunks = [plain_text[i:i+1900] for i in range(0, len(plain_text), 1900)]
        for chunk in chunks:
            payload = json.dumps({"content": chunk}).encode("utf-8")
            req = urllib.request.Request(
                webhook_url,
                data=payload,
                headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"}
            )
            urllib.request.urlopen(req, timeout=5)
        return True
    except Exception as e:
        print(f"[site_qa_scanner] Discord send failed: {e}", file=sys.stderr)
    return False


def send_email_notif(recipient_email: str, html_content: str, subject: str = "Past Studies · Store QA Audit") -> bool:
    """Send HTML email report via Resend API or SMTP."""
    out_path = Path("/tmp/paststudies_qa_audit_latest.html")
    out_path.write_text(html_content, encoding="utf-8")

    recipients = [e.strip() for e in recipient_email.split(",") if e.strip()]
    if not recipients:
        return False

    resend_key = os.environ.get("RESEND_API_KEY")
    if resend_key:
        try:
            from_email = os.environ.get("RESEND_FROM", "Past Studies QA <onboarding@resend.dev>")
            payload = json.dumps({
                "from": from_email,
                "to": recipients,
                "subject": subject,
                "html": html_content
            }).encode("utf-8")
            req = urllib.request.Request(
                "https://api.resend.com/emails",
                data=payload,
                headers={
                    "Authorization": f"Bearer {resend_key}",
                    "Content-Type": "application/json",
                    "User-Agent": "Mozilla/5.0 (compatible; PastStudiesQA/1.0)"
                }
            )
            urllib.request.urlopen(req, timeout=10)
            return True
        except Exception as e:
            print(f"[site_qa_scanner] Resend API error: {e}", file=sys.stderr)

    smtp_host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
    smtp_port = int(os.environ.get("SMTP_PORT", 587))
    smtp_user = os.environ.get("SMTP_USER")
    smtp_pass = os.environ.get("SMTP_PASS")

    if not smtp_user or not smtp_pass:
        print(f"[site_qa_scanner] Email delivery disabled: Neither RESEND_API_KEY nor SMTP_USER/SMTP_PASS is set in .env. Report saved to {out_path}", file=sys.stderr)
        return False

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = smtp_user
        msg["To"] = ", ".join(recipients)
        msg.attach(MIMEText(html_content, "html"))

        with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
        return True
    except Exception as e:
        print(f"[site_qa_scanner] Email send error: {e}", file=sys.stderr)
        return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Past Studies Website QA Scanner")
    parser.add_argument("--mode", choices=["full", "recent"], default="full")
    parser.add_argument("--since-minutes", type=int, default=60)
    parser.add_argument("--telegram", action="store_true", help="Send report to Telegram")
    parser.add_argument("--discord", action="store_true", help="Send report to Discord")
    parser.add_argument("--email", type=str, default="", help="Recipient email address")
    parser.add_argument("--standardize", type=str, default="", help="Shopify Product ID to convert body_html to canonical table format")
    args = parser.parse_args()

    if args.standardize:
        pid = args.standardize.strip()
        shop = get_shop()
        token = get_token()
        status, data, _ = _api_get(shop, token, f"products/{pid}.json")
        if status == 200 and data.get("product"):
            p = data["product"]
            old_html = p.get("body_html", "")
            new_html = standardize_description_html(old_html)
            print(f"Product: {p.get('title')}")
            print("--- Standardized HTML ---")
            print(new_html)
            sys.exit(0)
        else:
            print(f"Failed to fetch product {pid}")
            sys.exit(1)

    results = run_site_qa_scan()
    plain_text = format_qa_plain_text(results)
    html_doc = format_qa_email_html(results)

    print(plain_text)

    if args.telegram:
        ok = send_telegram_notif(plain_text)
        print(f"[Delivery] Telegram: {'OK' if ok else 'FAILED'}")

    if args.discord:
        ok = send_discord_notif(plain_text)
        print(f"[Delivery] Discord: {'OK' if ok else 'FAILED'}")

    if args.email:
        ok = send_email_notif(args.email, html_doc)
        print(f"[Delivery] Email to {args.email}: {'OK' if ok else 'FAILED'}")
