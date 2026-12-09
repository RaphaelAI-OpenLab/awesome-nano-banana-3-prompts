"""Regression tests for SSR byte budget, CMS normalization, R2 allowlist, and pagination."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_readme  # noqa: E402
import cms_materials  # noqa: E402
import common  # noqa: E402
import sync_cms_materials  # noqa: E402


class RepoPipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = common.read_config()
        self.templates = common.read_templates(published_only=True)
        self.cap = common.max_ssr_bytes(self.config)

    def test_r2_media_allowlist_blocks_third_party_and_queries(self) -> None:
        self.assertTrue(
            common.is_approved_cms_media_url(
                "https://awesome.raphael.app/materials/abc12345.webp",
                self.config,
            )
        )
        for bad in (
            "https://pbs.twimg.com/media/foo.jpg",
            "http://awesome.raphael.app/materials/abc12345.webp",
            "https://awesome.raphael.app/materials/abc12345.webp?width=800",
            "https://awesome.raphael.app/materials/abc12345.webp#hash",
            "https://awesome.raphael.app/other/abc12345.webp",
            "https://awesome.raphael.app/materials/",
            "",
        ):
            self.assertFalse(common.is_approved_cms_media_url(bad, self.config), msg=bad)

    def test_normalize_records_filters_classifies_and_reconstructs_r2(self) -> None:
        raw_rows = [
            {
                "id": "aa11bb22-cc33-4444-5555-666677778888",
                "title": "Transparent sticker layers test",
                "prompt": "Generate a sticker on a true transparent background with split layers.",
                "status": "published",
                "author_x_url": "https://x.com/example_creator",
                "source_post_url": "https://x.com/example_creator/status/12345",
                "source_published_at": "2026-12-09T01:00:00Z",
                "date_created": "2026-12-09T02:00:00Z",
                "image_url": "https://pbs.twimg.com/media/disallowed.jpg",
                "r2_object_key": "materials/aa11bb22.png",
                "tags": ["sticker"],
            },
            {
                "id": "bb22cc33-dd44-5555-6666-777788889999",
                "title": "Live text layered SVG icon pack",
                "prompt": "Structured vector SVG layout with editable text nodes.",
                "status": "ready",
                "date_created": "2026-12-09T03:00:00Z",
                "image_url": "https://awesome.raphael.app/materials/bb22cc33.png",
            },
            {
                "id": "cc33dd44-draft",
                "title": "Draft item ignored",
                "prompt": "Should be skipped because status is draft.",
                "status": "draft",
            },
            {
                "id": "bb22cc33-dd44-5555-6666-777788889999",
                "title": "Duplicate cms_id ignored",
                "prompt": "Duplicate.",
                "status": "ready",
            },
        ]
        items, total = sync_cms_materials.normalize_records(raw_rows, self.config)
        self.assertEqual(total, 4)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["id"], "cms-bb22cc33")
        self.assertEqual(items[0]["category"], "svg-design-assets")
        self.assertEqual(items[0]["model_variant"], "nano-banana-3")
        self.assertEqual(items[1]["id"], "cms-aa11bb22")
        self.assertEqual(items[1]["category"], "layers-transparent-png")
        self.assertEqual(items[1]["image_url"], "https://awesome.raphael.app/materials/aa11bb22.png")
        self.assertEqual(items[1]["author"], "@example_creator")

    def test_ssr_byte_cap_holds_at_300_cms_items(self) -> None:
        cat_ids = [cat["id"] for cat in self.config["categories"]]
        synthetic_items = [
            {
                "id": f"cms-{i:08x}",
                "cms_id": f"uuid-{i:08d}",
                "model_variant": "nano-banana-3",
                "title": f"Nano Banana 3 long descriptive showcase example #{i} with transparent layers and SVG text",
                "prompt": ("A very detailed multi-sentence Nano Banana 3 prompt describing subject, setting, lighting, HEX #1E4631, and keep clause. " * 6).strip(),
                "category": cat_ids[0] if i < 220 else cat_ids[i % len(cat_ids)],
                "tags": ["nano-banana-3", "layers"],
                "image_url": f"https://awesome.raphael.app/materials/item-{i:04d}.webp",
                "r2_object_key": f"materials/item-{i:04d}.webp",
                "author": f"@creator_{i}",
                "author_url": f"https://x.com/creator_{i}",
                "source_url": f"https://x.com/creator_{i}/status/{100000 + i}",
                "source_published_at": "2026-12-09",
                "added_at": "2026-12-09",
                "date_created": "2026-12-09T04:00:00Z",
                "status": "published",
                "notes": None,
            }
            for i in range(300)
        ]
        store = {
            "collection": "nb3_materials",
            "cms_base_url": "https://raphael-cms.colorepistle.com",
            "media_base_url": "https://awesome.raphael.app/materials/",
            "synced_at": "2026-12-09T06:00:00Z",
            "total_cms_records": 300,
            "items": synthetic_items,
        }
        outputs = build_readme.compute_generated_files(self.config, self.templates, store)
        for rel in ("README.md", "README.zh-CN.md", "README.ja-JP.md", "llms.txt"):
            self.assertIn(rel, outputs)
            self.assertLessEqual(common.utf8_size(outputs[rel]), self.cap, msg=rel)

        # Split category & full archive pages must paginate and stay <= SSR cap.
        self.assertIn("docs/ALL_CASES.p3.md", outputs)
        self.assertIn(f"categories/{cat_ids[0]}.p3.md", outputs)
        for rel, content in outputs.items():
            if rel.startswith(("categories/", "docs/ALL_CASES")):
                self.assertLessEqual(common.utf8_size(content), self.cap, msg=rel)

    def test_sync_to_disk_skips_timestamp_churn_when_unchanged(self) -> None:
        sample_rows = [
            {
                "id": "11223344-5566",
                "title": "HEX locked matcha canister",
                "prompt": "Packaging shot using #F4F1EA and #1E4631.",
                "status": "ready",
                "date_created": "2026-12-09T05:00:00Z",
                "image_url": "https://awesome.raphael.app/materials/11223344.webp",
            }
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            (tmp_root / "content").mkdir()
            (tmp_root / "site.config.json").write_text(json.dumps(self.config), encoding="utf-8")
            with (
                patch.object(common, "ROOT", tmp_root),
                patch.object(cms_materials, "ROOT", tmp_root),
                patch.object(sync_cms_materials, "ROOT", tmp_root),
                patch.object(sync_cms_materials, "fetch_all_materials", return_value=sample_rows),
            ):
                changed1, count1, total1 = sync_cms_materials.sync_to_disk(
                    "https://raphael-cms.colorepistle.com",
                    "dummy-token-value",
                    collection_override="nb3_materials",
                    now=datetime(2026, 12, 9, 6, 0, tzinfo=timezone.utc),
                )
                changed2, count2, total2 = sync_cms_materials.sync_to_disk(
                    "https://raphael-cms.colorepistle.com",
                    "dummy-token-value",
                    collection_override="nb3_materials",
                    now=datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc),
                )
            self.assertTrue(changed1)
            self.assertFalse(changed2)
            self.assertEqual((count1, total1), (1, 1))
            self.assertEqual((count2, total2), (1, 1))

    def test_exact_category_tag_and_hashtag_safety(self) -> None:
        valid = {cat["id"] for cat in self.config["categories"]}
        self.assertEqual(
            sync_cms_materials.classify_category(
                "Generic studio shot",
                "Check out #NanoBanana3 portrait example",
                ["nano-banana-3", "posters-typography"],
                valid,
            ),
            "posters-typography",
        )
        self.assertEqual(
            sync_cms_materials.classify_category(
                "Simple scene",
                "Shot on film #NanoBanana3",
                [],
                valid,
            ),
            "characters-consistency",
        )
        self.assertEqual(
            sync_cms_materials.classify_category(
                "Color locked label",
                "Primary tone #1E4631 on matte paper",
                [],
                valid,
            ),
            "brand-hex-packaging",
        )

    def test_select_featured_items_diversifies_by_source(self) -> None:
        items = [
            {"id": "cms-1", "source_url": "https://x.com/a/status/1", "image_url": "https://awesome.raphael.app/materials/1.jpg"},
            {"id": "cms-2", "source_url": "https://x.com/a/status/1", "image_url": "https://awesome.raphael.app/materials/2.jpg"},
            {"id": "cms-3", "source_url": "https://x.com/a/status/1", "image_url": "https://awesome.raphael.app/materials/3.jpg"},
            {"id": "cms-4", "source_url": "https://x.com/b/status/2", "image_url": "https://awesome.raphael.app/materials/4.jpg"},
            {"id": "cms-5", "source_url": "https://x.com/c/status/3", "image_url": "https://awesome.raphael.app/materials/5.jpg"},
        ]
        picked = [x["id"] for x in build_readme.select_featured_items(items, 4)]
        self.assertEqual(picked, ["cms-1", "cms-4", "cms-5", "cms-2"])


if __name__ == "__main__":
    unittest.main()
