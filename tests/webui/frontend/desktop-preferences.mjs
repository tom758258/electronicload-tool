import assert from "node:assert/strict";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

export async function verifyDesktopPreferences(tempDir) {
  const { getSetting, setSetting } = await import(pathToFileURL(join(tempDir, "preferences.js")).href);
  const oldDocument = Object.getOwnPropertyDescriptor(globalThis, "document");
  const oldNavigator = Object.getOwnPropertyDescriptor(globalThis, "navigator");
  const oldStorage = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  const cookies = new Map();
  let originStorage = new Map();
  const document = {};
  Object.defineProperty(document, "cookie", {
    get: () => [...cookies].map(([key, value]) => key + "=" + value).join("; "),
    set: line => {
      assert.match(line, /; Path=\/; Max-Age=31536000; SameSite=Strict$/);
      const [key, value] = line.split(";")[0].split("=");
      cookies.set(key, value);
    },
  });
  try {
    Object.defineProperty(globalThis, "document", { configurable: true, value: document });
    Object.defineProperty(globalThis, "navigator", { configurable: true, value: { userAgent: "Chrome Electron/43.3.0" } });
    Object.defineProperty(globalThis, "localStorage", { configurable: true, value: {
      getItem: key => originStorage.get(key) ?? null,
      setItem: (key, value) => originStorage.set(key, value),
    } });
    assert.equal(getSetting("eload-theme", "system"), "system");
    setSetting("eload-theme", "dark");
    setSetting("eload-locale", "zh-TW");
    originStorage = new Map(); // New dynamic port; same Electron profile.
    assert.equal(getSetting("eload-theme", "system"), "dark");
    assert.equal(getSetting("eload-locale", "en"), "zh-TW");
    globalThis.navigator.userAgent = "Chrome";
    assert.equal(getSetting("eload-theme", "system"), "system");
    setSetting("eload-theme", "light");
    assert.equal(getSetting("eload-theme", "system"), "light");
    assert.equal(cookies.get("electronicload-tool.webui.theme"), "dark");
  } finally {
    for (const [key, descriptor] of [["document", oldDocument], ["navigator", oldNavigator], ["localStorage", oldStorage]]) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor);
      else delete globalThis[key];
    }
  }
}
