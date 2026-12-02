// Generate the bundled WebUI Help from canonical Markdown. Node is already used for frontend checks.
// Only the documented operator Markdown subset is accepted; no runtime or development dependency is added.
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { resolve, dirname } from "node:path";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const WEBUI_SOURCES = [
  [
    "docs/webui/USER_GUIDE.md",
    "webui.html",
    "en"
  ],
  [
    "docs/webui/USER_GUIDE.zh-TW.md",
    "webui.zh-TW.html",
    "zh-TW"
  ],
  [
    "docs/core/supported-models.md",
    "supported-models.html",
    "en"
  ],
  [
    "docs/core/supported-models.zh-TW.md",
    "supported-models.zh-TW.html",
    "zh-TW"
  ]
];
const CLI_SOURCES = [
  ["docs/cli/USER_GUIDE.md", "cli.html", "en"],
  ["docs/cli/USER_GUIDE.zh-TW.md", "cli.zh-TW.html", "zh-TW"],
  ...WEBUI_SOURCES.slice(2)
];
function generatePages(sources, read, template) {
  const targets = new Map(sources.map(([source, output]) => [source, output]));
  const esc = value => value.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  function normalize(path) {
    const parts = [];
    for (const part of path.split("/")) {
      if (!part || part === ".") continue;
      if (part === "..") {
        if (!parts.length) throw Error("Link escapes repository: " + path);
        parts.pop();
      } else parts.push(part);
    }
    return parts.join("/");
  }
  function link(source, href) {
    if (href.startsWith("#")) return href;
    if (/^https?:\/\//.test(href)) return href;
    if (/^[a-z][a-z0-9+.-]*:|^\/\//i.test(href)) throw Error("Unsupported link: " + href);
    const [path, fragment] = href.split("#");
    const resolved = normalize(source.slice(0, source.lastIndexOf("/") + 1) + path);
    // Optional repository references are online; all required operator content is bundled.
    return (targets.get(resolved) ?? ("https://github.com/tom758258/electronicload-tool/blob/main/" + resolved))
      + (fragment ? "#" + fragment : "");
  }
  function inline(value, source) {
    let result = "", offset = 0;
    for (const token of value.matchAll(/`([^`\n]+)`|\[([^\]\n]+)\]\(([^)\n]+)\)/g)) {
      result += esc(value.slice(offset, token.index));
      result += token[1] !== undefined ? `<code>${esc(token[1])}</code>`
        : `<a href="${esc(link(source, token[3]))}">${esc(token[2])}</a>`;
      offset = token.index + token[0].length;
    }
    return result + esc(value.slice(offset));
  }
  const pages = {};
  const idsByPage = {};
  for (const [source, output, lang] of sources) {
    const text = read(source).replace(/\r\n/g, "\n").trim();
    const title = text.match(/^# (.+)$/m)?.[1];
    if (!title) throw Error("Missing title: " + source);
    const ids = new Set(), headings = [], body = [];
    const lines = text.split("\n");
    let i = 0;
    const render = value => inline(value, source);
    const addId = id => { if (ids.has(id)) throw Error("Duplicate anchor: " + source + " " + id); ids.add(id); };
    while (i < lines.length) {
      const line = lines[i++];
      if (!line.trim()) continue;
      const anchor = line.match(/^<a id="([a-z0-9-]+)"><\/a>$/);
      if (anchor) {
        addId(anchor[1]);
        body.push(`<a id="${anchor[1]}"></a>`);
        continue;
      }
      const heading = line.match(/^(#{1,3}) (.+)$/);
      if (heading) {
        const level = heading[1].length;
        const slug = heading[2].toLowerCase().replace(/[^\p{L}\p{N}\s-]/gu, "").trim().replace(/\s+/g, "-") || "section";
        let id = slug;
        for (let n = 1; ids.has(id); n++) id = slug + "-" + n;
        addId(id);
        body.push(`<h${level} id="${esc(id)}">${render(heading[2])}</h${level}>`);
        if (level > 1) headings.push([id, heading[2], level]);
        continue;
      }
      if (/^```[\w-]*$/.test(line)) {
        const code = [];
        while (i < lines.length && lines[i] !== "```") code.push(lines[i++]);
        if (i === lines.length) throw Error("Unclosed code fence: " + source);
        i++;
        body.push(`<pre><code>${esc(code.join("\n"))}\n</code></pre>`);
      } else if (line.startsWith("|")) {
        const cells = row => row.trim().slice(1, -1).split("|").map(cell => cell.trim());
        const header = cells(line);
        if (i >= lines.length || !/^\|(?:\s*:?-+:?\s*\|)+$/.test(lines[i++])) throw Error("Invalid table: " + source);
        const rows = [];
        while (i < lines.length && lines[i].startsWith("|")) {
          const row = cells(lines[i++]);
          if (row.length !== header.length) throw Error("Table width: " + source);
          rows.push("<tr>" + row.map(cell => `<td>${render(cell)}</td>`).join("") + "</tr>");
        }
        body.push("<table><thead><tr>" + header.map(cell => `<th>${render(cell)}</th>`).join("") + "</tr></thead><tbody>" + rows.join("\n") + "</tbody></table>");
      } else if (line.startsWith("- ")) {
        const items = [line.slice(2)];
        while (i < lines.length && lines[i].startsWith("- ")) items.push(lines[i++].slice(2));
        body.push("<ul>" + items.map(item => `<li>${render(item)}</li>`).join("\n") + "</ul>");
      } else {
        if (/^(?:#|<|>|[*+] |\d+\. )/.test(line)) throw Error("Unsupported block: " + source + ": " + line);
        const para = [line];
        while (i < lines.length && lines[i].trim() && !/^(?:#|<|```|\||- )/.test(lines[i])) para.push(lines[i++]);
        body.push(`<p>${render(para.join(" "))}</p>`);
      }
    }
    const zh = lang === "zh-TW";
    const guide = sources[0][1].startsWith("cli") ? (zh ? "cli.zh-TW.html" : "cli.html") : (zh ? "webui.zh-TW.html" : "webui.html");
    const model = zh ? "supported-models.zh-TW.html" : "supported-models.html";
    const nav = [`      <a href="${output === guide ? model : guide}">${output === guide ? (zh ? "支援型號" : "Supported Models") : (zh ? "使用者指南" : "User Guide")}</a>`,
      ...headings.map(([id, label, level]) => `      <a href="#${esc(id)}"${level === 3 ? ' class="level-3"' : ""}>${esc(label)}</a>`)].join("\n");
    if (output === model) body.unshift(`<p>${zh ? "其他儲存庫文件連結為選用的線上參考；本頁內容可離線閱讀。" : "Additional repository links are optional online references; this page can be read offline."}</p>`);
    const page = template.replace(/\{\{(lang|title|contents|navigation|content)\}\}/g, (_, name) => ({
      lang, title: esc(title), contents: zh ? "章節導覽" : "Contents", navigation: nav, content: body.join("\n")
    })[name]);
    pages[output] = page;
    idsByPage[output] = ids;
  }
  for (const [name, page] of Object.entries(pages)) {
    for (const match of page.matchAll(/href="([^"]+)"/g)) {
      const href = match[1];
      if (/^https?:\/\//.test(href) || href === "help.css") continue;
      const [file, fragment] = href.split("#");
      const target = file || name;
      if (!(target in pages) || (fragment && !idsByPage[target].has(fragment))) throw Error("Broken Help link: " + name + " -> " + href);
    }
  }
  return pages;
}

const args = process.argv.slice(2);
const check = args.length === 1 && args[0] === "--check";
if (args.length && !check && !(args.length === 2 && args[0] === "--output-dir")) {
  throw Error("Usage: node scripts/generate_help.mjs [--check | --output-dir PATH]");
}
const read = path => readFileSync(resolve(ROOT, path), "utf8").replace(/\r\n/g, "\n");
const bundles = [
  ["webui", WEBUI_SOURCES, "src/electronicload_tool_webui/static/help"],
  ["cli", CLI_SOURCES, "src/electronicload_tool_cli/help"]
];
for (const [surface, sources, runtime] of bundles) {
  const assets = generatePages(sources, read, read("docs/help/template.html"));
  assets["help.css"] = read("docs/help/help.css");
  if (surface === "cli") assets["help.js"] = read("src/electronicload_tool_webui/static/help/help.js");
  const output = check ? resolve(ROOT, runtime) : resolve(args[1] ?? resolve(ROOT, ".tmp_tests/generated_help"), surface);
  if (!check) mkdirSync(output, { recursive: true });
  for (const [name, content] of Object.entries(assets)) {
    const target = resolve(output, name);
    if (check) {
      if (readFileSync(target, "utf8").replace(/\r\n/g, "\n") !== content) throw Error("Outdated Help asset: " + target);
    } else writeFileSync(target, content, "utf8");
  }
}
console.log(check ? "PASS: CLI and WebUI Help assets and local links are synchronized." : "Generated CLI and WebUI Help.");
