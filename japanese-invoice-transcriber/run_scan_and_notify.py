import sys
import io
import os
import math
import json
import time
import requests
import numpy as np
from PIL import Image
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, '/home/kat/workspace/hot-girl-shopify/japanese-invoice-transcriber')
import dotenv
dotenv.load_dotenv('/home/kat/workspace/hot-girl-shopify/japanese-invoice-transcriber/.env')

from studio_crop import fetch_active_shopify_products

from requests.adapters import HTTPAdapter

headers = {
    'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
}

def analyze_image(session, img):
    img_id = img['id']
    img_url = img['src']
    try:
        delimiter = "&" if "?" in img_url else "?"
        fetch_url = f"{img_url}{delimiter}width=600"
        resp = session.get(fetch_url, timeout=12)
        resp.raise_for_status()
        pil_img = Image.open(io.BytesIO(resp.content)).convert('RGB')
        arr = np.array(pil_img, dtype=np.float32)
        h, w, _ = arr.shape

        lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]

        top_h = max(1, int(h * 0.03))
        bot_h = max(1, int(h * 0.03))
        left_w = max(1, int(w * 0.03))
        right_w = max(1, int(w * 0.03))

        top_band = lum[:top_h, :]
        bot_band = lum[-bot_h:, :]
        left_band = lum[:, :left_w]
        right_band = lum[:, -right_w:]

        top_mean = float(np.mean(top_band))
        bot_mean = float(np.mean(bot_band))
        left_mean = float(np.mean(left_band))
        right_mean = float(np.mean(right_band))
        side_mean = float((left_mean + right_mean) / 2.0)
        min_edge = float(min(top_mean, bot_mean, left_mean, right_mean))

        border_mask = np.zeros((h, w), dtype=bool)
        border_mask[:top_h, :] = True
        border_mask[-bot_h:, :] = True
        border_mask[:, :left_w] = True
        border_mask[:, -right_w:] = True

        border_pixels_lum = lum[border_mask]
        border_pixels_rgb = arr[border_mask]

        full_border_b = float(np.mean(border_pixels_lum))
        pct_below_250 = float(np.mean(border_pixels_lum < 250.0) * 100.0)

        mean_r = float(np.mean(border_pixels_rgb[:, 0]))
        mean_g = float(np.mean(border_pixels_rgb[:, 1]))
        mean_b = float(np.mean(border_pixels_rgb[:, 2]))
        dist_pure_white = math.sqrt((255.0 - mean_r)**2 + (255.0 - mean_g)**2 + (255.0 - mean_b)**2)

        c_size = 30
        tl_corner = float(np.mean(lum[:c_size, :c_size]))
        tr_corner = float(np.mean(lum[:c_size, -c_size:]))
        bl_corner = float(np.mean(lum[-c_size:, :c_size]))
        br_corner = float(np.mean(lum[-c_size:, -c_size:]))
        min_corner = float(min(tl_corner, tr_corner, bl_corner, br_corner))

        reasons = []
        if full_border_b < 240.0:
            reasons.append(f"Severe Non-White BG (mean={full_border_b:.1f})")
        elif full_border_b < 248.0 or top_mean < 248.0 or side_mean < 248.0 or pct_below_250 > 10.0:
            reasons.append(f"Non-White BG/Falloff (mean={full_border_b:.1f}, top={top_mean:.1f})")

        if min_edge < 230.0:
            reasons.append(f"Heavy Edge/Floor Shadow (min_edge={min_edge:.1f})")

        if min_corner < 228.0:
            reasons.append(f"Heavy Corner Vignette (min_corner={min_corner:.1f})")

        if dist_pure_white > 25.0:
            reasons.append(f"Off-White Warm Cast (dist={dist_pure_white:.1f})")

        needs_fix = len(reasons) > 0

        return {
            'img_id': img_id,
            'needs_fix': needs_fix,
            'reasons': reasons,
            'full_border_b': full_border_b,
            'top_mean': top_mean,
            'side_mean': side_mean,
            'min_edge': min_edge,
            'min_corner': min_corner,
            'pct_below_250': pct_below_250,
            'dist_pure_white': dist_pure_white
        }
    except Exception as e:
        return {
            'img_id': img_id,
            'needs_fix': True,
            'reasons': [f"Download Error: {e}"]
        }

def process_product(session, prod):
    prod_id = prod['id']
    title = prod['title']
    images = prod['images']
    
    img_results = []
    for img in images:
        res = analyze_image(session, img)
        img_results.append(res)
        
    fix_count = sum(1 for r in img_results if r['needs_fix'])

    # Summarize issues
    issue_counts = {}
    for r in img_results:
        for reason in r['reasons']:
            base_reason = reason.split(' (')[0]
            issue_counts[base_reason] = issue_counts.get(base_reason, 0) + 1
            
    return {
        'id': prod_id,
        'title': title,
        'status': prod.get('status', 'ACTIVE'),
        'total_photos': len(images),
        'fix_count': fix_count,
        'img_results': img_results,
        'issue_counts': issue_counts
    }

def send_discord_notification(webhook_url, content_chunks):
    for i, chunk in enumerate(content_chunks):
        payload = {"content": chunk}
        sent = False
        attempts = 0
        while not sent and attempts < 5:
            attempts += 1
            try:
                r = requests.post(
                    webhook_url,
                    json=payload,
                    headers={'Content-Type': 'application/json', 'User-Agent': headers['User-Agent']},
                    timeout=10
                )
                if r.status_code == 429:
                    retry_after = r.json().get('retry_after', 2.0)
                    print(f"Discord rate limit 429 reached. Sleeping {retry_after}s before retry...", flush=True)
                    time.sleep(retry_after + 0.5)
                    continue
                r.raise_for_status()
                print(f"Discord webhook chunk {i+1}/{len(content_chunks)} sent successfully.", flush=True)
                sent = True
                time.sleep(1.0)
            except Exception as e:
                print(f"Error sending Discord webhook chunk {i+1} (attempt {attempts}): {e}", flush=True)
                time.sleep(2.0)

def main():
    print("Fetching active Shopify products via studio_crop.fetch_active_shopify_products()...", flush=True)
    products = fetch_active_shopify_products()
    print(f"Total active/draft products retrieved: {len(products)}", flush=True)

    session = requests.Session()
    session.headers.update(headers)
    adapter = HTTPAdapter(pool_connections=100, pool_maxsize=100)
    session.mount('https://', adapter)
    session.mount('http://', adapter)

    audited_products = []
    total_count = len(products)
    with ThreadPoolExecutor(max_workers=80) as executor:
        future_to_prod = {executor.submit(process_product, session, prod): prod for prod in products}
        for i, future in enumerate(as_completed(future_to_prod), start=1):
            res = future.result()
            audited_products.append(res)
            if i % 100 == 0 or i == total_count:
                print(f"Progress: {i}/{total_count} products audited...", flush=True)

    # Sort back by original product order (newest first)
    prod_order = {p['id']: i for i, p in enumerate(products)}
    audited_products.sort(key=lambda x: prod_order.get(x['id'], 0))

    needs_fix_list = [p for p in audited_products if p['fix_count'] > 0]
    clean_list = [p for p in audited_products if p['fix_count'] == 0]

    total_photos = sum(p['total_photos'] for p in audited_products)
    total_fix_photos = sum(p['fix_count'] for p in audited_products)

    print("\n--- AUDIT SUMMARY ---")
    print(f"Total Products Audited: {len(audited_products)}")
    print(f"Total Photos Audited: {total_photos}")
    print(f"Products Needing Studio Crop Fix: {len(needs_fix_list)}")
    print(f"Clean Products: {len(clean_list)}")
    print(f"Photos Needing Fix: {total_fix_photos}")

    # Build Discord Notification Payload
    discord_chunks = []
    header_str = (
        f"📸 **Studio Crop Background Scan Audit Report** 📸\n"
        f"**Active Listings Scanned:** {len(audited_products)} | **Total Photos:** {total_photos}\n"
        f"**Items Needing Background Fixes:** {len(needs_fix_list)} ({total_fix_photos} photos total)\n"
        f"**Clean Listings:** {len(clean_list)}\n"
        f"--------------------------------------------------\n"
    )

    current_chunk = header_str
    if not needs_fix_list:
        current_chunk += "✅ All scanned active listings have clean studio white backgrounds!"
        discord_chunks.append(current_chunk)
    else:
        current_chunk += "⚠️ **Listings Needing Studio Crop Background Fixes:**\n"
        for p in needs_fix_list:
            reasons_str = ", ".join([f"{k} ({v}x)" for k, v in p['issue_counts'].items()])
            item_line = f"• **{p['title']}**\n  └ ID: `{p['id']}` | Fix Needed: **{p['fix_count']}/{p['total_photos']} photos**\n  └ Issues: _{reasons_str}_\n"
            
            if len(current_chunk) + len(item_line) > 1800:
                discord_chunks.append(current_chunk)
                current_chunk = ""
            current_chunk += item_line
            
        if current_chunk:
            discord_chunks.append(current_chunk)

    webhook_url = os.environ.get("DISCORD_WEBHOOK_URL")
    if webhook_url:
        print("\nSending Discord Webhook notification...")
        send_discord_notification(webhook_url, discord_chunks)
    else:
        print("\nDISCORD_WEBHOOK_URL not set. Skipping Discord notification.")

    # Write output JSON report to /tmp/studio_crop_audit_report.json
    report_file = "/tmp/studio_crop_audit_report.json"
    with open(report_file, "w") as f:
        json.dump({
            "total_products": len(audited_products),
            "total_photos": total_photos,
            "needs_fix_products_count": len(needs_fix_list),
            "needs_fix_photos_count": total_fix_photos,
            "needs_fix_items": needs_fix_list,
            "clean_items": clean_list
        }, f, indent=2)

    print(f"\nAudit complete. Saved json report to {report_file}")

if __name__ == '__main__':
    main()
