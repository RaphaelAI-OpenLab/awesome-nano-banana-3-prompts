# Changelog

## 2026-12-09

- Initialized `RaphaelAI-OpenLab/awesome-nano-banana-3-prompts` for Google's Nano Banana 3 (`gemini-nano-banana-3`, released 2026-12-08) with evergreen `model_variant` support across the Nano Banana 3 / Pro / 2.1 family.
- Added focused trilingual SSR-safe root READMEs (`README.md`, `README.zh-CN.md`, `README.ja-JP.md`) plus `llms.txt`, bilingual paginated category directories (`categories/`), and bilingual full archive index (`docs/ALL_CASES*.md`).
- Enforced a hard **96,000-byte (~93.8 KiB)** UTF-8 ceiling on all root READMEs and paginated catalogs inside both `scripts/build_readme.py` (dynamic trimming & pagination) and `scripts/validate.py` so GitHub preserves inline server-side HTML rendering (SSR).
- Added 8 text-only starter copy-paste templates covering Nano Banana 3's core capabilities (transparent RGBA layers, API editable SVG, precision multi-turn keep-clause edits, brand HEX/font packaging, posters & typography, Bento infographics, multi-reference consistency, and depth/normal/segmentation perception maps).
- Added Directus CMS material sync scaffold (`scripts/sync_cms_materials.py`, `scripts/cms_materials.py`, `.github/workflows/sync-cms-stats.yml` on offset schedule `29 */4 * * *`) with strict R2 prefix allowlisting, zero binary commits, idempotent skip on unchanged records, and clean skip until CMS credentials and collection name are configured.
