#!/usr/bin/env python3
"""Validate site config, templates, CMS materials, SSR byte cap, R2 allowlist, and local links."""

from __future__ import annotations

from pathlib import Path
import re
import sys

from cms_materials import validate_cms_store
from common import (
    CONFIG_PATH,
    ROOT,
    SAFE_GITHUB_SSR_CEILING_BYTES,
    TEMPLATES_PATH,
    is_approved_cms_media_url,
    is_valid_https_url,
    max_ssr_bytes,
    read_config,
    read_templates,
    root_readme_name,
)

DISALLOWED_BINARY_EXTS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".bmp",
    ".tiff",
    ".avif",
    ".mp4",
    ".mov",
    ".webm",
    ".avi",
    ".mkv",
    ".mp3",
    ".wav",
}
ALLOWED_BADGE_HOSTS = ("https://img.shields.io/", "https://awesome.re/", "https://github.com/")
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HTML_ATTR_RE = re.compile(r'\b(?:href|src)="([^"]+)"')
FENCED_BLOCK_RE = re.compile(r"```.*?```", re.S)


def validate_config(config: dict, errors: list[str]) -> None:
    repo = config.get("repo") or {}
    if not re.fullmatch(r"[a-z0-9-]+", str(repo.get("name") or "")):
        errors.append(f"{CONFIG_PATH}.repo.name: use lowercase hyphenated slug without dots for clean SEO tokenization")
    if not is_valid_https_url(repo.get("url")):
        errors.append(f"{CONFIG_PATH}.repo.url: expected HTTPS URL")

    cap = max_ssr_bytes(config)
    if cap <= 0 or cap > SAFE_GITHUB_SSR_CEILING_BYTES:
        errors.append(
            f"{CONFIG_PATH}.seo.max_ssr_markdown_bytes: must be between 1 and {SAFE_GITHUB_SSR_CEILING_BYTES} "
            "to keep GitHub inline SSR enabled"
        )

    cats = config.get("categories")
    if not isinstance(cats, list) or not cats:
        errors.append(f"{CONFIG_PATH}.categories: expected non-empty array")
        return
    seen: set[str] = set()
    for idx, cat in enumerate(cats):
        cid = cat.get("id") if isinstance(cat, dict) else None
        if not isinstance(cid, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", cid):
            errors.append(f"{CONFIG_PATH}.categories[{idx}].id: invalid slug")
        elif cid in seen:
            errors.append(f"{CONFIG_PATH}.categories[{idx}].id: duplicate category {cid!r}")
        else:
            seen.add(cid)


def validate_templates(config: dict, templates: list[dict], errors: list[str]) -> set[str]:
    categories = {cat["id"] for cat in config["categories"]}
    variants = set((config.get("model") or {}).get("supported_variants") or [])
    seen_ids: set[str] = set()
    for idx, tpl in enumerate(templates):
        label = f"{TEMPLATES_PATH}[{idx}]"
        tid = tpl.get("id", "")
        if not isinstance(tid, str) or not re.fullmatch(r"tpl-[a-z0-9][a-z0-9-]*", tid):
            errors.append(f"{label}.id: expected slug matching 'tpl-*'")
        elif tid in seen_ids:
            errors.append(f"{label}.id: duplicate id {tid!r}")
        else:
            seen_ids.add(tid)
        if tpl.get("category") not in categories:
            errors.append(f"{label}.category: unknown category {tpl.get('category')!r}")
        if variants and tpl.get("model_variant") not in variants:
            errors.append(f"{label}.model_variant: unsupported variant {tpl.get('model_variant')!r}")
        if tpl.get("status") not in ("draft", "published"):
            errors.append(f"{label}.status: expected 'draft' or 'published'")
        title = tpl.get("title")
        if not isinstance(title, dict) or not str(title.get("en") or "").strip():
            errors.append(f"{label}.title.en: required non-empty string")
        if not isinstance(tpl.get("prompt"), str) or not tpl["prompt"].strip():
            errors.append(f"{label}.prompt: required non-empty string")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(tpl.get("added_at") or "")):
            errors.append(f"{label}.added_at: expected YYYY-MM-DD")
    return seen_ids


def validate_ssr_sizes(config: dict, errors: list[str]) -> None:
    cap = max_ssr_bytes(config)
    targets: list[Path] = []
    for lang in (config.get("seo") or {}).get("root_languages") or ["en", "zh-CN", "ja-JP"]:
        p = ROOT / root_readme_name(lang)
        if not p.is_file():
            errors.append(f"Missing generated root README: {p.name}")
        else:
            targets.append(p)
    llms = ROOT / "llms.txt"
    if not llms.is_file():
        errors.append("Missing generated llms.txt")
    else:
        targets.append(llms)
    for folder, pattern in (("categories", "*.md"), ("docs", "ALL_CASES*.md")):
        d = ROOT / folder
        if d.is_dir():
            targets.extend(sorted(d.glob(pattern)))
    for path in targets:
        size = path.stat().st_size
        if size > cap:
            rel = path.relative_to(ROOT).as_posix()
            errors.append(f"{rel}: {size:,} bytes exceeds SSR cap of {cap:,} bytes")


def validate_no_binary_bloat(errors: list[str]) -> None:
    for folder in ("cases", "content", "categories"):
        d = ROOT / folder
        if not d.is_dir():
            continue
        for p in d.rglob("*"):
            if p.is_file() and p.suffix.lower() in DISALLOWED_BINARY_EXTS:
                errors.append(f"{p.relative_to(ROOT).as_posix()}: binary media must live on R2, not in Git")
    assets = ROOT / "assets"
    if assets.is_dir():
        for p in assets.rglob("*"):
            if p.is_file() and p.stat().st_size > 500 * 1024:
                errors.append(f"{p.relative_to(ROOT).as_posix()}: local asset exceeds 500 KB")


def validate_markdown_links(config: dict, errors: list[str]) -> None:
    md_files = [
        p
        for p in ROOT.rglob("*.md")
        if ".git" not in p.parts and p.name != "PULL_REQUEST_TEMPLATE.md"
    ]
    for path in md_files:
        raw = path.read_text(encoding="utf-8")
        cleaned = FENCED_BLOCK_RE.sub("", raw)
        rel_doc = path.relative_to(ROOT).as_posix()

        for match in MD_LINK_RE.finditer(cleaned):
            target = match.group(1).strip()
            if target.startswith(("http://", "https://", "mailto:", "#")):
                if match.group(0).startswith("![") and not target.startswith(ALLOWED_BADGE_HOSTS):
                    if not is_approved_cms_media_url(target, config):
                        errors.append(f"{rel_doc}: unapproved external image URL {target}")
                continue
            local_part = target.split("#", 1)[0].split("?", 1)[0]
            if local_part and not (path.parent / local_part).resolve().exists():
                errors.append(f"{rel_doc}: broken relative link {target!r}")

        for match in HTML_ATTR_RE.finditer(cleaned):
            full = match.group(0)
            target = match.group(1).strip()
            if target.startswith(("http://", "https://", "mailto:", "#")):
                if full.startswith('src="') and not target.startswith(ALLOWED_BADGE_HOSTS):
                    if not is_approved_cms_media_url(target, config):
                        errors.append(f"{rel_doc}: unapproved external <img src> {target}")
                continue
            local_part = target.split("#", 1)[0].split("?", 1)[0]
            if local_part and not (path.parent / local_part).resolve().exists():
                errors.append(f"{rel_doc}: broken relative HTML link {target!r}")


def main() -> int:
    errors: list[str] = []
    config = read_config()
    templates = read_templates(published_only=False)
    validate_config(config, errors)
    reserved_ids = validate_templates(config, templates, errors)
    validate_cms_store(config, reserved_ids, errors)
    validate_ssr_sizes(config, errors)
    validate_no_binary_bloat(errors)
    validate_markdown_links(config, errors)

    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    print("Validation passed with 0 errors.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
