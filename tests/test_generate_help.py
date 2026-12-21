"""Focused checks for the Python offline Help generator."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "generate_help", ROOT / "scripts" / "generate_help.py"
)
generate_help = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(generate_help)

GUIDES = {
    "docs/cli/USER_GUIDE.md": (
        "# CLI Guide\n\n## Start\n\nSee [Supported Models](../core/supported-models.md), "
        "[CLI README](README.md#worker) and [site](https://example.com).\n\n"
        "| Mode | Value |\n| --- | --- |\n| CC | `1 A` |\n\n"
        "```powershell\nrun --check\n```\n"
    ),
    "docs/cli/USER_GUIDE.zh-TW.md": "# CLI 指南\n\n## 開始\n\n內容。\n",
    "docs/webui/USER_GUIDE.md": "# WebUI Guide\n\n## Start\n\n- one\n- two\n",
    "docs/webui/USER_GUIDE.zh-TW.md": "# WebUI 指南\n\n## 開始\n\n內容。\n",
    "docs/core/supported-models.md": (
        '# Supported Models\n\n<a id="models"></a>\n\n## Models\n\n'
        "See [CLI README](../cli/README.md).\n"
    ),
    "docs/core/supported-models.zh-TW.md": "# 支援型號\n\n## 型號\n\n內容。\n",
}


@pytest.fixture()
def help_root(tmp_path: Path) -> Path:
    files = {
        **GUIDES,
        "docs/help/template.html": (
            '<!doctype html>\n<html lang="{{lang}}" data-theme="system"><head>'
            '<meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            "<title>{{title}}</title>"
            '<link rel="stylesheet" href="help.css">'
            '<script defer src="help.js"></script></head><body>'
            '<aside class="help-sidebar">'
            '<div class="help-sidebar-title" id="toc-title">{{contents}}</div>'
            '<nav id="toc" aria-labelledby="toc-title">{{navigation}}</nav></aside>'
            '<main class="help-content" id="help-content">{{content}}</main>'
            "</body></html>\n"
        ),
        "docs/help/help.css": "body {}\n",
        "src/electronicload_tool_webui/static/help/help.js": "// theme\n",
    }
    for relative, content in files.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
    return tmp_path


def test_bundles_render_bilingual_pages_links_and_assets(help_root: Path) -> None:
    bundles = generate_help.build_bundles(help_root)

    assert set(bundles) == {"cli", "webui"}
    for assets in bundles.values():
        assert len(assets) == 6
        assert assets["help.css"] == "body {}\n"
        assert assets["help.js"] == "// theme\n"
    cli = bundles["cli"]["cli.html"]
    assert '<html lang="en" data-theme="system">' in cli
    assert "<title>CLI Guide</title>" in cli
    assert 'href="supported-models.html"' in cli
    assert (
        'href="https://github.com/tom758258/electronicload-tool/blob/main/'
        'docs/cli/README.md#worker"' in cli
    )
    assert 'href="https://example.com"' in cli
    assert "<table>" in cli and "<code>1 A</code>" in cli
    assert 'class="language-powershell"' in cli
    assert 'href="#start"' in cli  # chapter navigation
    assert 'href="supported-models.html">Supported Models</a>' in cli
    models = bundles["webui"]["supported-models.html"]
    assert "optional online references" in models
    assert '<a id="models"></a>' in models
    # The explicit anchor keeps its id; the colliding heading is suffixed.
    assert '<h2 id="models_1">Models</h2>' in models
    assert 'href="#models_1"' in models
    assert 'href="webui.html">User Guide</a>' in models
    assert "章節導覽" in bundles["webui"]["webui.zh-TW.html"]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ('\n<a id="dup"></a>\n\n<a id="dup"></a>\n', "Duplicate anchor"),
        ("\n[broken](#missing)\n", "Broken Help link"),
        ("\n[mail](mailto:a@example.com)\n", "Unsupported link"),
        ("\n[escape](../../../outside.md)\n", "Link escapes repository"),
        ("\n![diagram](diagram.png)\n", "Unsupported Help markup"),
        # Raw HTML must not bypass link/resource validation, whatever quote
        # style, letter case or spacing the attributes use.
        ("\n<script>alert(1)</script>\n", "Unsupported Help markup"),
        ('\n<span onclick="x()">y</span>\n', "Unsupported Help markup"),
        ('\n<svg onload="alert(1)"></svg>\n', "Unsupported Help markup"),
        ("\n<a href='javascript:alert(1)'>x</a>\n", "Unsupported link"),
        ("\n<a href='data:text/html,x'>x</a>\n", "Unsupported link"),
        ("\n<a href='vbscript:msgbox(1)'>x</a>\n", "Unsupported link"),
        # Whitespace, tab, newline and control characters must not smuggle
        # a forbidden scheme past the check, whether written literally or
        # as an HTML entity the parser decodes before rewriting.
        ('\n<a href=" javascript:alert(1)">x</a>\n', "Unsupported link"),
        ('\n<a href="\tjavascript:alert(1)">x</a>\n', "Unsupported link"),
        ('\n<a href="java\tscript:alert(1)">x</a>\n', "Unsupported link"),
        ('\n<a href="java\nscript:alert(1)">x</a>\n', "Unsupported link"),
        ('\n<a href="\x01javascript:alert(1)">x</a>\n', "Unsupported link"),
        ('\n<a href="&#10;javascript:alert(1)">x</a>\n', "Unsupported link"),
        ('\n<a href="&NewLine;javascript:alert(1)">x</a>\n', "Unsupported link"),
        ('\n<a href="java&#9;script:alert(1)">x</a>\n', "Unsupported link"),
        ('\n<a href="&#1;javascript:alert(1)">x</a>\n', "Unsupported link"),
        ("\n[x](&#10;javascript:alert(1))\n", "Unsupported link"),
        ("\n[x](java&#9;script:alert(1))\n", "Unsupported link"),
        ('\n<a href=" data:text/html;base64,eA==">x</a>\n', "Unsupported link"),
        ('\n<a href="&#32;data:text/html,x">x</a>\n', "Unsupported link"),
        ("\n<a href='\\/evil.example'>x</a>\n", "Unsupported link"),
        ("\n<img src='https://example.com/x.png'>\n", "Unsupported Help markup"),
        ("\n<img src=https://example.com/x.png>\n", "Unsupported Help markup"),
        ('\n<img SRC="https://example.com/x.png">\n', "Unsupported Help markup"),
        ('\n<img src = "https://example.com/x.png">\n', "Unsupported Help markup"),
        ('\n<img srcset="https://example.com/x.png 1x">\n', "Unsupported Help markup"),
        ('\n<video poster="https://example.com/x.png"></video>\n', "Unsupported Help markup"),
        ('\n<object data="https://example.com/x"></object>\n', "Unsupported Help markup"),
        ('\n<link rel="stylesheet" href="https://example.com/x.css">\n', "Unsupported Help markup"),
        ('\n<meta http-equiv="refresh" content="0; url=https://example.com">\n', "Unsupported Help markup"),
        ('\n<div style="background:url(https://example.com/x)">y</div>\n', "Unsupported Help markup"),
        ('\n<form action="https://example.com"></form>\n', "Unsupported Help markup"),
        ('\n<iframe src="https://example.com"></iframe>\n', "Unsupported Help markup"),
        ("\n<!-- comment -->\n", "Unsupported Help markup"),
        ('\n<a href="supported-models.html" title="a" title="b">x</a>\n', "Unsupported Help markup"),
        # Marked sections are bogus comments to a browser; markup after
        # them would be real, so they are rejected outright.
        ("\n<![CDATA[><script>alert(1)</script>]]>\n", "Unsupported Help markup"),
        ("\n<![CDATA[><img src=x onerror=alert(1)>]]>\n", "Unsupported Help markup"),
        ("\n<![CDATA[><a href='javascript:alert(1)'>x</a>]]>\n", "Unsupported Help markup"),
        ("\n<![CDATA[hello]]>\n", "Unsupported Help markup"),
        ("\ntext </main> more\n", "Unsupported Help markup"),
        ("\n<p>layout\n", "Unsupported Help markup"),
        ("\n<p/>after\n", "Unsupported Help markup"),
        ("\n<a href='https://example.com'/>after\n", "Unsupported Help markup"),
    ],
)
def test_invalid_help_sources_fail(help_root: Path, change: str, message: str) -> None:
    guide = help_root / "docs/cli/USER_GUIDE.md"
    guide.write_text(guide.read_text(encoding="utf-8") + change, encoding="utf-8")

    with pytest.raises(generate_help.HelpError, match=message):
        generate_help.build_bundles(help_root)


def test_preview_write_and_check_modes(help_root: Path, monkeypatch) -> None:
    runtime = help_root / "src/electronicload_tool_cli/help/cli.html"
    runtime.parent.mkdir(parents=True, exist_ok=True)
    runtime.write_text("sentinel\n", encoding="utf-8")

    assert generate_help.main([], root=help_root) == 0
    preview = help_root / ".tmp_tests/generated_help"
    assert (preview / "cli/cli.html").is_file()
    assert (preview / "webui/webui.html").is_file()
    assert runtime.read_text(encoding="utf-8") == "sentinel\n"

    monkeypatch.chdir(help_root)
    assert generate_help.main(["--output-dir", "preview-out"], root=help_root) == 0
    assert (help_root / "preview-out/cli/cli.html").is_file()
    assert runtime.read_text(encoding="utf-8") == "sentinel\n"

    assert generate_help.main(["--check"], root=help_root) == 1
    assert runtime.read_text(encoding="utf-8") == "sentinel\n"

    assert generate_help.main(["--write"], root=help_root) == 0
    assert "CLI Guide" in runtime.read_text(encoding="utf-8")
    assert generate_help.main(["--check"], root=help_root) == 0

    runtime.unlink()
    assert generate_help.main(["--check"], root=help_root) == 1


def test_modes_are_mutually_exclusive(help_root: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        generate_help.main(["--write", "--check"], root=help_root)
    assert excinfo.value.code == 2


def test_placeholder_shaped_text_stays_literal(help_root: Path) -> None:
    guide = help_root / "docs/cli/USER_GUIDE.md"
    guide.write_text(
        guide.read_text(encoding="utf-8")
        .replace("# CLI Guide", "# Guide {{navigation}}")
        .replace("## Start", "## {{content}}")
        + "\nBody {{title}} and {{lang}}.\n",
        encoding="utf-8",
    )

    cli = generate_help.build_bundles(help_root)["cli"]["cli.html"]

    assert "<title>Guide {{navigation}}</title>" in cli
    assert ">{{content}}</a>" in cli  # navigation label stays literal
    assert "Body {{title}} and {{lang}}." in cli


def test_anchor_inside_code_example_is_not_an_anchor(help_root: Path) -> None:
    guide = help_root / "docs/cli/USER_GUIDE.md"
    guide.write_text(
        guide.read_text(encoding="utf-8")
        + '\n<a id="demo"></a>\n\n```html\n<a id="demo"></a>\n<a id="demo"></a>\n```\n',
        encoding="utf-8",
    )

    cli = generate_help.build_bundles(help_root)["cli"]["cli.html"]

    assert cli.count('<a id="demo"></a>') == 1
    assert "&lt;a id=" in cli  # the example stays visible as code text


def test_titled_and_raw_safe_links(help_root: Path) -> None:
    guide = help_root / "docs/cli/USER_GUIDE.md"
    guide.write_text(
        guide.read_text(encoding="utf-8")
        + '\n[Titled](../core/supported-models.md "Models") and '
        + "<a href='https://example.com'>raw</a> "
        + "<a href='../core/supported-models.md'>models</a> <a id='start'></a>\n",
        encoding="utf-8",
    )

    cli = generate_help.build_bundles(help_root)["cli"]["cli.html"]

    assert 'href="supported-models.html" title="Models"' in cli
    assert 'href="https://example.com"' in cli
    assert '<a href="supported-models.html">models</a>' in cli
    # A single-quoted explicit anchor is still an anchor: it keeps the id
    # and the colliding heading is suffixed, leaving no duplicate id.
    assert cli.count('id="start"') + cli.count("id='start'") == 1
    assert '<h2 id="start_1">Start</h2>' in cli


def test_legal_links_and_entities_are_preserved(help_root: Path) -> None:
    guide = help_root / "docs/cli/USER_GUIDE.md"
    guide.write_text(
        guide.read_text(encoding="utf-8")
        + "\n[secure](https://example.com/?a=1&amp;b=2) "
        + "[plain](http://example.com) [upper](HTTPS://example.com) "
        + "[models](../core/supported-models.md) [start](#start)\n\n"
        + '<a href="https://example.com/?a=1&amp;b=2">raw entity</a> '
        + '<a href="&#104;ttps://example.com">entity scheme</a> '
        + '<a href="../core/supported-models&#46;md">entity path</a>\n\n'
        + "```html\n"
        + '<a href=" javascript:alert(1)">example</a>\n'
        + '<a href="&#10;javascript:alert(1)">example</a>\n'
        + "```\n",
        encoding="utf-8",
    )

    cli = generate_help.build_bundles(help_root)["cli"]["cli.html"]

    assert 'href="https://example.com/?a=1&amp;b=2"' in cli
    assert 'href="http://example.com"' in cli
    assert 'href="HTTPS://example.com"' in cli
    assert '<a href="supported-models.html">models</a>' in cli
    assert '<a href="#start">start</a>' in cli
    assert '<a href="https://example.com">entity scheme</a>' in cli
    assert '<a href="supported-models.html">entity path</a>' in cli
    # Forbidden-looking markup inside a code example stays example text.
    assert "&lt;a href=" in cli
    assert 'href=" javascript:alert(1)"' not in cli


def test_href_literal_text_is_not_rewritten(help_root: Path) -> None:
    guide = help_root / "docs/cli/USER_GUIDE.md"
    guide.write_text(
        guide.read_text(encoding="utf-8")
        + '\nSet href="docs.md" or `href="../core/supported-models.md"` literally.\n'
        + "\n```html\n<a href=\"docs.md\">x</a>\n```\n",
        encoding="utf-8",
    )

    cli = generate_help.build_bundles(help_root)["cli"]["cli.html"]

    assert 'href="docs.md"' in cli
    assert "blob/main" not in cli.split("Set href=")[1].split("</p>")[0]
    assert "&lt;a href=" in cli  # fenced example stays visible as code


def test_code_language_names_and_inert_raw_html(help_root: Path) -> None:
    guide = help_root / "docs/cli/USER_GUIDE.md"
    guide.write_text(
        guide.read_text(encoding="utf-8")
        + "\n```c++\nint main() {}\n```\n\n```c#\nclass X {}\n```\n"
        + "\n```python3.11\nx = 1\n```\n\n<p>layout</p>\n",
        encoding="utf-8",
    )

    cli = generate_help.build_bundles(help_root)["cli"]["cli.html"]

    assert 'class="language-c++"' in cli
    assert 'class="language-c#"' in cli
    assert 'class="language-python3.11"' in cli
    assert "<p>layout</p>" in cli


def test_raw_html_text_is_preserved_byte_for_byte(help_root: Path) -> None:
    guide = help_root / "docs/cli/USER_GUIDE.md"
    guide.write_text(
        guide.read_text(encoding="utf-8")
        + "\n<p>R&D, AT&T, fish &amp chips, caf\u00e9</p>\n"
        + "\n[Models](../core/supported-models.md) next to R&D.\n",
        encoding="utf-8",
    )

    cli = generate_help.build_bundles(help_root)["cli"]["cli.html"]

    assert "<p>R&D, AT&T, fish &amp chips, caf\u00e9</p>" in cli
    assert '<a href="supported-models.html">Models</a> next to R&amp;D.' in cli


def test_bundled_help_is_synchronized() -> None:
    # The release Full pytest run relies on this check for Help synchronization.
    assert generate_help.main(["--check"]) == 0
