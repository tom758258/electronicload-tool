# Offline Help maintenance

The CLI Help sources are [English CLI User Guide](../cli/USER_GUIDE.md) and [Traditional Chinese CLI User Guide](../cli/USER_GUIDE.zh-TW.md). The WebUI Help sources are [English WebUI / Desktop User Guide](../webui/USER_GUIDE.md),
[Traditional Chinese User Guide](../webui/USER_GUIDE.zh-TW.md),
[Supported Models](../core/supported-models.md) and
[Traditional Chinese Supported Models](../core/supported-models.zh-TW.md).

The template and stylesheet follow the other Tool projects. Help uses a local
external script under the WebUI's existing Content Security Policy; it uses the
current theme preference, including OS changes for System. No network is
needed for generation or normal Help reading. Optional repository
references in Supported Models are online links.

Generation uses Python-Markdown (the `Markdown` development dependency, as in
the Meters, Powers and Scopes tools) with fenced code, tables, sane lists and
Unicode heading anchors. Keep headings (levels 1–3 for chapter navigation),
links and languages aligned. Do not hand-edit generated HTML or its generated
stylesheet. The repository's `.gitattributes` keeps Help HTML and CSS line
endings at LF on every platform.

From the repository root, in the locked all-extras environment:

```powershell
uv run --no-sync python scripts/generate_help.py
uv run --no-sync python scripts/generate_help.py --output-dir .tmp_tests/help-preview
uv run --no-sync python scripts/generate_help.py --write
uv run --no-sync python scripts/generate_help.py --check
```

With no arguments the generator previews both bundles under
`.tmp_tests/generated_help/` (`cli/` and `webui/`, six files each) without
touching the bundled Help. `--output-dir PATH` previews to a chosen directory
instead; a relative path resolves from the current directory. `--write`
updates the bundled Help under `src/electronicload_tool_cli/help/` and
`src/electronicload_tool_webui/static/help/` directly. `--check` verifies the
bundled Help is synchronized without writing, and returns a non-zero exit
code when an expected asset is missing or outdated. The three options are
mutually exclusive.

The generator validates local page/anchor links and duplicate anchors, and
rejects script, event handlers and auto-loading resources, so raw HTML in a
source is limited to inert layout markup, explicit anchors and safe links
and cannot make the offline pages load or execute anything.
Synchronization is checked by the Code quality CI job and by
`tests/test_generate_help.py` in the full pytest suite, which also covers
Release verification; the Node frontend runner no longer checks Help.
`--check` compares each expected generated asset after normalizing CRLF line
endings to LF, so it does not by itself prove the committed files use LF
endings (`.gitattributes` provides that); it also does not detect extra or
stale files left in the Help directories, so remove obsolete assets manually
when a source page is retired. Commit generated pages and stylesheet together
with their sources. The local theme script is maintained directly in
`src/electronicload_tool_webui/static/help/help.js`; the CLI bundle carries a
generated copy. The existing static mount serves WebUI Help. CLI opens its own
bundled local file via `user-guide --lang en` or `--lang zh-TW`, without VISA
or a server. CLI assets include the generated shared CSS and theme script; the
CLI and WebUI runtime bundles have separate navigation and model pages.
