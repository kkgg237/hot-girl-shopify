#!/usr/bin/env python3
import sys, io, json, time, cv2, numpy as np
from PIL import Image, ImageDraw
from pathlib import Path
from dotenv import load_dotenv

APP_DIR = Path('/home/kat/workspace/hot-girl-shopify/japanese-invoice-transcriber')
load_dotenv(APP_DIR / '.env')
sys.path.insert(0, str(APP_DIR))

CROP_PIPELINE_DIR = Path('/home/kat/workspace/hot-girl-shopify/ecomm-crop-pipeline')
if str(CROP_PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(CROP_PIPELINE_DIR))

import studio_crop
from studio_crop import get_http_session

out_dir = Path('/tmp/ecomm_cleanup_overnight')
out_dir.mkdir(parents=True, exist_ok=True)
collage_dir = out_dir / 'collages'
collage_dir.mkdir(parents=True, exist_ok=True)

target_w, target_h = 3193, 4257
target_color = (242, 241, 239) # #F2F1EF

shoe_keywords = ['clog', 'loafer', 'flat', 'slingback', 'boots', 'clogs', 'flats', 'shoes', 'heels', 'sandals', 'sneakers', 'pumps', 'wedges', 'mules', 'ballerina', 'ballet']

def is_background_clean_and_reframed(img_pil):
    """Evaluates if an image is already clean #F2F1EF warm off-white and correctly framed."""
    img_np = np.array(img_pil)
    # Check top corner background color median
    top_bg = np.median(img_np[0:30, 0:30], axis=(0, 1))
    # Target color: R=242, G=241, B=239
    bg_diff = np.max(np.abs(top_bg - np.array([242, 241, 239])))
    
    # Check model height span
    mask = studio_crop.get_alpha_mask_safe(img_pil, 'isnet-general-use')
    ys, xs = np.where(mask > 20)
    if len(ys) == 0:
        return False
        
    head_pct = (ys.min() / float(img_pil.height)) * 100.0
    feet_pct = (ys.max() / float(img_pil.height)) * 100.0
    span_pct = ((ys.max() - ys.min()) / float(img_pil.height)) * 100.0
    
    # If background color is off by > 5 units or model span is not ~91% (89.5% - 92.5%), flag as needing cleanup
    is_bg_ok = bg_diff <= 5.0
    is_framing_ok = (abs(span_pct - 91.0) <= 2.0) and (abs(head_pct - 5.0) <= 2.0)
    
    return is_bg_ok and is_framing_ok

def process_clothing_photo(raw_pil, target_span_pct=91.0):
    src_w, src_h = raw_pil.size
    alpha = studio_crop.get_alpha_mask_safe(raw_pil, 'isnet-general-use')
    
    valid_mask = alpha.copy()
    valid_mask[int(src_h * 0.985):, :] = 0
    ys, xs = np.where(valid_mask > 20)
    
    if len(ys) == 0:
        head_y, feet_y, cx = 0.0, float(src_h), src_w / 2.0
    else:
        head_y = float(ys.min())
        cx = float(np.median(xs))
        col_mask = (xs >= cx - 250) & (xs <= cx + 250)
        feet_y = float(ys[col_mask].max()) if np.any(col_mask) else float(ys.max())

    raw_span_h = feet_y - head_y
    target_span_frac = target_span_pct / 100.0
    crop_h = raw_span_h / target_span_frac
    crop_w = crop_h * (target_w / float(target_h))
    
    crop_bottom = feet_y + (0.04 * crop_h)
    crop_top = crop_bottom - crop_h
    crop_left = cx - (crop_w / 2.0)
    crop_right = crop_left + crop_w

    raw_np = np.array(raw_pil, dtype=np.float32)
    gray = cv2.cvtColor(np.array(raw_pil), cv2.COLOR_RGB2GRAY).astype(np.float32)
    bg_wall_lum = np.median(gray[0:50, 0:50])

    shoe_pixels = (np.abs(gray - bg_wall_lum) > 10.0) & (alpha > 15)
    alpha_float = alpha.astype(np.float32) / 255.0
    alpha_float[shoe_pixels] = 1.0

    fg_weight = np.expand_dims(cv2.GaussianBlur(alpha_float, (5, 5), 0), axis=2)
    bg_weight = 1.0 - fg_weight

    target_bg = np.ones_like(raw_np) * np.array(target_color, dtype=np.float32)
    eq_np = raw_np * fg_weight + target_bg * bg_weight
    eq_pil = Image.fromarray(np.clip(eq_np, 0, 255).astype(np.uint8))

    pad_left = int(max(0, -crop_left))
    pad_top = int(max(0, -crop_top))
    pad_right = int(max(0, crop_right - src_w))
    pad_bottom = int(max(0, crop_bottom - src_h))

    if pad_left > 0 or pad_top > 0 or pad_right > 0 or pad_bottom > 0:
        padded_np = cv2.copyMakeBorder(
            np.array(eq_pil),
            pad_top, pad_bottom, pad_left, pad_right,
            borderType=cv2.BORDER_CONSTANT,
            value=target_color
        )
        eq_pil_padded = Image.fromarray(padded_np)
        crop_left += pad_left
        crop_right += pad_left
        crop_top += pad_top
        crop_bottom += pad_top
    else:
        eq_pil_padded = eq_pil

    crop_box = (int(round(crop_left)), int(round(crop_top)), int(round(crop_right)), int(round(crop_bottom)))
    cropped_pil = eq_pil_padded.crop(crop_box)
    out_pil = cropped_pil.resize((target_w, target_h), Image.LANCZOS)
    return out_pil

def run_overnight_cleanup():
    print("=== STARTING OVERNIGHT E-COMMERCE PHOTO CLEANUP AUDIT ===")
    prods = studio_crop.fetch_active_shopify_products()
    prods_sorted = sorted(prods, key=lambda x: x.get('created_at', str(x['id'])), reverse=True)
    clothing_prods = [p for p in prods_sorted if not any(k in p['title'].lower() for k in shoe_keywords)]
    
    needs_fix_list = []
    
    for idx, p in enumerate(clothing_prods, 1):
        p_id = p['id']
        title = p['title']
        images = p['images']
        
        # Check first image
        if not images:
            continue
            
        req = get_http_session().get(images[0]['src'], timeout=15)
        raw_pil = Image.open(io.BytesIO(req.content)).convert('RGB')
        
        is_clean = is_background_clean_and_reframed(raw_pil)
        if not is_clean:
            needs_fix_list.append(p)
            print(f"Product [{p_id}] \"{title}\" needs cleanup/reframing.")
            
        if len(needs_fix_list) >= 10:
            # Batch max 10 products per overnight run
            break

    if not needs_fix_list:
        print("ALL ACTIVE CLOTHING LISTINGS ARE CLEAN & VERIFIED! Zero items need fixing.")
        return

    print(f"\nProcessing {len(needs_fix_list)} products requiring cleanup...")
    
    for idx, p in enumerate(needs_fix_list, 1):
        p_id = p['id']
        title = p['title']
        images = p['images']
        
        p_dir = out_dir / f'prod_{p_id}'
        p_dir.mkdir(parents=True, exist_ok=True)
        
        processed_paths = []
        for img_idx, img_info in enumerate(images, 1):
            req = get_http_session().get(img_info['src'], timeout=15)
            raw_pil = Image.open(io.BytesIO(req.content)).convert('RGB')
            proc_pil = process_clothing_photo(raw_pil)
            
            save_path = p_dir / f'photo_{img_idx}_{img_info["id"]}.jpg'
            proc_pil.save(save_path, format='JPEG', quality=98, subsampling=0)
            processed_paths.append(save_path)
            
        # Build review collage with guidelines
        thumb_w, thumb_h = 450, 600
        n_photos = len(processed_paths)
        grid_w = (thumb_w * n_photos) + (10 * (n_photos - 1)) + 40
        grid_h = thumb_h + 40
        
        grid = Image.new('RGB', (grid_w, grid_h), (242, 241, 239))
        draw = ImageDraw.Draw(grid)
        
        for p_i, fpath in enumerate(processed_paths):
            t_img = Image.open(fpath).resize((thumb_w, thumb_h), Image.LANCZOS)
            grid.paste(t_img, (20 + p_i * (thumb_w + 10), 20))
            
        draw.line([(10, int(20 + 0.05 * thumb_h)), (grid_w - 10, int(20 + 0.05 * thumb_h))], fill=(220, 40, 40), width=3)
        draw.line([(10, int(20 + 0.96 * thumb_h)), (grid_w - 10, int(20 + 0.96 * thumb_h))], fill=(40, 180, 40), width=3)
        
        collage_path = collage_dir / f'collage_prod_{p_id}.jpg'
        grid.save(collage_path, quality=98)
        
        # Report output (DO NOT PUSH TO SHOPIFY)
        print(f"\n--- REVIEW COLLAGE GENERATED FOR [{p_id}] \"{title}\" ---")
        print(f"MEDIA:{collage_path}")

if __name__ == '__main__':
    run_overnight_cleanup()
