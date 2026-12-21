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
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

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

ID_RE = re.compile(r'\bid="([^"]+)"')
SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)
ANCHOR_PARAGRAPH_RE = re.compile(r'<p>(<a id="[a-z0-9-]+"></a>)</p>')
PLACEHOLDER_RE = re.compile(r"\{\{(" + "|".join(PLACEHOLDERS) + r")\}\}")

# The generated pages may contain only the template structure and the markup
# Python-Markdown produces for operator documents. Anything else in a source
# (script, event handlers, auto-loading resources, forms, ...) is rejected so
# the bundled Help stays offline and inert, as with the previous generator.
ALLOWED_ATTRIBUTES = {
    "html": {"lang", "data-theme"},
    "head": set(),
    "meta": {"charset", "name", "content"},
    "title": set(),
    "link": {"rel", "href"},
    "script": {"defer", "src"},
    "body": set(),
    "aside": {"class"},
    "div": {"class", "id"},
    "nav": {"id", "aria-labelledby"},
    "main": {"class", "id"},
    "a": {"href", "id", "title", "class"},
    "p": set(),
    "h1": {"id"}, "h2": {"id"}, "h3": {"id"},
    "h4": {"id"}, "h5": {"id"}, "h6": {"id"},
    "ul": set(),
    "ol": {"start"},
    "li": set(),
    "table": set(),
    "thead": set(),
    "tbody": set(),
    "tr": set(),
    "th": {"style"},
    "td": {"style"},
    "pre": set(),
    "code": {"class"},
    "strong": set(),
    "em": set(),
    "blockquote": set(),
    "hr": set(),
    "br": set(),
}
# Template-owned structure appears exactly this many times per page; a source
# document cannot add another copy.
STRUCTURE_COUNTS = {
    "html": 1, "head": 1, "meta": 2, "title": 1, "link": 1, "script": 1,
    "body": 1, "aside": 1, "div": 1, "nav": 1, "main": 1,
}


class HelpError(Exception):
    """A Help source, link or synchronization problem."""


def read_source(root: Path, relative_path: str) -> str:
    path = root / relative_path
    if not path.is_file():
        raise HelpError(f"Help source not found: {relative_path}")
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def rewrite_link(source: str, href: str, targets: dict[str, str]) -> str:
    # Validate the destination a browser would navigate to. The HTML parser
    # has already decoded character references in the href (&#10;, &NewLine;,
    # java&#9;script:, ...), and browsers strip leading C0 controls/spaces
    # and remove tab/newline characters, so any whitespace or control
    # character could otherwise smuggle a forbidden scheme past the checks
    # below and be rewritten as a repository path. Reject instead of
    # normalizing; legitimate links percent-encode such characters, and
    # legitimate entities (for example &amp; in a query) decode to ordinary
    # characters and are unaffected. Backslashes are likewise rejected, as
    # browsers treat them as path separators in special-scheme URLs.
    if "\\" in href or any(
        ord(character) <= 0x20 or ord(character) == 0x7F for character in href
    ):
        raise HelpError(f"Unsupported link in {source}: {href}")
    if href.startswith("#"):
        return href
    if href.lower().startswith(("https://", "http://")):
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
    # Read explicit anchors from the rendered content so an anchor shown
    # inside a code example stays example text, not a real anchor.
    reserved = explicit_anchor_ids(content) | set(ID_RE.findall(template))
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
    content = rewrite_links(content, source, targets)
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
    # Single-pass substitution: placeholder-shaped text in a title, heading
    # or body stays literal instead of being substituted again.
    return PLACEHOLDER_RE.sub(lambda match: values[match.group(1)], template)


class _LinkRewriter(HTMLParser):
    """Locate actual <a> tags whose href needs rewriting.

    Only those tag ranges are replaced in the original text, so prose,
    inline code, code examples and entity spellings elsewhere are
    reproduced byte for byte.
    """

    def __init__(self, content: str, source: str, targets: dict[str, str]) -> None:
        super().__init__(convert_charrefs=False)
        self.content = content
        self.source = source
        self.targets = targets
        self.line_starts = [0]
        self.line_starts.extend(
            index + 1 for index, char in enumerate(content) if char == "\n"
        )
        self.edits: list[tuple[int, int, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a" or not any(name == "href" for name, _v in attrs):
            return
        rendered = []
        for name, value in attrs:
            if name == "href" and value is not None:
                value = rewrite_link(self.source, value, self.targets)
            rendered.append(
                name if value is None else f'{name}="{html.escape(value, quote=True)}"'
            )
        line, column = self.getpos()
        start = self.line_starts[line - 1] + column
        self.edits.append(
            (start, start + len(self.get_starttag_text()),
             "<a " + " ".join(rendered) + ">")
        )


def rewrite_links(content: str, source: str, targets: dict[str, str]) -> str:
    rewriter = _LinkRewriter(content, source, targets)
    rewriter.feed(content)
    rewriter.close()
    for start, end, replacement in reversed(rewriter.edits):
        content = content[:start] + replacement + content[end:]
    return content


class _AnchorCollector(HTMLParser):
    """Collect ids of explicit anchors (<a id="..."> without href)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ids: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "a" and "href" not in attributes and attributes.get("id"):
            self.ids.add(attributes["id"])


def explicit_anchor_ids(content: str) -> set[str]:
    collector = _AnchorCollector()
    collector.feed(content)
    collector.close()
    return collector.ids


class _PageValidator(HTMLParser):
    """Validate one generated page against the offline Help allowlist.

    Parsing (instead of pattern matching) means quote style, letter case and
    spacing around "=" cannot smuggle attributes past the checks.
    """

    def __init__(self, name: str) -> None:
        super().__init__(convert_charrefs=True)
        self.name = name
        self.ids: list[str] = []
        self.hrefs: list[str] = []
        self.counts: dict[str, int] = {}
        self.stack: list[str] = []

    def _fail(self, detail: str) -> None:
        raise HelpError(f"Unsupported Help markup in {self.name}: {detail}")

    def handle_decl(self, decl: str) -> None:
        if decl.lower() != "doctype html":
            self._fail(f"<!{decl}>")

    def handle_comment(self, data: str) -> None:
        self._fail("HTML comment")

    def handle_pi(self, data: str) -> None:
        self._fail("processing instruction")

    def unknown_decl(self, data: str) -> None:
        # Marked sections (e.g. CDATA) are bogus comments to a browser, so
        # markup after them would be real; reject them outright.
        self._fail("marked section")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in ALLOWED_ATTRIBUTES:
            self._fail(f"<{tag}>")
        names = [name for name, _value in attrs]
        if len(names) != len(set(names)):
            self._fail(f"duplicate attribute on <{tag}>")
        attributes = dict(attrs)
        unsupported = set(attributes) - ALLOWED_ATTRIBUTES[tag]
        if unsupported:
            self._fail(f"<{tag}> attribute {sorted(unsupported)[0]}")
        self.counts[tag] = self.counts.get(tag, 0) + 1
        if tag not in ("meta", "link", "hr", "br"):
            self.stack.append(tag)
        if attributes.get("id"):
            self.ids.append(attributes["id"])
        self._validate_values(tag, attributes)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in ("meta", "link", "hr", "br"):
            # Browsers ignore the slash on non-void tags and treat them as
            # unclosed; reject instead of silently changing the structure.
            self._fail(f"self-closing <{tag}/>")
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if not self.stack or self.stack[-1] != tag:
            self._fail(f"unmatched </{tag}>")
        self.stack.pop()

    def _validate_values(self, tag: str, attributes: dict[str, str | None]) -> None:
        if tag == "meta" and attributes not in (
            {"charset": "utf-8"},
            {"name": "viewport", "content": "width=device-width, initial-scale=1"},
        ):
            self._fail("<meta> other than the template charset/viewport")
        elif tag == "link" and attributes != {"rel": "stylesheet", "href": "help.css"}:
            self._fail("<link> other than the bundled stylesheet")
        elif tag == "script" and attributes.get("src") != "help.js":
            self._fail("<script> other than the bundled theme script")
        elif tag == "a":
            if attributes.get("class") not in (None, "level-3"):
                self._fail('<a> class other than "level-3"')
            if attributes.get("href") is not None:
                self.hrefs.append(attributes["href"])
        elif tag == "code" and attributes.get("class") is not None:
            if not re.fullmatch(r"language-[\w+#./-]+", attributes["class"]):
                self._fail("<code> class other than a language class")
        elif tag in ("th", "td") and attributes.get("style") is not None:
            if not re.fullmatch(
                r"text-align: (left|center|right);", attributes["style"]
            ):
                self._fail(f"<{tag}> style other than table alignment")
        elif tag == "ol" and attributes.get("start") is not None:
            if not attributes["start"].isdigit():
                self._fail("<ol> start other than a number")

    def finish(self) -> None:
        if self.stack:
            self._fail(f"unclosed <{self.stack[-1]}>")
        for tag, expected in STRUCTURE_COUNTS.items():
            if self.counts.get(tag, 0) != expected:
                self._fail(
                    f"expected {expected} <{tag}>, found {self.counts.get(tag, 0)}"
                )


def validate_bundle(pages: dict[str, str]) -> None:
    validators: dict[str, _PageValidator] = {}
    ids_by_page: dict[str, set[str]] = {}
    for name, page in pages.items():
        validator = _PageValidator(name)
        validator.feed(page)
        validator.close()
        validator.finish()
        duplicates = sorted(
            {item for item in validator.ids if validator.ids.count(item) > 1}
        )
        if duplicates:
            raise HelpError(f"Duplicate anchor in {name}: {', '.join(duplicates)}")
        validators[name] = validator
        ids_by_page[name] = set(validator.ids)
    for name, validator in validators.items():
        for href in validator.hrefs:
            if href.lower().startswith(("https://", "http://")) or href == "help.css":
                continue
            if not href or SCHEME_RE.match(href) or href.startswith("//"):
                raise HelpError(f"Unsupported link in {name}: {href}")
            file, _, fragment = href.partition("#")
            target = unquote(file) or name
            if target not in pages or (
                fragment and unquote(fragment) not in ids_by_page[target]
            ):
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
