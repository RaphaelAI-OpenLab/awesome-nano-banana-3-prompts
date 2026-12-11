"""CMS-synced Nano Banana 3 materials: store helpers and detail-page rendering."""

from __future__ import annotations

import datetime as dt
import re

from common import (
    CMS_MATERIALS_PATH,
    DEFAULT_MEDIA_BASE_URL,
    GENERATED_MARKER,
    ROOT,
    code_block,
    detail_language,
    html_attr,
    is_approved_cms_media_url,
    is_valid_https_url,
    localized,
    md_escape,
    md_link,
    media_base_url,
    read_json,
    root_readme_name,
)


def empty_cms_store(config: dict | None = None) -> dict:
    cms = (config or {}).get("cms") or {}
    return {
        "collection": str(cms.get("collection") or ""),
        "cms_base_url": "",
        "media_base_url": media_base_url(config) if config else DEFAULT_MEDIA_BASE_URL,
        "synced_at": None,
        "total_cms_records": 0,
        "items": [],
    }


def read_cms_store(config: dict | None = None) -> dict:
    path = ROOT / CMS_MATERIALS_PATH
    if not path.is_file():
        return empty_cms_store(config)
    data = read_json(CMS_MATERIALS_PATH)
    if not isinstance(data, dict):
        raise ValueError(f"{CMS_MATERIALS_PATH}: expected a JSON object")
    return data


def read_cms_materials(config: dict | None = None) -> list[dict]:
    items = read_cms_store(config).get("items") or []
    return [item for item in items if isinstance(item, dict)]


def cms_case_path(item: dict, language: str, *, prefix: str = "") -> str:
    dlang = detail_language(language)
    return f"{prefix}cases/{item['id']}/{root_readme_name(dlang)}"


def category_doc_name(category_id: str, language: str, page: int = 1) -> str:
    dlang = detail_language(language)
    suffix = "" if page == 1 else f".p{page}"
    lang_ext = "" if dlang == "en" else f".{dlang}"
    return f"{category_id}{suffix}{lang_ext}.md"


def gallery_doc_name(language: str, page: int = 1) -> str:
    dlang = detail_language(language)
    suffix = "" if page == 1 else f".p{page}"
    lang_ext = "" if dlang == "en" else f".{dlang}"
    return f"ALL_CASES{suffix}{lang_ext}.md"


def render_cms_detail(item: dict, config: dict, language: str) -> str:
    """Render standalone English or Simplified Chinese Markdown detail page for a CMS record."""
    dlang = detail_language(language)
    zh = dlang == "zh-CN"
    t = lambda en, cn: cn if zh else en

    home = f"../../{root_readme_name(dlang)}"
    cat_doc = f"../../categories/{category_doc_name(item['category'], dlang, 1)}"
    cat_map = {cat["id"]: localized(cat["label"], dlang) for cat in config["categories"]}
    cat_label = cat_map.get(item["category"], item["category"])
    variant = item.get("model_variant") or (config.get("cms") or {}).get("default_model_variant") or "nano-banana-3"
    try_url = ((config.get("site") or {}).get("try_urls") or {}).get(dlang) or (config.get("site") or {}).get("homepage_url", "https://raphael.app")

    lang_switch = (
        f"[English](README.md) · **简体中文**"
        if zh
        else f"**English** · [简体中文](README.zh-CN.md)"
    )

    lines = [
        GENERATED_MARKER,
        "",
        f"# {md_escape(item['title'])}",
        "",
        f"{md_link(t('← Home', '← 返回首页'), home)} · "
        f"{md_link(cat_label, cat_doc)} · "
        f"{md_link(t('All synced cases', '全部收录索引'), f'../../docs/{gallery_doc_name(dlang, 1)}')} · "
        f"{lang_switch}",
        "",
        f"**`{variant}`** · `{cat_label}` · {t('Collected', '收录日期')}: `{item['added_at']}`",
        "",
    ]

    if item.get("image_url"):
        img_url = item["image_url"]
        alt = html_attr(item["title"])
        lines += [
            f"## {t('Visual Example', '实测效果图')}",
            "",
            f'<a href="{html_attr(img_url)}"><img src="{html_attr(img_url)}" alt="{alt}" width="720" /></a>',
            "",
            md_link(t("Open full-resolution R2 image", "查看 R2 高清原图"), img_url),
            "",
        ]

    lines += [
        f"## {t('Prompt', '原始提示词')}",
        "",
        code_block(item["prompt"], "text"),
        "",
        f"## {t('Attribution & Metadata', '来源与元信息')}",
        "",
        f"- **ID**: `{item['id']}` (CMS: `{item['cms_id']}`)",
        f"- **{t('Model variant (source-reported)', '模型版本（来源标注）')}**: `{variant}`",
        f"- **{t('Category', '分类')}**: {md_link(cat_label, cat_doc)}",
    ]

    if item.get("author"):
        author_cell = (
            md_link(item["author"], item["author_url"])
            if item.get("author_url")
            else md_escape(item["author"])
        )
        lines.append(f"- **{t('Author', '作者')}**: {author_cell}")
    if item.get("source_url"):
        lines.append(f"- **{t('Original source', '原始来源')}**: {md_link(item['source_url'], item['source_url'])}")
    if item.get("source_published_at"):
        lines.append(f"- **{t('Source published', '原帖发布日期')}**: `{item['source_published_at']}`")
    if item.get("r2_object_key"):
        lines.append(f"- **R2 key**: `{item['r2_object_key']}`")
    if item.get("tags"):
        lines.append(f"- **Tags**: {', '.join(f'`{md_escape(tag)}`' for tag in item['tags'])}")
    lines.append(f"- **{t('Collected (UTC)', '收录日期（UTC）')}**: `{item['added_at']}`")

    if item.get("notes"):
        lines += ["", f"> {md_escape(item['notes'])}"]

    lines += [
        "",
        f"---",
        "",
        t(
            f"Browse more prompts in the [Raphael AI Nano Banana 3 gallery]({try_url}). Attribution does not grant a media license; third-party images load via external R2 URLs and are outside this repository's MIT license. Need a correction or removal? [Open a report]({config['repo']['url']}/issues/new?template=report-problem.yml).",
            f"前往 [Raphael AI Nano Banana 3 提示词库]({try_url}) 浏览更多案例并在线生成。标注来源不构成素材授权；第三方图片通过外部 R2 链接加载，不在本仓库 MIT 协议范围内。如需更正署名或下架，请[提交 Issue]({config['repo']['url']}/issues/new?template=report-problem.yml)。",
        ),
        "",
    ]
    return "\n".join(lines)


def validate_cms_store(config: dict, reserved_ids: set[str], errors: list[str]) -> None:
    path = ROOT / CMS_MATERIALS_PATH
    if not path.is_file():
        errors.append(f"Missing required file: {CMS_MATERIALS_PATH}")
        return
    try:
        store = read_cms_store(config)
    except (OSError, ValueError) as exc:
        errors.append(f"{CMS_MATERIALS_PATH}: {exc}")
        return

    categories = {cat["id"] for cat in config["categories"]}
    variants = set((config.get("model") or {}).get("supported_variants") or [])
    seen_ids: set[str] = set()
    seen_cms_ids: set[str] = set()

    collection = store.get("collection")
    if not isinstance(collection, str) or (collection and not re.fullmatch(r"[A-Za-z0-9_]+", collection)):
        errors.append(f"{CMS_MATERIALS_PATH}.collection: expected empty string or alphanumeric/underscore identifier")

    cms_base = store.get("cms_base_url")
    if not isinstance(cms_base, str) or (cms_base and not is_valid_https_url(cms_base)):
        errors.append(f"{CMS_MATERIALS_PATH}.cms_base_url: expected empty string or HTTPS URL")

    total = store.get("total_cms_records")
    if not isinstance(total, int) or isinstance(total, bool) or total < 0:
        errors.append(f"{CMS_MATERIALS_PATH}.total_cms_records: expected non-negative integer")

    synced_at = store.get("synced_at")
    if synced_at is not None:
        try:
            parsed = dt.datetime.fromisoformat(synced_at)
            if parsed.utcoffset() != dt.timedelta(0):
                raise ValueError("UTC offset required")
        except (TypeError, ValueError):
            errors.append(f"{CMS_MATERIALS_PATH}.synced_at: expected ISO 8601 UTC string or null")

    items = store.get("items")
    if not isinstance(items, list):
        errors.append(f"{CMS_MATERIALS_PATH}.items: expected a JSON array")
        return

    for idx, item in enumerate(items):
        label = f"cms-materials[{idx}]"
        if not isinstance(item, dict):
            errors.append(f"{label}: expected an object")
            continue
        item_id = item.get("id", "")
        if not isinstance(item_id, str) or not re.fullmatch(r"cms-[a-z0-9][a-z0-9-]*", item_id):
            errors.append(f"{label}.id: expected slug matching 'cms-*'")
        elif item_id in seen_ids or item_id in reserved_ids:
            errors.append(f"{label}.id: duplicate id {item_id!r}")
        else:
            seen_ids.add(item_id)

        cms_id = item.get("cms_id", "")
        if not isinstance(cms_id, str) or not cms_id.strip():
            errors.append(f"{label}.cms_id: required non-empty string")
        elif cms_id in seen_cms_ids:
            errors.append(f"{label}.cms_id: duplicate cms_id {cms_id!r}")
        else:
            seen_cms_ids.add(cms_id)

        if not isinstance(item.get("title"), str) or not item["title"].strip():
            errors.append(f"{label}.title: required non-empty string")
        if not isinstance(item.get("prompt"), str) or not item["prompt"].strip():
            errors.append(f"{label}.prompt: required non-empty string")
        if item.get("category") not in categories:
            errors.append(f"{label}.category: unknown category {item.get('category')!r}")

        mv = item.get("model_variant")
        if mv is not None and variants and mv not in variants:
            errors.append(f"{label}.model_variant: unsupported variant {mv!r}")

        image_url = item.get("image_url")
        if image_url is not None and not is_approved_cms_media_url(image_url, config):
            errors.append(f"{label}.image_url: must stay under approved R2 prefix {media_base_url(config)}")

        for key in ("source_url", "author_url"):
            val = item.get(key)
            if val is not None and not is_valid_https_url(val):
                errors.append(f"{label}.{key}: expected HTTPS URL or null")

        added_at = item.get("added_at")
        if not isinstance(added_at, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", added_at):
            errors.append(f"{label}.added_at: expected YYYY-MM-DD")
