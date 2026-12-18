"""Generate the bundled CLI and WebUI offline Help from canonical Markdown.

Markdown parsing uses Python-Markdown (a development dependency), matching the
Meters, Powers and Scopes tools. This script owns only the Electronicload
bundle layout: separate CLI/WebUI navigation, link rewriting, anchor and
local-link validation, and the preview/write/check operation modes.
"""

from __future__ import annotations

import argparse
import html
import posixpath
import re
import sys
from pathlib import Path

import markdown
from markdown.extensions.toc import TocExtension, slugify_unicode

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_BLOB_URL = "https://github.com/tom758258/electronicload-tool/blob/main/"

WEBUI_SOURCES = (
    ("docs/webui/USER_GUIDE.md", "webui.html", "en"),
    ("docs/webui/USER_GUIDE.zh-TW.md", "webui.zh-TW.html", "zh-TW"),
    ("docs/core/supported-models.md", "supported-models.html", "en"),
    ("docs/core/supported-models.zh-TW.md", "supported-models.zh-TW.html", "zh-TW"),
)
CLI_SOURCES = (
    ("docs/cli/USER_GUIDE.md", "cli.html", "en"),
    ("docs/cli/USER_GUIDE.zh-TW.md", "cli.zh-TW.html", "zh-TW"),
    *WEBUI_SOURCES[2:],
)
BUNDLES = (
    ("webui", WEBUI_SOURCES, "src/electronicload_tool_webui/static/help"),
    ("cli", CLI_SOURCES, "src/electronicload_tool_cli/help"),
)
TEMPLATE_PATH = "docs/help/template.html"
STYLESHEET_PATH = "docs/help/help.css"
# The theme script is maintained directly in the WebUI bundle; the CLI bundle
# carries a generated copy of the same file.
SCRIPT_PATH = "src/electronicload_tool_webui/static/help/help.js"
PLACEHOLDERS = ("lang", "title", "contents", "navigation", "content")

HREF_RE = re.compile(r'href="([^"]*)"')
ID_RE = re.compile(r'\bid="([^"]+)"')
SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)
ANCHOR_PARAGRAPH_RE = re.compile(r'<p>(<a id="[a-z0-9-]+"></a>)</p>')
EXPLICIT_ANCHOR_RE = re.compile(r'^<a id="([a-z0-9-]+)"></a>$', re.MULTILINE)
SRC_RE = re.compile(r'\bsrc="([^"]*)"')


class HelpError(Exception):
    """A Help source, link or synchronization problem."""


def read_source(root: Path, relative_path: str) -> str:
    path = root / relative_path
    if not path.is_file():
        raise HelpError(f"Help source not found: {relative_path}")
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def rewrite_link(source: str, href: str, targets: dict[str, str]) -> str:
    if href.startswith("#"):
        return href
    if href.startswith(("https://", "http://")):
        return href
    if SCHEME_RE.match(href) or href.startswith("//"):
        raise HelpError(f"Unsupported link in {source}: {href}")
    path, separator, fragment = href.partition("#")
    if not path:
        raise HelpError(f"Unsupported link in {source}: {href}")
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(source), path))
    if resolved == ".." or resolved.startswith("../"):
        raise HelpError(f"Link escapes repository in {source}: {href}")
    # Pages bundled in this surface stay local; other repository references
    # are optional online links. All required operator content is bundled.
    target = targets.get(resolved, REPOSITORY_BLOB_URL + resolved)
    return target + (separator + fragment if separator else "")


def flatten_toc(tokens: list[dict]) -> list[dict]:
    flattened = []
    for token in tokens:
        flattened.append(token)
        flattened.extend(flatten_toc(token["children"]))
    return flattened


def render_page(
    root: Path,
    source: str,
    output: str,
    lang: str,
    sources: tuple[tuple[str, str, str], ...],
    template: str,
) -> str:
    text = read_source(root, source).strip()
    renderer = markdown.Markdown(
        extensions=[
            "fenced_code",
            "tables",
            "sane_lists",
            TocExtension(slugify=slugify_unicode),
        ]
    )
    content = renderer.convert(text)
    headings = flatten_toc(renderer.toc_tokens)
    titles = [heading["name"] for heading in headings if heading["level"] == 1]
    if not titles:
        raise HelpError(f"Missing title: {source}")
    # Explicit anchors keep their id; a heading that would reuse an explicit
    # or template id is suffixed instead, as the previous generator did.
    explicit_ids = EXPLICIT_ANCHOR_RE.findall(text)
    if len(explicit_ids) != len(set(explicit_ids)):
        raise HelpError(f"Duplicate anchor in {source}")
    reserved = set(explicit_ids) | set(ID_RE.findall(template))
    heading_ids = {heading["id"] for heading in headings}
    for heading in headings:
        if heading["id"] not in reserved:
            continue
        suffix = 1
        while f"{heading['id']}_{suffix}" in reserved | heading_ids:
            suffix += 1
        renamed = f"{heading['id']}_{suffix}"
        content = content.replace(
            f'<h{heading["level"]} id="{heading["id"]}"',
            f'<h{heading["level"]} id="{renamed}"',
            1,
        )
        heading_ids.discard(heading["id"])
        heading_ids.add(renamed)
        heading["id"] = renamed
    # Explicit anchors are block-level markers, not paragraphs.
    content = ANCHOR_PARAGRAPH_RE.sub(r"\1", content)
    targets = {item[0]: item[1] for item in sources}
    content = HREF_RE.sub(
        lambda match: 'href="{}"'.format(
            html.escape(
                rewrite_link(source, html.unescape(match.group(1)), targets), quote=True
            )
        ),
        content,
    )
    zh = lang == "zh-TW"
    guide = (
        ("cli.zh-TW.html" if zh else "cli.html")
        if sources[0][1].startswith("cli")
        else ("webui.zh-TW.html" if zh else "webui.html")
    )
    model = "supported-models.zh-TW.html" if zh else "supported-models.html"
    other_page = model if output == guide else guide
    other_label = (
        ("支援型號" if zh else "Supported Models")
        if output == guide
        else ("使用者指南" if zh else "User Guide")
    )
    navigation = [f'      <a href="{other_page}">{other_label}</a>']
    navigation.extend(
        '      <a href="#{}"{}>{}</a>'.format(
            html.escape(heading["id"], quote=True),
            ' class="level-3"' if heading["level"] == 3 else "",
            html.escape(heading["name"]),
        )
        for heading in headings
        if heading["level"] in (2, 3)
    )
    if output == model:
        notice = (
            "其他儲存庫文件連結為選用的線上參考；本頁內容可離線閱讀。"
            if zh
            else "Additional repository links are optional online references; "
            "this page can be read offline."
        )
        content = f"<p>{notice}</p>\n{content}"
    values = {
        "lang": lang,
        "title": html.escape(titles[0]),
        "contents": "章節導覽" if zh else "Contents",
        "navigation": "\n".join(navigation),
        "content": content,
    }
    page = template
    for name in PLACEHOLDERS:
        page = page.replace("{{" + name + "}}", values[name])
    return page


def validate_bundle(pages: dict[str, str]) -> None:
    ids_by_page: dict[str, set[str]] = {}
    for name, page in pages.items():
        ids = ID_RE.findall(page)
        duplicates = sorted({item for item in ids if ids.count(item) > 1})
        if duplicates:
            raise HelpError(f"Duplicate anchor in {name}: {', '.join(duplicates)}")
        ids_by_page[name] = set(ids)
    for name, page in pages.items():
        for src in SRC_RE.findall(page):
            if src != "help.js":
                raise HelpError(f"Unsupported Help resource: {name} -> {src}")
        for href in HREF_RE.findall(page):
            href = html.unescape(href)
            if href.startswith(("https://", "http://")) or href == "help.css":
                continue
            file, _, fragment = href.partition("#")
            target = file or name
            if target not in pages or (fragment and fragment not in ids_by_page[target]):
                raise HelpError(f"Broken Help link: {name} -> {href}")


def build_bundles(root: Path = ROOT) -> dict[str, dict[str, str]]:
    """Return {surface: {asset name: content}} for both Help bundles."""
    template = read_source(root, TEMPLATE_PATH)
    for name in PLACEHOLDERS:
        if template.count("{{" + name + "}}") != 1:
            raise HelpError(f"Help template must contain {{{{{name}}}}} exactly once.")
    stylesheet = read_source(root, STYLESHEET_PATH)
    script = read_source(root, SCRIPT_PATH)
    bundles: dict[str, dict[str, str]] = {}
    for surface, sources, _runtime in BUNDLES:
        pages = {
            output: render_page(root, source, output, lang, sources, template)
            for source, output, lang in sources
        }
        validate_bundle(pages)
        bundles[surface] = {**pages, "help.css": stylesheet, "help.js": script}
    return bundles


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(
        description="Generate the bundled CLI and WebUI offline Help."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--output-dir",
        type=Path,
        metavar="PATH",
        help="preview directory (relative paths resolve from the current "
        "directory); contains cli/ and webui/",
    )
    mode.add_argument(
        "--write", action="store_true", help="update the bundled Help in src/"
    )
    mode.add_argument(
        "--check",
        action="store_true",
        help="verify the bundled Help is synchronized, without writing",
    )
    args = parser.parse_args(argv)
    try:
        bundles = build_bundles(root)
        if args.check:
            problems = []
            for surface, _sources, runtime in BUNDLES:
                for name, content in bundles[surface].items():
                    target = root / runtime / name
                    if not target.is_file():
                        problems.append(f"missing {runtime}/{name}")
                    elif target.read_text(encoding="utf-8").replace("\r\n", "\n") != content:
                        problems.append(f"outdated {runtime}/{name}")
            if problems:
                raise HelpError("Help assets are not synchronized: " + "; ".join(problems))
            print("PASS: CLI and WebUI Help assets and local links are synchronized.")
            return 0
        if args.write:
            destinations = {surface: root / runtime for surface, _s, runtime in BUNDLES}
        else:
            preview = args.output_dir or root / ".tmp_tests" / "generated_help"
            destinations = {surface: preview / surface for surface, _s, _r in BUNDLES}
        for surface, assets in bundles.items():
            destination = destinations[surface]
            destination.mkdir(parents=True, exist_ok=True)
            for name, content in assets.items():
                (destination / name).write_text(content, encoding="utf-8", newline="\n")
        print("Generated CLI and WebUI Help.")
        return 0
    except (HelpError, OSError, UnicodeDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
