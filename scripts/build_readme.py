#!/usr/bin/env python3
"""Build SSR-safe READMEs (EN/ZH-CN/JA-JP), paginated category indexes, CMS detail pages, and llms.txt."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from cms_materials import (
    category_doc_name,
    cms_case_path,
    gallery_doc_name,
    read_cms_store,
    render_cms_detail,
)
from common import (
    GENERATED_MARKER,
    ROOT,
    code_block,
    detail_language,
    html_attr,
    localized,
    max_ssr_bytes,
    md_escape,
    md_link,
    read_config,
    read_templates,
    root_readme_name,
    truncate_text,
    utf8_size,
)

BUDGET_PROFILES = (
    (None, None, True),
    (6, 12, True),
    (6, 6, True),
    (4, 6, True),
    (2, 6, True),
    (2, 0, True),
    (0, 0, True),
    (0, 0, False),
)


def language_bar(language: str) -> str:
    labels = (("en", "English"), ("zh-CN", "简体中文"), ("ja-JP", "日本語"))
    parts = []
    for code, label in labels:
        parts.append(f"**{label}**" if code == language else f"[{label}]({root_readme_name(code)})")
    return " · ".join(parts)


def try_url_for(config: dict, language: str) -> str:
    site = config.get("site") or {}
    urls = site.get("try_urls") or {}
    return str(urls.get(language) or site.get("homepage_url") or "https://raphael.app")


def select_featured_items(items: list[dict], limit: int) -> list[dict]:
    """Prefer one recent image per distinct source post before backfilling remaining slots."""
    if limit <= 0 or not items:
        return []
    pool = [item for item in items if item.get("image_url")] or items
    picked: list[dict] = []
    picked_ids: set[str] = set()
    seen_sources: set[str] = set()
    for item in pool:
        key = item.get("source_url") or item.get("author") or item["id"]
        if key not in seen_sources:
            seen_sources.add(key)
            picked.append(item)
            picked_ids.add(item["id"])
            if len(picked) >= limit:
                return picked
    for item in pool:
        if item["id"] not in picked_ids:
            picked.append(item)
            if len(picked) >= limit:
                break
    return picked


def render_featured_grid(items: list[dict], config: dict, language: str, snippet_chars: int) -> list[str]:
    cat_map = {cat["id"]: localized(cat["label"], language) for cat in config["categories"]}
    lines = ["<table>"]
    for start in range(0, len(items), 2):
        lines.append("<tr>")
        pair = items[start : start + 2]
        for item in pair:
            route = cms_case_path(item, language)
            title_esc = html_attr(item["title"])
            snippet = html_attr(truncate_text(item["prompt"], snippet_chars))
            img_html = ""
            if item.get("image_url"):
                img_html = (
                    f'<a href="{html_attr(route)}">'
                    f'<img src="{html_attr(item["image_url"])}" alt="{title_esc}" width="360" />'
                    f"</a><br />"
                )
            meta = [html_attr(cat_map.get(item["category"], item["category"])), html_attr(item["added_at"])]
            if item.get("author"):
                meta.append(html_attr(item["author"]))
            lines.append(
                f'<td width="50%" valign="top">{img_html}'
                f'<strong><a href="{html_attr(route)}">{title_esc}</a></strong><br />'
                f'<sub>{" · ".join(meta)}</sub><br />'
                f"<sub>{snippet}</sub></td>"
            )
        if len(pair) == 1:
            lines.append('<td width="50%"></td>')
        lines.append("</tr>")
    lines += ["</table>", ""]
    return lines


def render_compact_table(
    items: list[dict],
    config: dict,
    language: str,
    *,
    prefix: str = "",
    start_index: int = 1,
    include_category: bool = True,
) -> list[str]:
    cat_map = {cat["id"]: localized(cat["label"], language) for cat in config["categories"]}
    headers = {
        "en": ("#", "Date", "Example", "Category", "Variant", "Author", "Source"),
        "zh-CN": ("#", "日期", "案例", "分类", "版本", "作者", "来源"),
        "ja-JP": ("#", "日付", "事例", "カテゴリ", "モデル", "作成者", "出典"),
    }[language]
    post_label = {"en": "Post", "zh-CN": "原帖", "ja-JP": "投稿"}[language]

    if include_category:
        lines = [
            f"| {headers[0]} | {headers[1]} | {headers[2]} | {headers[3]} | {headers[4]} | {headers[5]} | {headers[6]} |",
            "| ---: | --- | --- | --- | --- | --- | --- |",
        ]
    else:
        lines = [
            f"| {headers[0]} | {headers[1]} | {headers[2]} | {headers[4]} | {headers[5]} | {headers[6]} |",
            "| ---: | --- | --- | --- | --- | --- |",
        ]

    for idx, item in enumerate(items, start_index):
        route = cms_case_path(item, language, prefix=prefix)
        title_cell = md_link(truncate_text(item["title"], 72), route)
        cat_cell = md_escape(cat_map.get(item["category"], item["category"]))
        variant_cell = f"`{md_escape(item.get('model_variant') or 'nano-banana-3')}`"
        author_cell = (
            md_link(item["author"], item["author_url"])
            if item.get("author") and item.get("author_url")
            else md_escape(item.get("author") or "—")
        )
        src_bits = []
        if item.get("source_url"):
            src_bits.append(md_link(post_label, item["source_url"]))
        if item.get("image_url"):
            src_bits.append(md_link("R2", item["image_url"]))
        src_cell = " · ".join(src_bits) if src_bits else "—"
        if include_category:
            lines.append(
                f"| {idx} | {item['added_at']} | {title_cell} | {cat_cell} | {variant_cell} | {author_cell} | {src_cell} |"
            )
        else:
            lines.append(
                f"| {idx} | {item['added_at']} | {title_cell} | {variant_cell} | {author_cell} | {src_cell} |"
            )
    lines.append("")
    return lines


def render_guide_copy(language: str, config: dict) -> list[str]:
    repo_url = config["repo"]["url"]
    if language == "zh-CN":
        return [
            "## Nano Banana 3 提示词编写指南（Prompting Guide）",
            "",
            "Nano Banana 3（`gemini-nano-banana-3`，2026-12-08 发布，基于 Gemini 3 系列的 Gemini 3.6 Flash 架构）更擅长理解完整自然语言，而非堆砌零散标签。",
            "",
            "### 通用公式",
            "",
            code_block(
                "[主体与关键细节] + [场景与环境] + [光线、镜头与媒介风格] + [引号精确文案 / HEX 色号 / 字体要求] + [输出形态或 Keep Clause]",
                "text",
            ),
            "",
            "### 5 条核心写法",
            "",
            "1. **用完整描述句替代关键词堆砌**：写清主体动作、材质、景别与用途，少用 `4k, bokeh, masterpiece` 这类逗号清单。",
            "2. **多轮编辑必加 Keep Clause（非改动声明）**：在指令末尾明确锁定不动区域，例如 `Keep the lighting, framing, walls, and background identical. Change nothing else.`",
            "3. **每轮只改一个要素**：先换物体或服装，下一轮再改背景文案或色调，可显著降低构图漂移。",
            "4. **文案加双引号，品牌色写 HEX**：把需要渲染的标题/标签放进双引号 `\"...\"`，同时给出 `#RRGGBB` 色号与字体风格（如粗体无衬线）。",
            "5. **多图参考显式编号角色**：输入多张参考图时，开头先声明 `[Reference Image 1: 人物面部]`、`[Reference Image 2: 产品瓶身]`、`[Reference Image 3: 场景光线]` 再描述互动。",
            "",
            "### 能力速查与场景选型（Nano Banana 3 vs GPT Image 2.6）",
            "",
            "| 维度 / 场景 | Nano Banana 3（`gemini-nano-banana-3`） | 同系列历史版本（2.1 / Pro） | GPT Image 2.6（Flare / Sunburst） |",
            "| --- | --- | --- | --- |",
            "| 核心定位 | 多轮精准局部编辑、原生图层拆解、分层可编辑 SVG（API）、透明 PNG、视觉感知贴图 | 同一产品线前代；本仓预留 `model_variant` 字段跨版本复用 | OpenAI 图像/编辑双档模型（Flare 提速、Sunburst 重细节），主打原生动图 GIF 与 SVG |",
            "| 原生透明背景与分层 | 支持透明抠图与背景/图形/文字分层输出 | 以单层栅格图为主 | 侧重整图生成、GIF 循环动图与矢量 SVG |",
            "| 品牌与文字控制 | 引号精确文案、HEX 色号锁定与字体风格指定 | 支持文字渲染，3 代强化布局稳定与多轮保持 | 支持标注引导局部编辑（Markup-guided edits） |",
            "| 空间视觉感知 | 支持提示词驱动 2D 分割、深度图与 3D 法线贴图 | — | — |",
            f"| 配套提示词仓 | 本仓库（[提交案例]({repo_url}/issues/new?template=submit-prompt.yml)） | 本仓兼容迭代 | [awesome-gpt-image-2.6-prompts](https://github.com/RaphaelAI-OpenLab/awesome-gpt-image-2.6-prompts) |",
            "",
            "> 说明：具体分辨率上限（原生 1K/2K，部分入口/API 支持升采样至 4K/8K）、参考图上限（最高 14 张，依平台参数而定）与 Layered SVG 能力请以 Google Gemini / Vertex AI / AI Studio 当期官方文档为准。",
            "",
        ]
    if language == "ja-JP":
        return [
            "## Nano Banana 3 プロンプト作成ガイド（Prompting Guide）",
            "",
            "Nano Banana 3（`gemini-nano-banana-3`、2026-12-08 公開、Gemini 3 ファミリー／Gemini 3.6 Flash ベース）は、単語の羅列よりも具体的で構造化された自然文プロンプトに最も精度高く応答します。",
            "",
            "### 基本テンプレート式",
            "",
            code_block(
                "[被写体と細部] + [環境・背景] + [ライティング・カメラ/画風] + [引用符付きテキスト / HEXカラー / フォント指定] + [出力形式 / Keep Clause]",
                "text",
            ),
            "",
            "### 押さえるべき 5 つのポイント",
            "",
            "1. **キーワードの羅列を避け文章で書く**：構図・質感・用途まで文脈で指定します。",
            "2. **編集時は Keep Clause（変更禁止句）を末尾に入れる**：例 `Keep the lighting, flooring, and framing identical. Change nothing else.`",
            "3. **1 ターン 1 変更を守る**：被写体置換とテキスト変更を分けるとレイアウト崩れを防げます。",
            "4. **描画文字は引用符 `\"...\"`、ブランド色は `#HEX` で明示**：ロゴやポスター見出しの誤字・色ズレを抑えます。",
            "5. **複数参照画像は役割をラベル付けする**：`[Reference Image 1: 人物]`、`[Reference Image 2: 商品]` のように先に定義します。",
            "",
            "### 特徴クイック比較（Nano Banana 3 vs GPT Image 2.6）",
            "",
            "| 観点 | Nano Banana 3（`gemini-nano-banana-3`） | GPT Image 2.6（Flare / Sunburst） |",
            "| --- | --- | --- |",
            "| 主な強み | 高精度な部分・マルチターン編集、レイヤー分離、透過 PNG、API でのテキスト編集可能 SVG | Flare（高速）/ Sunburst（高品質）の 2 系統、ネイティブ GIF・SVG 出力、注釈編集 |",
            "| ブランド・文字制御 | 正確な文字描画、HEX カラー指定、フォント指定 | 高精細なレイアウト・マルチターン編集 |",
            "| 視覚認識マップ | 2D セグメンテーション、深度マップ、3D 法線マップ（ゼロショット） | — |",
            "| 関連リポジトリ | 本リポジトリ（3 系／Pro／2.1 継続対応設計） | [awesome-gpt-image-2.6-prompts](https://github.com/RaphaelAI-OpenLab/awesome-gpt-image-2.6-prompts) |",
            "",
            "> 注：解像度オプション（ネイティブ 1K/2K、環境・API により最大 4K/8K 出力）や参照画像上限（最大 14 枚、提供面依存）は Google 公式ドキュメントの最新仕様をご確認ください。",
            "",
        ]
    return [
        "## Nano Banana 3 Prompting Guide",
        "",
        "Nano Banana 3 (`gemini-nano-banana-3`, released December 8, 2026 inside Google's Gemini 3 family, adapted from Gemini 3.6 Flash) responds best to clear, descriptive sentences rather than comma-separated keyword lists.",
        "",
        "### Prompt Formula",
        "",
        code_block(
            "[Subject & Details] + [Environment & Setting] + [Lighting, Lens & Medium] + [Quoted Text / HEX Colors / Font Cues] + [Output Mode or Keep Clause]",
            "text",
        ),
        "",
        "### 5 Core Rules",
        "",
        "1. **Write complete sentences, not keyword soup**: Describe subject, intent, material, lighting direction, and camera framing naturally.",
        "2. **End edits with a Keep Clause**: Anchor untouched elements explicitly (e.g., `Keep the lighting, flooring, framing, and surrounding objects identical. Change nothing else.`).",
        "3. **One change per turn**: Split object swaps, wardrobe edits, and text changes across separate turns to prevent layout drift.",
        "4. **Quote exact text and lock brand colors with HEX**: Put headline or packaging copy in `\"double quotes\"` and specify `#RRGGBB` tokens plus font direction.",
        "5. **Label every reference image up front**: Identify `[Reference Image 1: face]`, `[Reference Image 2: product]`, and `[Reference Image 3: scene]` before describing the action.",
        "",
        "### Quick Comparison: Nano Banana 3 vs Prior Versions & GPT Image 2.6",
        "",
        "| Capability | Nano Banana 3 (`gemini-nano-banana-3`) | Earlier Nano Banana (2.1 / Pro) | GPT Image 2.6 (Flare / Sunburst) |",
        "| --- | --- | --- | --- |",
        "| Signature strengths | Multi-turn object edits, native layer splitting, transparent RGBA cutouts, API layered SVG with live text | Earlier releases in the same family; tracked here via `model_variant` for continuity | OpenAI speed/quality pair (Flare & Sunburst), native animated GIFs, SVG & markup-guided edits |",
        "| Brand & typography control | Quoted text accuracy, HEX color locking, font styling, web/world knowledge grounding | Strong text rendering; v3 improves multi-turn layout lock | High-detail multi-turn editing and layout control |",
        "| Visual perception maps | Promptable 2D segmentation masks, depth estimation, and 3D surface normals | — | — |",
        f"| Prompt repository | This repo ([submit a case]({repo_url}/issues/new?template=submit-prompt.yml)) | Evergreen-compatible here | [awesome-gpt-image-2.6-prompts](https://github.com/RaphaelAI-OpenLab/awesome-gpt-image-2.6-prompts) |",
        "",
        "> Exact resolution tiers (1K/2K native, upscaling/output options up to 4K/8K), reference image limits (up to 14 depending on surface), and layered SVG availability vary by Gemini app, Google Flow, Vertex AI, and Gemini API releases. Check Google's current documentation for billing and endpoint parameters. Supported aspect ratios include `match_input_image`, `1:1`, `2:3`, `3:2`, `3:4`, `4:3`, `4:5`, `5:4`, `9:16`, `16:9`, and `21:9`.",
        "",
    ]


def render_faq(language: str) -> list[str]:
    if language == "zh-CN":
        return [
            "## 常见问题（FAQ）",
            "",
            "- **Nano Banana 3 什么时候发布？模型 ID 是什么？** 2026 年 12 月 8 日发布，模型标识为 `gemini-nano-banana-3`，属于 Google Gemini 3 系列（基于 Gemini 3.6 Flash 架构）。",
            "- **这个仓库支持后续 Nano Banana 3 Pro / 3.1 或 2.1 提示词吗？** 支持。数据模型内建 `model_variant` 字段，后续小版本将在本仓持续累加，避免分散 Star 与外链。",
            "- **为什么首页不把几百条案例全部展开？** 实测 GitHub 超过约 115–163 KB 后会关闭首页 Markdown 的服务端 HTML 直出（SSR），导致搜索引擎和首屏加载拿不到完整正文。本仓由构建与校验脚本将所有根 README 和分册硬限在 **96,000 字节（~93.8 KiB）** 以内，全量素材自动分页沉淀到 `categories/`、`docs/` 与 `cases/`。",
            "- **图片文件为什么不在 Git 仓库里？** CMS 同步的实测图片统一走第一方 Cloudflare R2 外链（`https://awesome.raphael.app/materials/`），仓库保持极轻、0 二进制膨胀。",
            "",
        ]
    if language == "ja-JP":
        return [
            "## よくある質問（FAQ）",
            "",
            "- **Nano Banana 3 の公開日とモデル ID は？** 2026 年 12 月 8 日公開、モデル ID は `gemini-nano-banana-3` です（Gemini 3 ファミリー／Gemini 3.6 Flash ベース）。",
            "- **Nano Banana Pro / 2.1 や将来の 3.1 でも使えますか？** はい。各レコードに `model_variant` フィールドを備え、同シリーズを 1 リポジトリで継続管理する設計です。",
            "- **なぜトップ README に全件を載せないのですか？** GitHub では大きな Markdown ファイルがサーバーサイド HTML レンダリング（SSR）されず遅延読み込みになります。本リポジトリでは自動ビルド時に全ルート README とカテゴリ一覧を **96,000 バイト以下** に厳格制御し、全件は `categories/`・`docs/`・`cases/` に分割保存します。",
            "",
        ]
    return [
        "## FAQ",
        "",
        "- **When was Nano Banana 3 released and what is the model ID?** Announced December 8, 2026 as `gemini-nano-banana-3` within Google's Gemini 3 family (adapted from Gemini 3.6 Flash).",
        "- **Does this repo work across Nano Banana 3, Nano Banana Pro, 2.1, and future 3.x updates?** Yes. Both starter templates and CMS entries include a `model_variant` field so future 3.x updates stay in one evergreen repository instead of splitting bookmarks and links.",
        "- **Why are only featured highlights shown on the root README?** Large GitHub READMEs switch from inline server-side HTML (SSR) to lazy client loading once they cross roughly 115–163 KB, leaving crawlers with an empty initial body. Our build script and CI enforce a hard **96,000-byte (~93.8 KiB)** cap on every root README and paginated index, routing full archives to `categories/`, `docs/`, and `cases/`.",
        "- **Where are synced preview images hosted?** Synced visual examples load strictly from first-party Cloudflare R2 HTTPS URLs (`https://awesome.raphael.app/materials/`) with zero binary image bloat committed to Git.",
        "",
    ]


def render_root_readme(
    config: dict,
    templates: list[dict],
    cms_store: dict,
    language: str,
    *,
    card_limit: int,
    table_limit: int,
    include_templates_full: bool,
) -> str:
    cms_items: list[dict] = cms_store.get("items") or []
    repo_url = config["repo"]["url"]
    repo_slug = f"{config['repo']['owner']}/{config['repo']['name']}"
    try_url = try_url_for(config, language)
    dlang = detail_language(language)
    snippet_chars = int((config.get("seo") or {}).get("home_prompt_snippet_chars", 115))
    synced_at = cms_store.get("synced_at") or {
        "en": "Pending CMS hookup",
        "zh-CN": "待接入 CMS",
        "ja-JP": "CMS 接続待ち",
    }[language]
    family_md = " · ".join(md_link(x["label"], x["url"]) for x in (config.get("site") or {}).get("family_links") or [])

    h1 = {
        "en": "# Awesome Nano Banana 3 Prompts & Prompting Guide",
        "zh-CN": "# Awesome Nano Banana 3 提示词大全与编写指南",
        "ja-JP": "# Awesome Nano Banana 3 プロンプト集＆作成ガイド",
    }[language]
    lead = {
        "en": (
            "> Curated **Nano Banana 3** (`gemini-nano-banana-3`) prompts, copy-paste templates, and prompting guide — "
            "covering native layer splitting, transparent RGBA PNG cutouts, API editable layered SVG, precision multi-turn editing, "
            "HEX/font brand locking, multi-reference consistency, infographics, and depth/normal perception maps. "
            "Built as an evergreen hub for the Nano Banana 3 / Pro / 2.1 family."
        ),
        "zh-CN": (
            "> 精选 **Nano Banana 3**（`gemini-nano-banana-3`）提示词库、可复制起步模板与 Prompting Guide —— "
            "覆盖原生图层拆解、RGBA 真透明 PNG 抠图、API 可编辑分层 SVG、精准多轮局部编辑、HEX 色号/字体品牌锁定、多图参考一致性、信息图排版与深度/法线视觉感知贴图。"
            "支持跨 Nano Banana 3 / Pro / 2.1 系列持续迭代。"
        ),
        "ja-JP": (
            "> Google **Nano Banana 3**（`gemini-nano-banana-3`）向けのプロンプト集・スターターテンプレート・作成ガイド。"
            "レイヤー分離、透過 PNG 切り抜き、API 編集可能 SVG、高精度マルチターン編集、HEX/フォント指定、複数参照一貫性、図解、深度・法線マップを体系化。"
        ),
    }[language]

    cta_line = {
        "en": f"**Web gallery:** [Nano Banana 3 Prompts on Raphael AI]({try_url}) ({family_md}) · **Submit:** [Share a prompt]({repo_url}/issues/new?template=submit-prompt.yml) · **Machine index:** [`llms.txt`](llms.txt)",
        "zh-CN": f"**网页提示词库：** [Raphael AI Nano Banana 3 提示词库]({try_url})（{family_md}）· **投稿：** [提交提示词]({repo_url}/issues/new?template=submit-prompt.yml) · **AI 索引：** [`llms.txt`](llms.txt)",
        "ja-JP": f"**Web ギャラリー：** [Raphael AI Nano Banana 3 プロンプト]({try_url})（{family_md}）· **投稿：** [プロンプトを提案]({repo_url}/issues/new?template=submit-prompt.yml) · **AI 向け索引：** [`llms.txt`](llms.txt)",
    }[language]

    lines = [
        GENERATED_MARKER,
        "",
        h1,
        "",
        f"[![Awesome](https://awesome.re/badge.svg)](https://github.com/sindresorhus/awesome) "
        f"[![GitHub stars](https://img.shields.io/github/stars/{repo_slug}?style=social)]({repo_url}) "
        f"[![Validate](https://github.com/{repo_slug}/actions/workflows/validate.yml/badge.svg?branch=main)]({repo_url}/actions/workflows/validate.yml) "
        f"[![License: MIT](https://img.shields.io/badge/License-MIT-lightgrey.svg)](LICENSE)",
        "",
        language_bar(language),
        "",
        lead,
        "",
        cta_line,
        "",
        "---",
        "",
    ]

    # Honest live status strip
    if language == "zh-CN":
        lines += [
            f"| 起步文本模板 | CMS 实测视觉案例 | 最近 CMS 同步 (UTC) | 首页 SSR 体积上限 | 完整索引 |",
            f"| ---: | ---: | --- | ---: | --- |",
            f"| {len(templates)} | {len(cms_items)} | `{synced_at}` | `96 KB` | [全部案例索引](docs/{gallery_doc_name(dlang, 1)}) |",
            "",
        ]
    elif language == "ja-JP":
        lines += [
            f"| テキストテンプレート | CMS 同期事例 | 最終同期 (UTC) | README 上限 (SSR) | 全件一覧 |",
            f"| ---: | ---: | --- | ---: | --- |",
            f"| {len(templates)} | {len(cms_items)} | `{synced_at}` | `96 KB` | [全件インデックス](docs/{gallery_doc_name(dlang, 1)}) |",
            "",
        ]
    else:
        lines += [
            f"| Starter templates | Synced visual cases | Last CMS sync (UTC) | Root SSR byte cap | Full archive |",
            f"| ---: | ---: | --- | ---: | --- |",
            f"| {len(templates)} | {len(cms_items)} | `{synced_at}` | `96 KB` | [Browse all cases](docs/{gallery_doc_name(dlang, 1)}) |",
            "",
        ]

    # Category directory pointing to paginated split Markdown files
    cat_heading = {
        "en": "## Browse by Category",
        "zh-CN": "## 按能力分类浏览",
        "ja-JP": "## カテゴリ別に探す",
    }[language]
    cat_headers = {
        "en": ("Category", "Templates", "Visual cases", "What's inside"),
        "zh-CN": ("分类", "文本模板", "实测案例", "覆盖方向"),
        "ja-JP": ("カテゴリ", "テンプレート", "同期事例", "主な内容"),
    }[language]
    lines += [
        cat_heading,
        "",
        f"| {cat_headers[0]} | {cat_headers[1]} | {cat_headers[2]} | {cat_headers[3]} |",
        "| --- | ---: | ---: | --- |",
    ]
    tpl_counts: dict[str, int] = {}
    for tpl in templates:
        tpl_counts[tpl["category"]] = tpl_counts.get(tpl["category"], 0) + 1
    cms_counts: dict[str, int] = {}
    for item in cms_items:
        cms_counts[item["category"]] = cms_counts.get(item["category"], 0) + 1

    for cat in config["categories"]:
        cid = cat["id"]
        route = f"categories/{category_doc_name(cid, dlang, 1)}"
        label = localized(cat["label"], language)
        summary = localized(cat["summary"], language)
        lines.append(f"| {md_link(label, route)} | {tpl_counts.get(cid, 0)} | {cms_counts.get(cid, 0)} | {md_escape(summary)} |")
    lines.append("")

    # Featured & latest synced CMS visual examples
    latest_heading = {
        "en": f"## Latest Visual Examples ({len(cms_items)})",
        "zh-CN": f"## 最新实测视觉案例（{len(cms_items)}）",
        "ja-JP": f"## 最新の同期ビジュアル事例（{len(cms_items)}）",
    }[language]
    lines += ['<a id="cms-latest"></a>', "", latest_heading, ""]
    if not cms_items:
        lines += [
            {
                "en": (
                    "> **Awaiting first CMS sync (`0` visual examples imported yet).** "
                    "We do not publish fabricated sample counts or unverified preview images. "
                    "Once Directus CMS is connected (`site.config.json -> cms.collection` plus `CMS_BASE_URL` / `CMS_READ_TOKEN`), "
                    "`sync-cms-stats.yml` automatically populates featured R2 visual cards here and writes full detail pages to `cases/cms-*/`."
                ),
                "zh-CN": (
                    "> **等待首次 CMS 同步（当前已导入 `0` 条实测视觉案例）。** "
                    "本仓不虚标数量、不伪造效果图。待填入 Directus 集合名（`site.config.json -> cms.collection`）并配置 `CMS_BASE_URL` / `CMS_READ_TOKEN` 后，"
                    "`sync-cms-stats.yml` 会自动在此展示精选 R2 缩略图卡，并在 `cases/cms-*/` 生成双语独立详情页。"
                ),
                "ja-JP": (
                    "> **初回 CMS 同期待ち（現在 `0` 件）。** "
                    "未検証のプレビュー画像や水増し件数は掲載しません。CMS 連携完了後、`sync-cms-stats.yml` が R2 外部リンク付き事例カードを自動更新します。"
                ),
            }[language],
            "",
        ]
    else:
        featured = select_featured_items(cms_items, card_limit)
        if featured:
            lines += render_featured_grid(featured, config, language, snippet_chars)
        shown_table = cms_items[:table_limit]
        if shown_table:
            lines += render_compact_table(shown_table, config, language)
        if len(cms_items) > len(shown_table):
            all_route = f"docs/{gallery_doc_name(dlang, 1)}"
            lines += [
                {
                    "en": f"Showing {len(shown_table)} of {len(cms_items)} synced cases on the home page to keep GitHub SSR fast. Browse the [complete paginated index]({all_route}) or raw [`content/cms-materials.json`](content/cms-materials.json).",
                    "zh-CN": f"为确保 GitHub 首页服务端直出（SSR），此处仅展示最新 {len(shown_table)} / {len(cms_items)} 条案例；请查看[完整分页索引]({all_route})或原始 [`content/cms-materials.json`](content/cms-materials.json)。",
                    "ja-JP": f"GitHub SSR 維持のため最新 {len(shown_table)} / {len(cms_items)} 件を表示しています。[全件インデックス]({all_route})または [`content/cms-materials.json`](content/cms-materials.json) をご覧ください。",
                }[language],
                "",
            ]

    # Prompting guide
    lines += render_guide_copy(language, config)

    # Starter templates (clearly marked text-only)
    tpl_heading = {
        "en": f"## Starter Copy-Paste Prompt Templates ({len(templates)}, text-only)",
        "zh-CN": f"## 起步可复制提示词模板（{len(templates)} 条 · 纯文本）",
        "ja-JP": f"## コピペ用スターターテンプレート（{len(templates)} 件・テキスト）",
    }[language]
    lines += [tpl_heading, ""]
    cat_map = {cat["id"]: localized(cat["label"], language) for cat in config["categories"]}
    if include_templates_full:
        for idx, tpl in enumerate(templates, 1):
            cat_route = f"categories/{category_doc_name(tpl['category'], dlang, 1)}"
            title = localized(tpl["title"], language)
            lines += [
                f"### {idx}. {md_escape(title)}",
                "",
                f"- {md_link(cat_map.get(tpl['category'], tpl['category']), cat_route)} · `{tpl['model_variant']}` · `text-template`",
                "",
                code_block(tpl["prompt"], "text"),
                "",
            ]
    else:
        for idx, tpl in enumerate(templates, 1):
            cat_route = f"categories/{category_doc_name(tpl['category'], dlang, 1)}"
            lines.append(f"{idx}. **{md_escape(localized(tpl['title'], language))}** — {md_link(cat_map.get(tpl['category'], tpl['category']), cat_route)}")
        lines.append("")

    # FAQ
    lines += render_faq(language)

    # Related org repos matrix (internal link graph)
    rel_heading = {
        "en": "## More RaphaelAI-OpenLab Prompt Repositories",
        "zh-CN": "## 更多 RaphaelAI-OpenLab 提示词仓库",
        "ja-JP": "## 関連リポジトリ（RaphaelAI-OpenLab）",
    }[language]
    lines += [rel_heading, ""]
    for repo in config.get("related_repos") or []:
        lines.append(f"- {md_link(repo['label'], repo['url'])} — {md_escape(repo['note'])}")
    lines += [
        "",
        "## License & Attribution",
        "",
        {
            "en": "Original documentation, templates, and build scripts are MIT-licensed ([`LICENSE`](LICENSE)). Third-party community prompts and external R2 visual examples belong to their respective creators — see [`docs/ATTRIBUTION.md`](docs/ATTRIBUTION.md) and [`CONTRIBUTING.md`](CONTRIBUTING.md).",
            "zh-CN": "原创文档、起步模板与构建脚本采用 MIT 协议（[`LICENSE`](LICENSE)）。第三方社区提示词与外部 R2 实测图版权归原作者所有，详见 [`docs/ATTRIBUTION.md`](docs/ATTRIBUTION.md) 与 [`CONTRIBUTING.md`](CONTRIBUTING.md)。",
            "ja-JP": "独自のガイド・テンプレート・スクリプトは MIT ライセンス（[`LICENSE`](LICENSE)）です。外部事例・画像の権利は各作成者に帰属します（[`docs/ATTRIBUTION.md`](docs/ATTRIBUTION.md)）。",
        }[language],
        "",
    ]
    return "\n".join(lines)


def build_ssr_safe_root(config: dict, templates: list[dict], cms_store: dict, language: str) -> str:
    limit_bytes = max_ssr_bytes(config)
    seo = config.get("seo") or {}
    default_cards = int(seo.get("home_card_limit", 6))
    default_rows = int(seo.get("home_table_limit", 20))
    for cards_opt, rows_opt, full_tpl in BUDGET_PROFILES:
        cards = default_cards if cards_opt is None else min(default_cards, cards_opt)
        rows = default_rows if rows_opt is None else min(default_rows, rows_opt)
        rendered = render_root_readme(
            config,
            templates,
            cms_store,
            language,
            card_limit=cards,
            table_limit=rows,
            include_templates_full=full_tpl,
        )
        if utf8_size(rendered) <= limit_bytes:
            return rendered
    raise RuntimeError(f"Unable to fit {root_readme_name(language)} under {limit_bytes} UTF-8 bytes.")


def paginate_items_by_bytes(items: list[dict], max_per_page: int, render_fn, limit_bytes: int) -> list[str]:
    if not items:
        return [render_fn([], 1, 1, 1)]
    # First chunk by max_per_page, then shrink dynamically if any rendered chunk exceeds limit_bytes.
    chunks: list[list[dict]] = []
    idx = 0
    total = len(items)
    while idx < total:
        size = min(max_per_page, total - idx)
        while size > 1:
            candidate = render_fn(items[idx : idx + size], len(chunks) + 1, max(len(chunks) + 2, 10), idx + 1)
            if utf8_size(candidate) <= limit_bytes:
                break
            size = max(1, size // 2)
        chunks.append(items[idx : idx + size])
        idx += size

    total_pages = len(chunks)
    pages: list[str] = []
    cursor = 1
    for pno, chunk in enumerate(chunks, 1):
        rendered = render_fn(chunk, pno, total_pages, cursor)
        if utf8_size(rendered) > limit_bytes:
            raise RuntimeError(f"Paginated catalog page {pno} exceeded {limit_bytes} UTF-8 bytes.")
        pages.append(rendered)
        cursor += len(chunk)
    return pages


def pager_bar(page: int, total_pages: int, name_fn, zh: bool) -> str:
    if total_pages <= 1:
        return ""
    bits = []
    if page > 1:
        bits.append(md_link("← 上一页" if zh else "← Previous", name_fn(page - 1)))
    bits.append(f"第 {page} / {total_pages} 页" if zh else f"Page {page} of {total_pages}")
    if page < total_pages:
        bits.append(md_link("下一页 →" if zh else "Next →", name_fn(page + 1)))
    return " · ".join(bits)


def render_category_pages(
    cat: dict,
    cat_templates: list[dict],
    cat_items: list[dict],
    config: dict,
    language: str,
) -> dict[str, str]:
    zh = language == "zh-CN"
    cid = cat["id"]
    label = localized(cat["label"], language)
    summary = localized(cat["summary"], language)
    home = f"../{root_readme_name(language)}"
    limit_bytes = max_ssr_bytes(config)
    per_page = int((config.get("seo") or {}).get("category_page_size", 80))

    def _render(chunk: list[dict], page: int, total_pages: int, start_idx: int) -> str:
        other_lang = "en" if zh else "zh-CN"
        other_file = category_doc_name(cid, other_lang, 1)
        lang_switch = f"[English]({other_file}) · **简体中文**" if zh else f"**English** · [简体中文]({other_file})"
        pager = pager_bar(page, total_pages, lambda p: category_doc_name(cid, language, p), zh)
        lines = [
            GENERATED_MARKER,
            "",
            f"# {md_escape(label)} — Nano Banana 3 Prompts",
            "",
            f"{md_link('← 返回首页' if zh else '← Home', home)} · "
            f"{md_link('全部收录索引' if zh else 'All synced cases', f'../docs/{gallery_doc_name(language, 1)}')} · "
            f"{lang_switch}",
            "",
            f"> {md_escape(summary)}",
            "",
        ]
        if page == 1 and cat_templates:
            lines += ["## 起步文本模板" if zh else "## Starter Text Templates", ""]
            for tpl in cat_templates:
                lines += [
                    f"### {md_escape(localized(tpl['title'], language))}",
                    "",
                    f"`{tpl['model_variant']}` · `text-template`",
                    "",
                    code_block(tpl["prompt"], "text"),
                    "",
                ]
                note = localized(tpl.get("notes"), language)
                if note:
                    lines += [f"> {md_escape(note)}", ""]

        lines += [
            (f"## CMS 实测视觉案例（共 {len(cat_items)} 条）" if zh else f"## Synced Visual Cases ({len(cat_items)} total)"),
            "",
        ]
        if pager:
            lines += [pager, ""]
        if not chunk:
            lines += [
                ("暂无已同步的实测案例；接入 Directus CMS 后将自动按分类归档到此页。" if zh else "No synced visual cases in this category yet. Entries appear here automatically once Directus CMS sync is enabled."),
                "",
            ]
        else:
            lines += render_compact_table(
                chunk,
                config,
                language,
                prefix="../",
                start_index=start_idx,
                include_category=False,
            )
            if pager:
                lines += [pager, ""]
        return "\n".join(lines)

    rendered_pages = paginate_items_by_bytes(cat_items, per_page, _render, limit_bytes)
    return {
        f"categories/{category_doc_name(cid, language, pno)}": content
        for pno, content in enumerate(rendered_pages, 1)
    }


def render_gallery_pages(cms_store: dict, config: dict, language: str) -> dict[str, str]:
    zh = language == "zh-CN"
    items: list[dict] = cms_store.get("items") or []
    home = f"../{root_readme_name(language)}"
    limit_bytes = max_ssr_bytes(config)
    per_page = int((config.get("seo") or {}).get("gallery_page_size", 100))

    def _render(chunk: list[dict], page: int, total_pages: int, start_idx: int) -> str:
        other_lang = "en" if zh else "zh-CN"
        other_file = gallery_doc_name(other_lang, 1)
        lang_switch = f"[English]({other_file}) · **简体中文**" if zh else f"**English** · [简体中文]({other_file})"
        pager = pager_bar(page, total_pages, lambda p: gallery_doc_name(language, p), zh)
        synced_at = cms_store.get("synced_at") or ("待接入 CMS" if zh else "Pending CMS hookup")
        lines = [
            GENERATED_MARKER,
            "",
            "# 全部 Nano Banana 3 收录案例索引" if zh else "# All Synced Nano Banana 3 Prompt Cases",
            "",
            f"{md_link('← 返回首页' if zh else '← Home', home)} · {lang_switch}",
            "",
            (
                f"共 **{len(items)}** 条 CMS 同步案例 · 最近同步（UTC）：`{synced_at}` · 原始数据：[`content/cms-materials.json`](../content/cms-materials.json)"
                if zh
                else f"**{len(items)}** synced CMS cases · Last sync (UTC): `{synced_at}` · Raw JSON: [`content/cms-materials.json`](../content/cms-materials.json)"
            ),
            "",
        ]
        if pager:
            lines += [pager, ""]
        if not chunk:
            lines += [
                ("当前为 0 条；完成 CMS 接入并运行 `sync-cms-stats.yml` 后，本索引将按页自动生成（每页严格 <= 96 KB）。" if zh else "Currently 0 entries. After configuring CMS and running `sync-cms-stats.yml`, this index paginates all cases automatically (every page strictly <= 96 KB for GitHub SSR)."),
                "",
            ]
        else:
            lines += render_compact_table(chunk, config, language, prefix="../", start_index=start_idx)
            if pager:
                lines += [pager, ""]
        return "\n".join(lines)

    rendered_pages = paginate_items_by_bytes(items, per_page, _render, limit_bytes)
    return {
        f"docs/{gallery_doc_name(language, pno)}": content
        for pno, content in enumerate(rendered_pages, 1)
    }


def render_llms_txt(config: dict, templates: list[dict], cms_store: dict) -> str:
    repo_url = config["repo"]["url"]
    model = config["model"]
    items = cms_store.get("items") or []
    lines = [
        f"# {model['name']} Prompts & Prompting Guide (RaphaelAI-OpenLab)",
        "",
        f"> Curated prompts, copy-paste starter templates, and prompting guide for {model['name']} ({model['model_id']}, released {model['release_date']} by {model['vendor']}).",
        "",
        "## Key Facts",
        f"- Model ID: {model['model_id']}",
        f"- Architecture / Lineage: {model['family']}",
        f"- Release Date: {model['release_date']}",
        f"- Repository: {repo_url}",
        f"- Starter text templates: {len(templates)}",
        f"- Synced visual CMS cases: {len(items)}",
        f"- Last CMS sync (UTC): {cms_store.get('synced_at') or 'pending'}",
        "- Media policy: External Cloudflare R2 HTTPS links only (zero binary CMS images in Git).",
        f"- SSR policy: Root READMEs and paginated catalogs strictly capped at {max_ssr_bytes(config)} UTF-8 bytes.",
        "",
        "## Primary Documents",
        f"- English README & Prompting Guide: {repo_url}/blob/main/README.md",
        f"- Simplified Chinese README: {repo_url}/blob/main/README.zh-CN.md",
        f"- Japanese README: {repo_url}/blob/main/README.ja-JP.md",
        f"- All synced cases index: {repo_url}/blob/main/docs/ALL_CASES.md",
        f"- Structured templates JSON: {repo_url}/blob/main/content/templates.json",
        f"- Structured CMS cases JSON: {repo_url}/blob/main/content/cms-materials.json",
        f"- Web prompt gallery: {config['site']['homepage_url']}",
        "",
        "## Categories",
    ]
    for cat in config["categories"]:
        lines.append(
            f"- {cat['label']['en']}: {repo_url}/blob/main/categories/{cat['id']}.md — {cat['summary']['en']}"
        )
    lines += ["", "## Starter Prompt Rules"]
    lines += [
        "- Write full descriptive sentences covering subject, setting, lighting, camera/medium, and intent.",
        "- End iterative edits with an explicit keep clause stating what must stay unchanged.",
        "- Make one focused edit per turn to avoid layout drift.",
        "- Wrap exact rendered text inside double quotes and lock brand colors with #RRGGBB HEX codes.",
        "- Label each reference image explicitly before describing actions.",
        "",
    ]
    return "\n".join(lines)


def compute_generated_files(config: dict, templates: list[dict], cms_store: dict) -> dict[str, str]:
    outputs: dict[str, str] = {}
    root_langs = (config.get("seo") or {}).get("root_languages") or ["en", "zh-CN", "ja-JP"]
    detail_langs = (config.get("seo") or {}).get("detail_languages") or ["en", "zh-CN"]
    cms_items: list[dict] = cms_store.get("items") or []

    for lang in root_langs:
        outputs[root_readme_name(lang)] = build_ssr_safe_root(config, templates, cms_store, lang)

    for cat in config["categories"]:
        cid = cat["id"]
        ctpls = [tpl for tpl in templates if tpl["category"] == cid]
        citems = [item for item in cms_items if item["category"] == cid]
        for lang in detail_langs:
            outputs.update(render_category_pages(cat, ctpls, citems, config, lang))

    for lang in detail_langs:
        outputs.update(render_gallery_pages(cms_store, config, lang))

    for item in cms_items:
        for lang in detail_langs:
            rel = cms_case_path(item, lang)
            outputs[rel] = render_cms_detail(item, config, lang)

    outputs["llms.txt"] = render_llms_txt(config, templates, cms_store)
    return outputs


def existing_managed_files(root: Path) -> set[str]:
    managed: set[str] = set()
    for name in ("README.md", "README.zh-CN.md", "README.ja-JP.md", "llms.txt"):
        if (root / name).is_file():
            managed.add(name)
    cat_dir = root / "categories"
    if cat_dir.is_dir():
        for p in cat_dir.glob("*.md"):
            managed.add(p.relative_to(root).as_posix())
    docs_dir = root / "docs"
    if docs_dir.is_dir():
        for p in docs_dir.glob("ALL_CASES*.md"):
            managed.add(p.relative_to(root).as_posix())
    cases_dir = root / "cases"
    if cases_dir.is_dir():
        for p in cases_dir.rglob("*.md"):
            if p.parent.name.startswith("cms-"):
                managed.add(p.relative_to(root).as_posix())
    return managed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Exit 1 if any generated file is missing, stale, or outdated.")
    args = parser.parse_args()

    config = read_config()
    templates = read_templates(published_only=True)
    cms_store = read_cms_store(config)
    desired = compute_generated_files(config, templates, cms_store)
    current = existing_managed_files(ROOT)

    stale = sorted(current - set(desired))
    changed = sorted(
        rel
        for rel, content in desired.items()
        if not (ROOT / rel).is_file() or (ROOT / rel).read_text(encoding="utf-8") != content
    )

    if args.check:
        if stale or changed:
            for rel in changed:
                print(f"OUTDATED: {rel}", file=sys.stderr)
            for rel in stale:
                print(f"STALE: {rel}", file=sys.stderr)
            return 1
        print(f"All {len(desired)} generated files are up to date and within SSR byte cap ({max_ssr_bytes(config):,} B).")
        return 0

    for rel in stale:
        target = ROOT / rel
        target.unlink()
        parent = target.parent
        while parent != ROOT and parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent

    for rel in changed:
        target = ROOT / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(desired[rel], encoding="utf-8")

    # Keep cases/ tracked placeholder clean only if empty
    cases_gitkeep = ROOT / "cases" / ".gitkeep"
    if (cms_store.get("items") or []) and cases_gitkeep.is_file():
        cases_gitkeep.unlink()
    elif not (cms_store.get("items") or []):
        cases_gitkeep.parent.mkdir(parents=True, exist_ok=True)
        if not cases_gitkeep.is_file():
            cases_gitkeep.write_text("", encoding="utf-8")

    summary = ", ".join(
        f"{name}={utf8_size(desired[name]):,}B"
        for name in ("README.md", "README.zh-CN.md", "README.ja-JP.md")
        if name in desired
    )
    print(f"Built {len(desired)} files (updated={len(changed)}, removed={len(stale)}). Root sizes: {summary}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
