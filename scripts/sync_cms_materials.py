#!/usr/bin/env python3
"""Pull Nano Banana 3 materials from Directus CMS into content/cms-materials.json."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from cms_materials import read_cms_store
from common import (
    CMS_MATERIALS_PATH,
    ROOT,
    is_approved_cms_media_url,
    is_valid_https_url,
    media_base_url,
    read_config,
)

PAGE_SIZE = 100
DEFAULT_FIELDS = (
    "id",
    "title",
    "prompt",
    "status",
    "author_x_url",
    "source_post_url",
    "source_published_at",
    "tags",
    "notes",
    "date_created",
    "date_updated",
    "image_url",
    "r2_object_key",
)

HEX_COLOR_RE = re.compile(r"#[0-9a-f]{6}\b")

CATEGORY_KEYWORDS = (
    (
        "svg-design-assets",
        ("svg", "vector", "editable text", "live text", "logo", "icon", "矢量", "徽标", "图标", "可编辑文字", "ベクター", "ロゴ"),
    ),
    (
        "layers-transparent-png",
        ("layer", "layers", "rgba", "transparent", "cutout", "background-removal", "background removal", "remove background", "sticker", "badge", "sprite", "png", "图层", "分层", "透明", "抠图", "背景移除", "贴纸", "精灵", "レイヤー", "透過", "切り抜き", "ステッカー"),
    ),
    (
        "3d-isometric-perception",
        ("depth map", "normal map", "surface normal", "segmentation", "orthographic", "isometric", "diorama", "3d", "clay", "深度图", "法线", "分割", "三视图", "等距", "微缩", "剖视", "深度", "法線", "アイソメトリック"),
    ),
    (
        "precision-editing",
        ("replace only", "change nothing else", "keep clause", "inpaint", "mask", "relight", "recolor", "remove ", "swap ", "edit this", "multi-turn", "局部编辑", "替换", "重打光", "换装", "去背景", "修改", "多轮", "マスク", "置換", "編集"),
    ),
    (
        "infographics-diagrams",
        ("infographic", "bento", "diagram", "chart", "cutaway", "x-ray", "explainer", "slide", "deck", "ui", "mockup", "dashboard", "wireframe", "信息图", "图解", "科普", "剖面", "样机", "仪表盘", "インフォグラフィック", "図解"),
    ),
    (
        "brand-hex-packaging",
        ("hex", "packaging", "bottle", "canister", "box", "product shot", "commercial", "ecommerce", "brand", "merch", "perfume", "coffee", "包装", "色号", "商品", "电商", "静物", "产品", "广告", "パッケージ", "商品写真"),
    ),
    (
        "posters-typography",
        ("poster", "typography", "magazine", "photography book", "photobook", "photo book", "printed book", "editorial", "cover", "flyer", "banner", "headline", "billboard", "card", "menu", "swiss grid", "海报", "排版", "字体", "杂志", "摄影书", "画册", "封面", "横幅", "贺卡", "ポスター", "バナー", "表紙"),
    ),
    (
        "characters-consistency",
        ("portrait", "selfie", "character", "consistent", "reference image", "storyboard", "lookbook", "fashion", "comic", "comics", "manhwa", "manga", "illustration", "woman", "man", "person", "cosplay", "人像", "肖像", "自拍", "角色", "一致", "分镜", "漫画", "韩漫", "插画", "穿搭", "ポートレート", "人物", "キャラクター"),
    ),
)


def validate_cms_env(base_url: str, token: str, collection: str) -> None:
    parsed = urlsplit(base_url.strip())
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
        or parsed.username is not None
        or not token
        or not re.fullmatch(r"[A-Za-z0-9._~-]+", token)
        or not collection
        or not re.fullmatch(r"[A-Za-z0-9_]+", collection)
    ):
        raise ValueError(
            "Set CMS_BASE_URL (HTTPS origin), CMS_READ_TOKEN, and site.config.json -> cms.collection."
        )


def fetch_all_materials(
    base_url: str,
    token: str,
    collection: str,
    fields: list[str] | tuple[str, ...] = DEFAULT_FIELDS,
) -> list[dict]:
    """Fetch records from a Directus collection via deterministic offset pagination."""
    validate_cms_env(base_url, token, collection)
    field_param = ",".join(f.strip() for f in fields if str(f).strip())
    rows: list[dict] = []
    offset = 0
    origin = base_url.strip().rstrip("/")
    while True:
        query = urlencode(
            {
                "fields": field_param,
                "sort": "-date_created,-id",
                "limit": PAGE_SIZE,
                "offset": offset,
            }
        )
        req = Request(
            f"{origin}/items/{collection}?{query}",
            headers={"Accept": "application/json", "User-Agent": "Raphael-CMS-Sync/3.0"},
        )
        req.add_unredirected_header("Authorization", f"Bearer {token}")
        with urlopen(req, timeout=30) as resp:
            payload = json.load(resp)
        batch = payload.get("data")
        if not isinstance(batch, list):
            raise ValueError("CMS returned an invalid items payload (missing 'data' array).")
        rows.extend(batch)
        if len(batch) < PAGE_SIZE:
            break
        offset += PAGE_SIZE
    return rows


def extract_author_handle(author_url: str | None, source_url: str | None) -> str:
    for candidate in (author_url, source_url):
        if not candidate:
            continue
        parts = urlsplit(candidate)
        host = (parts.hostname or "").lower().removeprefix("www.")
        segments = [seg for seg in parts.path.split("/") if seg]
        if host in ("x.com", "twitter.com", "github.com", "threads.net") and segments:
            return "@" + segments[0].lstrip("@")
    return ""


def normalize_https_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned if is_valid_https_url(cleaned) else None


def iso_date_part(value: object) -> str | None:
    if not isinstance(value, str) or len(value) < 10:
        return None
    candidate = value[:10]
    return candidate if re.fullmatch(r"\d{4}-\d{2}-\d{2}", candidate) else None


def classify_category(title: str, prompt: str, tags: list[str], valid_categories: set[str]) -> str:
    for tag in tags:
        slug = tag.strip().lower()
        if slug in valid_categories:
            return slug
    haystack = " ".join([title, prompt[:700], " ".join(tags)]).lower()
    for category_id, keywords in CATEGORY_KEYWORDS:
        if category_id not in valid_categories:
            continue
        if any(kw in haystack for kw in keywords):
            return category_id
        if category_id == "brand-hex-packaging" and HEX_COLOR_RE.search(haystack):
            return category_id
    return "characters-consistency" if "characters-consistency" in valid_categories else sorted(valid_categories)[0]


def make_unique_slug(cms_id: str, seen_slugs: set[str]) -> str:
    cleaned = re.sub(r"[^a-z0-9]", "", cms_id.lower()) or "item"
    for width in (8, 12, 16, len(cleaned)):
        candidate = f"cms-{cleaned[:width]}"
        if candidate not in seen_slugs:
            seen_slugs.add(candidate)
            return candidate
    suffix = 2
    while f"cms-{cleaned}-{suffix}" in seen_slugs:
        suffix += 1
    candidate = f"cms-{cleaned}-{suffix}"
    seen_slugs.add(candidate)
    return candidate


def normalize_records(raw_rows: list[dict], config: dict) -> tuple[list[dict], int]:
    cms_cfg = config.get("cms") or {}
    allowed_statuses = {str(s).strip().lower() for s in (cms_cfg.get("allowed_statuses") or ["ready", "published"])}
    valid_categories = {cat["id"] for cat in config["categories"]}
    supported_variants = set((config.get("model") or {}).get("supported_variants") or [])
    default_variant = str(cms_cfg.get("default_model_variant") or "nano-banana-3")
    base_parts = urlsplit(media_base_url(config))
    base_origin = f"{base_parts.scheme}://{base_parts.netloc}/"

    items: list[dict] = []
    seen_cms_ids: set[str] = set()
    seen_slugs: set[str] = set()

    for row in raw_rows:
        if not isinstance(row, dict):
            continue
        status = str(row.get("status") or "").strip().lower()
        if status and status not in allowed_statuses:
            continue
        cms_id = str(row.get("id") or "").strip()
        title = str(row.get("title") or "").strip()
        prompt = str(row.get("prompt") or "").strip()
        if not cms_id or not title or not prompt or cms_id in seen_cms_ids:
            continue
        seen_cms_ids.add(cms_id)

        raw_tags = row.get("tags")
        tags = [str(tag).strip() for tag in raw_tags if str(tag).strip()] if isinstance(raw_tags, list) else []

        image_url = normalize_https_url(row.get("image_url"))
        if image_url and not is_approved_cms_media_url(image_url, config):
            image_url = None
        r2_key = str(row.get("r2_object_key") or "").strip() or None
        if not image_url and r2_key:
            candidate = base_origin + r2_key.lstrip("/")
            if is_approved_cms_media_url(candidate, config):
                image_url = candidate

        source_url = normalize_https_url(row.get("source_post_url"))
        author_url = normalize_https_url(row.get("author_x_url"))
        author = extract_author_handle(author_url, source_url)
        added_at = iso_date_part(row.get("date_created")) or datetime.now(timezone.utc).strftime("%Y-%m-%d")

        raw_variant = str(row.get("model_variant") or "").strip()
        model_variant = raw_variant if (raw_variant and (not supported_variants or raw_variant in supported_variants)) else default_variant

        items.append(
            {
                "id": make_unique_slug(cms_id, seen_slugs),
                "cms_id": cms_id,
                "model_variant": model_variant,
                "title": title,
                "prompt": prompt,
                "category": classify_category(title, prompt, tags, valid_categories),
                "tags": tags,
                "image_url": image_url,
                "r2_object_key": r2_key,
                "author": author,
                "author_url": author_url,
                "source_url": source_url,
                "source_published_at": iso_date_part(row.get("source_published_at")),
                "added_at": added_at,
                "date_created": str(row.get("date_created") or "").strip() or None,
                "status": status or "ready",
                "notes": str(row.get("notes") or "").strip() or None,
            }
        )

    items.sort(key=lambda item: (item.get("date_created") or item["added_at"], item["cms_id"]), reverse=True)
    return items, len(raw_rows)


def sync_to_disk(
    base_url: str,
    token: str,
    *,
    collection_override: str = "",
    force_timestamp: bool = False,
    now: datetime | None = None,
) -> tuple[bool, int, int]:
    config = read_config()
    cms_cfg = config.get("cms") or {}
    collection = (collection_override or str(cms_cfg.get("collection") or "")).strip()
    fields = cms_cfg.get("fields") or list(DEFAULT_FIELDS)
    raw_rows = fetch_all_materials(base_url, token, collection, fields=fields)
    items, total_count = normalize_records(raw_rows, config)

    existing = read_cms_store(config)
    normalized_origin = base_url.strip().rstrip("/")
    data_changed = (
        items != (existing.get("items") or [])
        or total_count != existing.get("total_cms_records")
        or existing.get("collection") != collection
        or existing.get("cms_base_url") != normalized_origin
        or existing.get("media_base_url") != media_base_url(config)
        or not (ROOT / CMS_MATERIALS_PATH).is_file()
    )
    if not data_changed and not force_timestamp:
        return False, len(items), total_count

    ts = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(microsecond=0)
    payload = {
        "collection": collection,
        "cms_base_url": normalized_origin,
        "media_base_url": media_base_url(config),
        "synced_at": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_cms_records": total_count,
        "items": items,
    }
    target = ROOT / CMS_MATERIALS_PATH
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return True, len(items), total_count


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collection", default="", help="Optional Directus collection override.")
    parser.add_argument("--force-timestamp", action="store_true", help="Refresh synced_at even when items are unchanged.")
    parser.add_argument(
        "--skip-if-unconfigured",
        action="store_true",
        help="Exit 0 cleanly when cms.enabled is false, cms.collection is blank, or CMS env vars are not set yet.",
    )
    args = parser.parse_args()

    config = read_config()
    cms_cfg = config.get("cms") or {}
    collection = (args.collection or str(cms_cfg.get("collection") or "")).strip()
    base_url = os.environ.get("CMS_BASE_URL", "").strip()
    token = os.environ.get("CMS_READ_TOKEN", "").strip()
    enabled = bool(cms_cfg.get("enabled", False)) or bool(args.collection)

    if args.skip_if_unconfigured and (not enabled or not collection or not base_url or not token):
        print("CMS sync is not configured yet (awaiting cms.enabled, cms.collection, CMS_BASE_URL, and CMS_READ_TOKEN); skipping cleanly.")
        return 0

    try:
        changed, synced_count, total_count = sync_to_disk(
            base_url,
            token,
            collection_override=collection,
            force_timestamp=args.force_timestamp,
        )
    except HTTPError as exc:
        print(f"CMS sync request failed (HTTP {exc.code}).", file=sys.stderr)
        return 1
    except (URLError, OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        print(f"CMS sync failed: {exc}", file=sys.stderr)
        return 1

    if changed:
        print(f"Synced {synced_count} CMS materials (total records: {total_count}) into {CMS_MATERIALS_PATH}.")
    else:
        print(f"No CMS changes detected ({synced_count} materials, total records: {total_count}); skipped timestamp churn.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
