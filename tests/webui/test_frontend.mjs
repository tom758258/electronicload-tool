import { execFileSync } from "node:child_process";
import { copyFileSync, mkdirSync, mkdtempSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { verifyDesktopPreferences } from "./frontend/desktop-preferences.mjs";
import { verifyWorkbench } from "./frontend/workbench.mjs";
import { verifyDynamic } from "./frontend/dynamic.mjs";
import { verifyJobsAndEditors } from "./frontend/jobs-editors.mjs";
import { verifySequenceWorkflows } from "./frontend/sequence-workflows.mjs";

execFileSync(process.execPath, [fileURLToPath(new URL("../../scripts/generate_help.mjs", import.meta.url)), "--check"], { stdio: "inherit" });
mkdirSync(".tmp_tests", { recursive: true });
const tempDir = mkdtempSync(join(process.cwd(), ".tmp_tests", "webui-js-"));
try {
  // Keep the installed browser modules unchanged. Give their temporary copies
  // an explicit ES-module package boundary, including on older Node runners.
  const source = new URL("../../src/electronicload_tool_webui/static/", import.meta.url);
  for (const file of readdirSync(source).filter(name => name.endsWith(".js"))) {
    copyFileSync(new URL(file, source), join(tempDir, file));
  }
  writeFileSync(join(tempDir, "package.json"), '{"type":"module"}');

  await verifyDesktopPreferences(tempDir);
  console.log("PASS: Desktop preferences");
  await verifyWorkbench(tempDir);
  console.log("PASS: Workbench");
  await verifyDynamic(tempDir);
  console.log("PASS: Dynamic controls");
  await verifyJobsAndEditors(tempDir);
  console.log("PASS: Job SSE, TRACE and Protection");
  await verifySequenceWorkflows(tempDir);
  console.log("PASS: Sequence and Workflows");
} finally {
  rmSync(tempDir, { recursive: true, force: true });
}
