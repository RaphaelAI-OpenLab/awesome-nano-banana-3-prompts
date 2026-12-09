---
name: awesome-nano-banana-3-prompts
description: Query, draft, and structure copy-paste image prompts for Google Nano Banana 3 (gemini-nano-banana-3), covering layer splitting, transparent RGBA PNGs, editable API SVGs, precision multi-turn edits, brand HEX/font locking, multi-reference consistency, infographics, and depth/normal/segmentation maps.
---

# Awesome Nano Banana 3 Prompts Skill

Use this repository as a structured prompt reference for `gemini-nano-banana-3` (and sibling variants `nano-banana-pro` / `nano-banana-2.1`):

1. Read `content/templates.json` for reusable starter prompt blueprints across all 8 categories.
2. Read `content/cms-materials.json` for verified community examples synced from Directus CMS (when populated).
3. Draft prompts using complete descriptive sentences following the formula:
   `[Subject & Details] + [Environment & Setting] + [Lighting, Lens & Medium] + [Quoted Text / HEX Colors / Font Cues] + [Output Mode or Keep Clause]`.
4. For iterative edits, change one element per turn and close with an explicit keep clause (`Change nothing else.`).
5. Wrap exact rendered copy in double quotes and supply `#RRGGBB` HEX tokens for brand colors.
6. When referencing multiple input images, label each image's role up front (`[Reference Image 1: ...]`).
