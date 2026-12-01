# Offline Help maintenance

The WebUI Help sources are [English User Guide](../webui/USER_GUIDE.md),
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
aligned. Do not hand-edit generated HTML or its generated stylesheet.

From the repository root with Node:

```powershell
node scripts/generate_help.mjs
Copy-Item .tmp_tests/generated_help/* src/electronicload_tool_webui/static/help/
node scripts/generate_help.mjs --check
```

The generator validates local page/anchor links, and the existing frontend
runner checks synchronization. Commit generated pages and stylesheet together
with their sources. The local theme script is maintained directly in
`src/electronicload_tool_webui/static/help/help.js`. The existing static mount
serves these files; the installed WebUI smoke verifies their presence.
