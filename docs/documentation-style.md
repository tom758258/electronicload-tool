# Documentation Style

[繁體中文](documentation-style.zh-TW.md)

This guide keeps Electronic Load Tool documentation accurate and consistent.
It describes how to write and maintain the documents; it does not define
instrument behavior.

## Authority

- Program behavior, the CLI parser and `--help`, Core policy constants and
  actual execution results are the authority for what the tool does. When a
  document and the program disagree, fix the document to match the program;
  propose program changes separately instead of documenting unimplemented
  behavior.
- [Supported Models](core/supported-models.md) is the authority for exact
  Product LIVE scope and model limits. Other documents link to it instead of
  restating the full matrix.
- [AGENTS.md](../AGENTS.md) defines repository and safety boundaries;
  [Testing Guidelines](testing-guidelines.md) defines verification practice.
- Contracts under `docs/contracts/` are the authority for machine-readable
  interfaces. Common contracts are shared across Tool projects: report
  problems instead of rewriting them in this repository alone.

## Document Roles

- The root [README](../README.md) is a summary: features, structure,
  dependencies, install, quick start, build, test, documentation index,
  contributing and license, in that order. Detail belongs in the subsystem
  documents, not duplicated in the root README.
- `docs/cli/README.md` and `docs/webui/README.md` are the detailed technical
  references for their surfaces. `USER_GUIDE.md` files are operator-facing
  and contain only what normal operation needs.
- [Monorepo Layout](architecture/monorepo-layout.md) owns repository
  structure and documentation ownership.
- [CHANGELOG.md](../CHANGELOG.md) uses `## vX.Y.Z` headings without dates.

## Bilingual Alignment

- English and Traditional Chinese documents are maintained as pairs and
  updated together, with the same meaning, structure and examples.
- Translated documents keep explicit `<a id="..."></a>` anchors matching the
  English heading anchors so cross-language links stay stable.
- Translate prose and labels; do not translate command names, option names,
  protocol keys, model IDs, enum values or file paths.
- Avoid a space before full-width punctuation in Traditional Chinese text.

## Writing

- State the current behavior and its exact scope and conditions. Do not
  describe a supported LIVE operation as offline, or an offline preview as
  hardware evidence.
- Prefer short paragraphs and lists. Use a table when it makes options,
  limits or mappings easier to compare; do not force every passage into a
  table.
- Give option names, defaults and ranges where an operator must supply them.
  Most CLI `--help` entries list option names without explanatory text, so
  the CLI README is the reference for their meaning.
- Examples use simulation or dry-run unless they are explicitly authorized
  LIVE procedures. Never put real VISA resources, serial numbers or private
  paths in tracked documentation; use placeholders.
- Use the actual UI label when referring to a WebUI control or status.

## Links and Help

- Internal links and anchors must resolve; check them after editing.
- `docs/help/` holds the Help sources (template, styles and maintenance
  notes); the bundled Help HTML under `src/` is generated from the operator
  guides and Supported Models. Edit the Markdown sources and regenerate with
  `uv run --no-sync python scripts/generate_help.py --write` as described in
  [Offline Help maintenance](help/README.md); never hand-edit generated Help.
