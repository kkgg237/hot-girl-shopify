# Rules & standards

Documented copy/quality standards for the invoice-transcriber tools. The
prompt in code is the source of truth; this file is the human-readable
standard so the intent survives prompt edits.

## Invoice item titles (proposed title)

Composed by `pricing.compose_title()` from the structured fields the
transcriber extracts — never from description text. Order is fixed per
category (`heuristics/rules.yaml` `title_format`), e.g. bags:
`[Era] Brand [Model] [Size] [Color] [Style] [Pattern] [Material] Type`.
Gates: manual `override_title` wins; blank brand → "Vintage" (see Brands → Vintage); era only if a
4-digit year (or an allowlisted decade); only "deluxe" materials survive;
adjacent/overlapping tokens deduped.

**House style** (2026-12-03, measured against 140 published Shopify titles):
- Brand sub-lines roll up to the house: Burberry Blue/Black Label, Burberry
  London, Burberrys → **Burberry**; M Missoni → **Missoni**; Lanvin en Bleu →
  **Lanvin**. "Blue Label" etc. never appear as a model name or a colour.
- Every Saint Laurent spelling → **Yves Saint Laurent** (vendor and title).
- No "Made in X" in titles (origin stays on the item).
- No letter sizes (S/M/L/XL/F) on apparel; numeric sizes ("40") and bag sizes
  ("MM", "25") stay.
- Short skirts are **Mini Skirt**; dresses only say Mini when the listing does.
  "Short Sleeve"/"Long Sleeve" are never read as garment length.
- A generic check on Burberry is **Nova Check**.
- No doubled words: "Fox Fur Fur Coat" → "Fox Fur Coat"; style words that
  repeat the type are dropped ("Knit Knit Top" → "Knit Top").
- レースアップ is **Lace-Up**, not Lace.

**Vendor vs title for sub-labels** (2026-12-03): the **vendor** is always the
main designer (Just Cavalli → Roberto Cavalli, Pleats Please → Issey Miyake,
Emporio Armani → Giorgio Armani, DKNY → Donna Karan); the **title keeps the
sub-label** as written in `rules.yaml` `sub_labels` ("Just Cavalli Red Dress").
Exceptions where published titles use the house name: Burberry Blue/Black
Label, Burberry London, Burberrys → "Burberry"; M Missoni → "Missoni"; Lanvin
en Bleu → "Lanvin".

**Brands → Vintage** (2026-12-03): only designer labels keep their name —
`rules.yaml` `designer_brands`, plus every canonical brand and tier brand.
Anything else (fur makers like Rotiny / Saga Fox, small or department-store
labels) is stored blank at parse time, so vendor and title read **Vintage**.
Levi's and Miss Sixty are always brands. To keep a new label, add it to
`designer_brands`.

**Only what the listing says** (2026-12-03): nothing is filled in unless the
original listing states it. Era, model name and model size are checked against
the original (Japanese) text — Japanese model spellings (トロッター = Trotter,
カハラ = Kahala) and Chanel season codes (96P = 1996) count; "ヴィンテージ" alone
is not an era. The Haiku second pass may only fill values the listing supports.
Brand defaults (`extractors.APPLY_BRAND_ARCHETYPES`) are off. **Exception:** the
curated model-era table (`rules.yaml` `model_era`, e.g. Dior Trotter → 00's,
Fendi Mamma Baguette → 90's) still adds an era to titles — the owner chose to keep
it (`pricing._ERA_FROM_MODEL_DB = True`).

**Shoe size** (2026-06-18): shoe titles end with `Size <EU>` when the invoice
records one — e.g. `Chanel Shoes Size 37`, `Chanel Black Leather Sandals Size
36.5`. There's no structured size field, so `pricing._extract_shoe_size()` reads
the **European** size from `condition_notes` → `description_english` →
`description_original` (prefers `EU 39` / `size 37.5C`; a bare 34–47 number is
trusted only on the LLM-clean fields). The **cm foot-length** (24.5cm) is never
used. Scoped to the SHOES template only — non-shoes never gain a size suffix.

**SEO backbone check** (`pricing.title_backbone_issues()`): presence-only —
every title needs Brand + Type + Color, and bags also need a Model. The
Cost-table "title check" column shows ✓ or "⚠ add color, model" so sparse
titles are visible; fill the row fields and the title recomposes. Order is NOT
enforced (that's compose_title's job).

**Learning from edits:** manual title edits are logged to
`title_corrections.jsonl` (now with full field snapshot). `title_learning.build_learned_titles()`
distils the **rich (≥3 tokens), unambiguous (1:1)** computed→override mappings;
`compose_title` replays them so an item that would produce a title you already
fixed gets your version automatically. Sparse/ambiguous corrections are NOT
auto-applied (a bare "Chanel Pumps" maps to many real items).

**Fattening thin titles (Cost review buttons):**
- **Re-parse descriptions** (`app.reparse_descriptions`) — free/instant; re-runs
  `extractors.fill_missing_fields` (normally transcribe-time only) over the
  item descriptions to fill blank fields. Helps when the info is in the text.
- **Enrich (web + photo)** (`buyee.research.enrich_invoice`) — for thin-title
  items only; parses JA/EN description, web-searches similar listings, and
  escalates to **photo vision** (reads the item photo from the PDF). Fills only
  blanks, caches to `output/listings/`, costs an API call per item. Use this
  when the missing field (usually colour) isn't in the description text at all.
- The flag is advisory only — publishing/push never blocks on it.

## Bulk Drop Audit — condition grading

Enforced in `drop_audit.py` → `build_generation_prompt()` (the
`condition_observations` + `condition_notes` keys) and structurally checked in
`audit_generated_description()`. Tests in `tests/test_drop_audit.py`.

### Mechanism

The `N/10` score is produced by the vision model (`claude-sonnet-4-5`) in a
single call over up to 8 Shopify photos (800px CDN renditions). There is no
separate scoring algorithm — accuracy comes from the prompt. Two guards make
the number consistent:

1. **Reason-then-score.** The model first fills `condition_observations`: a
   per-area inspection (exterior front/back, corners & edges, hardware,
   interior, base) recording only what is visible, or `"<area>: not shown"`.
   The grade must follow from that evidence. This field is parsed but **not
   rendered** into the listing — it is a private scratchpad.
2. **Fixed rubric** anchors what each score means.

### Scoring rubric — 1–10 mapped to TheRealReal tiers

The score maps to a named tier, and the **first sentence of the condition note
is the tier's standardized phrase** (mirrors TheRealReal's condition standards).

| Score | Tier | Standardized first sentence |
|-------|------|-----------------------------|
| 10  | Pristine  | New, unused condition. |
| 9   | Excellent | Like new with no visible signs of wear. |
| 8   | Very Good | Minor signs of wear. |
| 7   | Good      | Moderate signs of wear. |
| 6   | Fair      | Heavy signs of wear. |
| 1–5 | As Is     | Extensive signs of wear; may require repair. |

Format: `N/10 (Tier) – <standardized first sentence> <specific visible flaws>`.

Anti-inflation rule: wear visible in **multiple** areas cannot be Very Good (8)
or above.

### Voice rules for condition notes

- **Grade only from visible evidence.** Never invent, guess, or hallucinate
  wear, marks, soiling, repairs, or restoration. Unseen areas get a warning,
  not a description. Ungradeable photos → `condition_notes = "Needs review"`
  plus a warning.
- **Standardized first sentence** = the tier phrase above; then add the
  specific visible flaws, enough to disclose every flaw. No fixed sentence cap.
- **Dry, factual, terse.** One flaw per sentence, no redundancy — never
  "Moderate wear throughout" AND "corner and edge wear present".
- **Rough locations** ("front and back leather"), not exhaustive detail ("the
  lower front panel and edges").
- **No editorializing adjectives** (bright, gorgeous, presents well, character,
  well kept) and **no alarmist words** (damaged, stained, dirty, heavy wear,
  discoloration) — name the specific spot instead.

Approved style example:

> 8/10 (Very Good) – Minor signs of wear. Light corner rubbing and faint
> surface scratches to the hardware. Interior clean.

### Known accuracy levers (not yet applied)

- Send detail shots at 1200–1500px; fine scuffs/edge fraying are lost at 800px.
- Raise the 8-image cap if listings have more angles.
- A dedicated condition-only model pass (separate from description copy).

## Image Quality & Resolution Standards (MANDATORY)

Enforced across all image processing pipelines (`studio_crop.py`, `tabletop_exposure.py`, `crop_pipeline`, and any future photo editing skills).

### Core Quality Directive
**NEVER reduce or degrade image quality during photo processing.**

1. **Zero Resolution Downscaling:** Background equalization and studio lighting skills MUST preserve 100% of the original photo's native pixel dimensions (e.g. `2780x4171`, `4000x6000`). Never cap or shrink photo resolution unless explicitly executing a canvas framing skill (such as Mode 2 3:4 Auto-Crop).
2. **Full Chroma Preservation (`subsampling=0`):** All JPEG exports MUST use 4:4:4 uncompressed chroma format (`subsampling=0`). Default 4:2:0 subsampling cuts color resolution in half and causes fuzzy edges on delicate mesh, stitching, and vibrant patterns.
3. **Maximum JPEG Export Quality (`quality=98`):** All photo exports MUST use `quality=98` or higher to eliminate JPEG compression artifacts.
4. **Color Profile Retention (`icc_profile`):** Always retain the source image's embedded ICC color profile so camera sRGB color fidelity is identical across browsers and mobile displays.
5. **Decoupled AI Segmentation:** Compute AI background segmentation masks on lightweight thumbnails (`max_dim=1200`), then upscale the mask with `LANCZOS` interpolation and apply it directly to the **100% full-resolution original photo**. This guarantees low RAM usage and instant speed without altering a single pixel of the subject or garment resolution.

## Weekly catalogue report & fixes

`catalog_report.py` emails a grouped, report-only summary every Sunday 18:00
Central; Website Audit → "Weekly report & fixes" applies the fixes you tick
(review → confirm, undo per batch; deletes can't be undone).

**Ready to publish:** anything **with photos that isn't on the website** (any
status, any quantity). QA must pass before it can be published: no vendor/title
problems, has a price, has a description — and for clothing, the standard
description table plus size or measurements. "No product type" is only a note.
Publishing sets it Active on the Online Store (undoable).

**Should be deleted:** quantity 0 with **no photos**, on or off the website.
Anything with photos is kept (owner's rules, 2026-12-03).

**Report title checks:** house/sub-labels in titles ("Burberry London",
"M Missoni", "Pleats Please") are fine for now — only the vendor must be the main
designer. "Pleats Pleats Please" is not a doubled-word error. YSL titles still
say "Yves Saint Laurent".
