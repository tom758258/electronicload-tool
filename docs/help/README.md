# Offline Help maintenance

The CLI Help sources are [English CLI User Guide](../cli/USER_GUIDE.md) and [Traditional Chinese CLI User Guide](../cli/USER_GUIDE.zh-TW.md). The WebUI Help sources are [English WebUI / Desktop User Guide](../webui/USER_GUIDE.md),
[Traditional Chinese User Guide](../webui/USER_GUIDE.zh-TW.md),
[Supported Models](../core/supported-models.md) and
[Traditional Chinese Supported Models](../core/supported-models.zh-TW.md).

The template and stylesheet follow the other Tool projects. Help uses a local
external script under the WebUI's existing Content Security Policy; it uses the
current theme preference, including OS changes for System. No network or new
dependency is needed for generation or normal Help reading. Optional repository
references in Supported Models are online links.

The generator accepts the operator documents' Markdown subset: headings (levels
1–3), explicit anchors, paragraphs, single-level unordered lists, simple pipe
tables, fenced code and inline code/links. Keep headings, links and languages
aligned. Do not hand-edit generated HTML or its generated stylesheet. The repository's
`.gitattributes` keeps Help HTML and CSS line endings at LF on every platform.

From the repository root with Node:

```powershell
node scripts/generate_help.mjs
Copy-Item .tmp_tests/generated_help/webui/* src/electronicload_tool_webui/static/help/
Copy-Item .tmp_tests/generated_help/cli/* src/electronicload_tool_cli/help/
node scripts/generate_help.mjs --check
```

The generator validates local page/anchor links, and the existing frontend
runner checks synchronization. `--check` compares each expected generated
asset after normalizing CRLF line endings to LF, so it does not by itself
prove the committed files use LF endings (`.gitattributes` provides that);
it also does not detect extra or stale files left in the Help directories,
so remove obsolete assets manually when a source page is retired. Commit generated pages and stylesheet together
with their sources. The local theme script is maintained directly in
`src/electronicload_tool_webui/static/help/help.js`. The existing static mount serves WebUI Help. CLI opens its own bundled local file via `user-guide --lang en` or `--lang zh-TW`, without VISA or a server. CLI assets include the generated shared CSS and theme script; the CLI and WebUI runtime bundles have separate navigation and model pages.
