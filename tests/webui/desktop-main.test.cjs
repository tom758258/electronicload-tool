const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");
const fs = require("node:fs");
const path = require("node:path");
const { PassThrough } = require("node:stream");
const test = require("node:test");
const vm = require("node:vm");

const root = path.resolve(__dirname, "../..");
const mainPath = path.join(root, "desktop", "main.cjs");
const source = fs.readFileSync(mainPath, "utf8");
const cookieName = "electronicload-tool.webui.theme";
const readyUrl = "http://127.0.0.1:49321";
const flush = () => new Promise((resolve) => setImmediate(resolve));

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}

async function desktop(options = {}) {
  const windows = [];
  const errors = [];
  const warnings = [];
  const writes = [];
  const launches = [];
  const order = [];
  const children = [];
  const external = [];
  const trays = [];
  const cookies = new EventEmitter();
  let saved = options.preference;
  cookies.get = async (filter) => {
    assert.deepEqual({ ...filter }, { url: "http://127.0.0.1/", name: cookieName });
    if (options.cookieError) throw new Error("Cookie access failed");
    if (options.cookieRead) return options.cookieRead.promise;
    return saved === undefined ? [] : [{ value: saved }];
  };
  const app = new EventEmitter();
  app.isPackaged = options.packaged || false;
  app.whenReady = () => options.appReady || Promise.resolve();
  app.quit = () => {
    const event = { prevented: false, preventDefault() { this.prevented = true; } };
    app.emit("before-quit", event);
    if (!event.prevented) order.push("app.quit");
    return event;
  };
  const nativeTheme = { themeSource: "system" };
  class BrowserWindow extends EventEmitter {
    constructor(config) {
      super();
      const recovery = config.title.includes("cleanup incomplete");
      if (recovery ? options.recoveryWindowThrows : options.windowThrows) throw new Error("Window initialization failed");
      this.options = config;
      this.webContents = new EventEmitter();
      this.webContents.setWindowOpenHandler = (handler) => { this.popup = handler; };
      this.destroyed = false;
      this.shown = false;
      windows.push(this);
      order.push("window.create");
    }
    loadURL(url) {
      this.url = url;
      return options.load ? options.load.promise : Promise.resolve();
    }
    isDestroyed() { return this.destroyed; }
    isVisible() { return this.shown; }
    show() { this.shown = true; order.push("window.show"); }
    hide() { this.shown = false; }
    setMenu(menu) { this.menu = menu; }
    destroy() { this.destroyed = true; this.shown = false; this.emit("closed"); }
    close() {
      const event = { prevented: false, preventDefault() { this.prevented = true; } };
      this.emit("close", event);
      if (!event.prevented) {
        this.destroyed = true;
        this.emit("closed");
        app.emit("window-all-closed");
      }
      return event;
    }
  }
  function spawn(command, args, config) {
    launches.push({ command, args: [...args], config });
    if (options.spawnThrows) throw new Error("Spawn failed");
    const child = new EventEmitter();
    child.exitCode = null;
    child.signalCode = null;
    child.stdout = new PassThrough();
    child.stderr = new PassThrough();
    child.stdin = new EventEmitter();
    child.stdin.write = (text, callback) => {
      writes.push(text);
      order.push("shutdown.write");
      if (options.writeThrows) throw new Error("Pipe closed");
      queueMicrotask(() => {
        const error = options.writeError ? new Error("Pipe closed") : null;
        callback(error);
        if (error) child.stdin.emit("error", error);
      });
    };
    child.kill = () => assert.fail("Desktop must not kill the Host");
    children.push(child);
    return child;
  }
  const electron = {
    app, BrowserWindow, nativeTheme,
    Tray: class {
      constructor(icon) {
        if (options.trayThrows) throw new Error("Tray initialization failed");
        this.icon = icon; this.destroyed = false; trays.push(this);
      }
      setToolTip() {}
      setContextMenu(items) {
        if (options.trayMenuThrows) throw new Error("Tray menu failed");
        this.items = items;
      }
      destroy() { this.destroyed = true; }
    },
    Menu: { buildFromTemplate: items => items },
    shell: { openExternal(url) {
      external.push(url);
      return options.externalPromise || (options.externalError ? Promise.reject(new Error("Browser failed")) : Promise.resolve());
    } },
    dialog: {
      showErrorBox: (title, message) => errors.push({ title, message }),
      showMessageBox: (...args) => {
        warnings.push(args.at(-1));
        return options.messageBox ? options.messageBox(args.at(-1)) : Promise.resolve();
      },
    },
    screen: { getPrimaryDisplay: () => ({ workAreaSize: options.workArea || { width: 2560, height: 1440 } }) },
    session: options.sessionError ? {} : { defaultSession: { cookies } },
  };
  const context = vm.createContext({
    __dirname: options.dirname || path.dirname(mainPath), URL, Set,
    process: { stderr: new PassThrough(), execPath: options.execPath },
    require(name) {
      if (name === "electron") return electron;
      if (name === "node:child_process") return { spawn };
      if (name === "node:fs") return { existsSync: (file) => {
        if (options.packaged) assert.equal(file, path.join(path.dirname(options.execPath), "electronicload-tool-webui-host.exe"));
        return options.missing !== path.basename(file);
      } };
      return require(name);
    },
  });
  vm.runInContext(source, context, { filename: mainPath });
  await flush();
  return {
    app, nativeTheme, windows, errors, warnings, writes, launches, order, children, external, trays,
    event(payload) { children[0].stdout.write(JSON.stringify(payload) + "\n"); },
    line(text) { children[0].stdout.write(text); },
    theme(value, name = cookieName) { saved = value; cookies.emit("changed", {}, { name }); },
    exited(code = 0, signal = null) {
      children[0].exitCode = code;
      children[0].signalCode = signal;
      children[0].emit("exit", code, signal);
    },
    exit(code = 0, signal = null) {
      this.exited(code, signal);
      order.push("host.close");
      children[0].emit("close", code, signal);
    },
  };
}

async function ready(options) {
  const harness = await desktop(options);
  harness.event({ event: "ready", url: readyUrl });
  await flush();
  return harness;
}

test("Desktop metadata and lock match the Python distribution and source entry point", () => {
  const metadata = JSON.parse(fs.readFileSync(path.join(root, "desktop/package.json")));
  const lock = JSON.parse(fs.readFileSync(path.join(root, "desktop/package-lock.json")));
  const version = fs.readFileSync(path.join(root, "pyproject.toml"), "utf8").match(/^version = "([^"]+)"/m)[1];
  assert.equal(metadata.name, "electronicload-tool-desktop");
  assert.equal(metadata.productName, "Electronic Load Tool");
  assert.equal(metadata.version, version);
  assert.equal(metadata.main, "main.cjs");
  assert.equal(metadata.scripts.start, "electron .");
  assert.equal(metadata.scripts.check, "node --check main.cjs");
  assert.equal(metadata.scripts["dist:win"], "electron-builder --dir --win --x64");
  assert.deepEqual(metadata.build.files, ["main.cjs", "assets/electronicload-icon.ico"]);
  assert.equal(metadata.build.win.icon, "assets/electronicload-icon.ico");
  assert.equal(lock.name, metadata.name);
  assert.equal(lock.version, version);
  assert.equal(lock.packages[""].version, version);
  assert.deepEqual(lock.packages[""].devDependencies, metadata.devDependencies);
  assert.equal(lock.packages["node_modules/electron"].version, metadata.devDependencies.electron);
});

test("Windows build is manual, with downloadable bundle and Desktop ZIPs", () => {
  // Windows checkouts may use CRLF; normalize so line-based assertions
  // behave identically on every platform.
  const workflow = fs.readFileSync(path.join(root, ".github/workflows/build-windows.yml"), "utf8")
    .replace(/\r\n/g, "\n");
  assert.match(workflow, /^name: Build Windows$/m);
  assert.match(workflow, /^  workflow_dispatch:$/m);
  assert.doesNotMatch(workflow, /^  (pull_request|push):/m);
  assert.match(workflow, /build_mode:[\s\S]*?type: choice[\s\S]*?default: release[\s\S]*?- bundle[\s\S]*?- desktop[\s\S]*?- release\n[\s\S]*?- release-acceptance/);
  assert.match(workflow, /cancel-in-progress: false/);
  assert.match(workflow, /build_windows_bundle\.ps1/);
  assert.match(workflow, /build_desktop\.ps1/);
  assert.match(workflow, /electronicload-tool-\$mode-windows-x64\.zip/);
  assert.match(workflow, /retention-days: 30/);
  assert.match(workflow, /compression-level: 0/);
  assert.match(workflow, /release_tool\.py archive/);
  assert.match(workflow, /'smoke-archive'/);
  assert.doesNotMatch(workflow, /Expand-Archive|Compress-Archive/);
  assert.match(workflow, /verify-assets[\s\S]*?--report[\s\S]*?--commit/);
  const testsWorkflow = fs.readFileSync(path.join(root, ".github/workflows/tests.yml"), "utf8")
    .replace(/\r\n/g, "\n");
  const packaging = testsWorkflow.split("            packaging:\n")[1].split("\n\n")[0];
  assert.match(packaging, /^\s+- 'README\.md'$/m);
});

test("Host uses the repository venv, module, hidden process and separate pipes", async () => {
  const h = await desktop();
  assert.equal(h.launches.length, 1);
  assert.equal(h.launches[0].command, path.join(root, ".venv/Scripts/python.exe"));
  assert.deepEqual(h.launches[0].args, ["-m", "electronicload_tool_webui._desktop_host"]);
  assert.equal(h.launches[0].config.cwd, root);
  assert.equal(h.launches[0].config.windowsHide, true);
  assert.deepEqual([...h.launches[0].config.stdio], ["pipe", "pipe", "pipe"]);
  assert.equal(h.windows.length, 0);
  h.children[0].stderr.write(JSON.stringify({ event: "ready", url: readyUrl }) + "\n");
  await flush();
  assert.equal(h.windows.length, 0);
});

test("Packaged Host uses the executable directory without repository files", async () => {
  const directory = path.join(root, ".tmp_tests", "outside-source");
  const h = await ready({
    packaged: true,
    execPath: path.join(directory, "Electronic Load Tool.exe"),
    dirname: path.join(directory, "resources", "app.asar"),
  });
  assert.equal(h.launches[0].command, path.join(directory, "electronicload-tool-webui-host.exe"));
  assert.deepEqual(h.launches[0].args, []);
  assert.equal(h.launches[0].config.cwd, undefined);
  assert.equal(h.windows[0].shown, true);
  assert.equal(h.windows[0].options.icon, path.join(directory, "resources/app.asar/assets/electronicload-icon.ico"));
  h.windows[0].close();
  assert.deepEqual(h.writes, ['{"command":"shutdown"}\n']);
  h.exit();
  assert.equal(h.errors.length, 0);
  assert.ok(h.order.includes("app.quit"));
});

test("Missing packaged Host reports its path and exits before spawning", async () => {
  const execPath = path.join(root, ".tmp_tests", "Electronic Load Tool.exe");
  const h = await desktop({ packaged: true, execPath, missing: "electronicload-tool-webui-host.exe" });
  assert.equal(h.launches.length, 0);
  assert.equal(h.windows.length, 0);
  assert.equal(h.errors.length, 1);
  assert.ok(h.errors[0].message.includes(path.dirname(execPath)));
  assert.match(h.errors[0].message, /Desktop backend executable not found/);
  assert.ok(h.order.includes("app.quit"));
});

test("Only one complete JSONL ready creates a window using the supplied URL", async () => {
  const h = await desktop();
  h.line('not JSON\nnull\n[]\n{"event":"unknown"}\n');
  h.line('{"event":"ready","url":"http://127.0.0.1:51234');
  await flush();
  assert.equal(h.windows.length, 0);
  h.line('"}\r\n');
  h.event({ event: "ready", url: "http://127.0.0.1:51235" });
  await flush();
  assert.equal(h.windows.length, 1);
  assert.equal(h.windows[0].url, "http://127.0.0.1:51234/");
});

test("Invalid ready URLs fail without a window and request graceful cleanup", async (t) => {
  for (const url of [null, 123, "invalid", "https://127.0.0.1:49321", "http://localhost:49321", "http://example.com:49321", "http://[::1]:49321", "http://127.0.0.1", "http://127.0.0.1:0", "http://127.0.0.1:65536", "file:///tmp/index.html", "http://user:secret@127.0.0.1:49321", "http://127.0.0.1:49321/api/health", "http://127.0.0.1:49321/?x=1"]) {
    await t.test(String(url), async () => {
      const h = await desktop();
      h.event({ event: "ready", url });
      await flush();
      assert.equal(h.windows.length, 0);
      assert.equal(h.errors.length, 1);
      assert.match(h.errors[0].message, /invalid local URL/);
      assert.deepEqual(h.writes, ['{"command":"shutdown"}\n']);
      assert.ok(!h.order.includes("app.quit"));
    });
  }
});

test("Window uses Electronic Load title, icon and sandbox settings within the work area", async () => {
  const h = await ready({ workArea: { width: 1366, height: 768 } });
  const config = h.windows[0].options;
  assert.equal(config.title, "Electronic Load Tool");
  assert.equal(config.icon, path.join(root, "desktop/assets/electronicload-icon.ico"));
  assert.ok(fs.existsSync(config.icon));
  assert.equal(config.width, 1366);
  assert.equal(config.height, 768);
  assert.equal(config.show, false);
  assert.deepEqual({ ...config.webPreferences }, {
    nodeIntegration: false, contextIsolation: true, sandbox: true, webSecurity: true,
  });
  const large = await ready();
  assert.equal(large.windows[0].options.width, 1920);
  assert.equal(large.windows[0].options.height, 1080);
});

test("Window is shown only after page load and initial native theme synchronization", async () => {
  const load = deferred();
  const cookieRead = deferred();
  const h = await ready({ load, cookieRead });
  assert.equal(h.windows[0].shown, false);
  load.resolve();
  await flush();
  assert.equal(h.windows[0].shown, false);
  cookieRead.resolve([{ value: "dark" }]);
  await flush();
  assert.equal(h.nativeTheme.themeSource, "dark");
  assert.equal(h.windows[0].shown, true);
});

test("Navigation and redirects stay on the ready origin; every popup is denied", async () => {
  const h = await ready();
  const window = h.windows[0];
  for (const eventName of ["will-navigate", "will-redirect"]) {
    for (const [url, allowed] of [
      [readyUrl + "/static/index.html", true],
      ["http://127.0.0.1:49322/", false],
      ["https://127.0.0.1:49321/", false],
      ["http://example.com/", false],
      ["file:///tmp/index.html", false],
      ["javascript:alert(1)", false],
      ["invalid", false],
    ]) {
      let prevented = false;
      window.webContents.emit(eventName, { preventDefault() { prevented = true; } }, url);
      assert.equal(prevented, !allowed, `${eventName}: ${url}`);
    }
  }
  for (const url of [readyUrl, readyUrl + "/help/", "https://example.com/"]) {
    assert.equal(window.popup({ url }).action, "deny");
  }
});

test("Saved system, light, dark, missing and invalid cookies initialize native theme", async (t) => {
  for (const preference of ["system", "light", "dark", undefined, "invalid"]) {
    await t.test(String(preference), async () => {
      const h = await ready({ preference });
      assert.equal(h.nativeTheme.themeSource, ["light", "dark"].includes(preference) ? preference : "system");
      assert.equal(h.windows[0].shown, true);
    });
  }
});

test("Theme cookie changes synchronize native theme and ignore unrelated cookies", async () => {
  const h = await ready();
  for (const preference of ["light", "dark", "system"]) {
    h.theme(preference);
    await flush();
    assert.equal(h.nativeTheme.themeSource, preference);
  }
  h.theme("dark", "unrelated.theme");
  await flush();
  assert.equal(h.nativeTheme.themeSource, "system");
  h.theme("invalid");
  await flush();
  assert.equal(h.nativeTheme.themeSource, "system");
});

test("Cookie or session failures fall back to system without blocking startup", async () => {
  for (const options of [{ cookieError: true }, { sessionError: true }]) {
    const h = await ready(options);
    assert.equal(h.nativeTheme.themeSource, "system");
    assert.equal(h.windows[0].shown, true);
    assert.equal(h.errors.length, 0);
  }
});

test("Window close and app quit send one shutdown and wait for Host close", async () => {
  const h = await ready();
  assert.equal(h.windows[0].close().prevented, true);
  assert.equal(h.windows[0].close().prevented, true);
  assert.equal(h.app.quit().prevented, true);
  assert.deepEqual(h.writes, ['{"command":"shutdown"}\n']);
  assert.ok(!h.order.includes("app.quit"));
  assert.equal(h.windows[0].destroyed, false);
  await flush();
  h.exited();
  assert.equal(h.windows[0].close().prevented, true);
  assert.equal(h.app.quit().prevented, true);
  assert.equal(h.writes.length, 1);
  assert.ok(!h.order.includes("app.quit"));
  h.exit();
  assert.equal(h.errors.length, 0);
  assert.deepEqual(h.order.slice(-3), ["shutdown.write", "host.close", "app.quit"]);
});

test("App quit before ready requests cleanup without creating a window", async () => {
  const h = await desktop();
  assert.equal(h.app.quit().prevented, true);
  assert.equal(h.windows.length, 0);
  assert.deepEqual(h.writes, ['{"command":"shutdown"}\n']);
  h.event({ event: "ready", url: readyUrl });
  await flush();
  assert.equal(h.windows.length, 0);
  h.exit();
  assert.equal(h.errors.length, 0);

  const retry = await desktop();
  retry.app.quit();
  retry.event({ event: "ready", url: readyUrl });
  await flush();
  assert.equal(retry.windows.length, 0);
  retry.event({ event: "shutdown_incomplete", message: "Recovery required" });
  await flush();
  assert.equal(retry.windows.length, 1);
  assert.equal(retry.windows[0].shown, true);
  retry.windows[0].close();
  assert.equal(retry.writes.length, 2);
  retry.exit();
});

test("Incomplete cleanup warns, stays open and permits another formal shutdown", async () => {
  const h = await ready();
  h.windows[0].close();
  h.event({ event: "shutdown_incomplete", message: "Cleanup timed out" });
  assert.equal(h.warnings.length, 1);
  assert.equal(h.warnings[0].type, "warning");
  assert.equal(h.warnings[0].detail, "Cleanup timed out");
  assert.ok(!h.order.includes("app.quit"));
  assert.equal(h.windows[0].destroyed, false);
  h.windows[0].close();
  assert.equal(h.writes.length, 2);
  h.exit();
  assert.equal(h.errors.length, 0);
});

test("Exit after incomplete cleanup is reported as unexpected, even with code zero", async () => {
  const h = await ready();
  h.windows[0].close();
  h.event({ event: "shutdown_incomplete" });
  h.exit();
  assert.match(h.errors[0].message, /unexpectedly/);
});

test("Shutdown write callback and stream errors warn once and allow a retry", async () => {
  const options = { writeError: true };
  const h = await ready(options);
  h.windows[0].close();
  await flush();
  assert.equal(h.warnings.length, 1);
  assert.match(h.warnings[0].detail, /Could not request graceful shutdown: Pipe closed/);
  assert.ok(!h.order.includes("app.quit"));
  options.writeError = false;
  h.windows[0].close();
  assert.equal(h.writes.length, 2);
  h.exit();
  assert.equal(h.errors.length, 0);
});

test("Synchronous shutdown write failures warn and keep Desktop running", async () => {
  const h = await ready({ writeThrows: true });
  h.windows[0].close();
  assert.equal(h.warnings.length, 1);
  assert.ok(!h.order.includes("app.quit"));
});

test("Missing Python or Host source reports a startup error without a window", async () => {
  for (const missing of ["python.exe", "_desktop_host.py"]) {
    const h = await desktop({ missing });
    assert.equal(h.launches.length, 0);
    assert.equal(h.windows.length, 0);
    assert.equal(h.errors.length, 1);
    assert.equal(h.errors[0].title, "Electronic Load Tool");
    assert.ok(h.order.includes("app.quit"));
  }
});

test("Spawn failures show one error and quit without a window", async () => {
  const h = await desktop();
  h.children[0].emit("error", new Error("Access denied"));
  h.exit(-1);
  assert.equal(h.errors.length, 1);
  assert.match(h.errors[0].message, /Could not start.*Access denied/);
  assert.equal(h.windows.length, 0);
  const synchronous = await desktop({ spawnThrows: true });
  assert.equal(synchronous.errors.length, 1);
  assert.ok(synchronous.order.includes("app.quit"));
});

test("Host startup error event is displayed and process exit ends Desktop", async () => {
  const h = await desktop();
  h.event({ event: "error", message: "Missing dependency" });
  assert.match(h.errors[0].message, /Missing dependency/);
  assert.equal(h.windows.length, 0);
  h.exit(1);
  assert.equal(h.errors.length, 1);
  assert.ok(h.order.includes("app.quit"));
});

test("Unexpected Host exit or signal displays an error and ends Desktop", async () => {
  for (const [code, signal] of [[0, null], [1, null], [null, "SIGTERM"]]) {
    const h = await ready();
    h.exited(code, signal);
    assert.equal(h.windows[0].close().prevented, true);
    assert.equal(h.app.quit().prevented, true);
    assert.deepEqual(h.writes, []);
    assert.ok(!h.order.includes("app.quit"));
    h.exit(code, signal);
    assert.equal(h.errors.length, 1);
    assert.match(h.errors[0].message, /exited unexpectedly/);
    assert.ok(h.order.includes("app.quit"));
  }
});

test("Nonzero exit during requested shutdown is not considered successful", async () => {
  const h = await ready();
  h.windows[0].close();
  h.exit(1);
  assert.match(h.errors[0].message, /unexpectedly/);
});

test("Page load failure keeps the window hidden and requests graceful cleanup", async () => {
  const failedWindow = await ready({ windowThrows: true });
  assert.match(failedWindow.errors[0].message, /Window initialization failed/);
  assert.deepEqual(failedWindow.writes, ['{"command":"shutdown"}\n']);
  failedWindow.exit();

  for (const fault of ["constructor", "load"]) {
    const load = deferred();
    const open = deferred(), retry = deferred();
    const decisions = [open, retry];
    const failed = await ready({
      windowThrows: fault === "constructor",
      load: fault === "load" ? load : undefined,
      messageBox: () => decisions.shift().promise,
    });
    if (fault === "load") {
      load.reject(new Error("Load failed"));
      await flush();
    }
    failed.event({ event: "shutdown_incomplete", message: "TRACE recovery required" });
    await flush();
    assert.equal(failed.windows.some(window => window.shown), false);
    assert.deepEqual([...failed.warnings[0].buttons], ["Open existing WebUI", "Retry Quit", "Dismiss"]);
    assert.match(failed.warnings[0].detail, /http:\/\/127\.0\.0\.1:49321/);
    open.resolve({ response: 0 });
    await flush();
    assert.equal(failed.external.length, 1);
    assert.equal(new URL(failed.external[0]).origin, new URL(readyUrl).origin);
    assert.equal(failed.warnings.length, 2);
    retry.resolve({ response: 1 });
    await flush();
    assert.equal(failed.writes.length, 2);
    failed.exit();
    assert.ok(failed.order.includes("app.quit"));

    // A pending fallback dialog must not open a dead listener or retry
    // Quit after a terminal Host error, even while its pipes are still open.
    for (const response of [0, 1]) {
      const decision = deferred(), failedLoad = deferred();
      const terminal = await ready({
        windowThrows: fault === "constructor",
        load: fault === "load" ? failedLoad : undefined,
        messageBox: () => decision.promise,
      });
      if (fault === "load") {
        failedLoad.reject(new Error("Load failed"));
        await flush();
      }
      terminal.event({ event: "shutdown_incomplete", message: "Recovery pending" });
      await flush();
      assert.equal(terminal.warnings.length, 1);
      terminal.event({ event: "error", message: "Listener exited during shutdown" });
      terminal.event({ event: "shutdown_incomplete", message: "Stale recovery" });
      decision.resolve({ response });
      await flush();
      assert.deepEqual(terminal.external, []);
      assert.equal(terminal.warnings.length, 1);
      assert.equal(terminal.writes.length, 1);
      assert.match(terminal.errors[1].message, /Input OFF is not confirmed/);
      terminal.exit(1);
      assert.ok(terminal.order.includes("app.quit"));
    }

    for (const terminalEvent of [true, false]) {
      const failedLoad = deferred();
      const terminal = await ready({
        windowThrows: fault === "constructor",
        load: fault === "load" ? failedLoad : undefined,
      });
      if (fault === "load") {
        failedLoad.reject(new Error("Load failed"));
        await flush();
      }
      if (terminalEvent) {
        const error = { event: "error", message: "Server exited with incomplete cleanup." };
        terminal.event(error);
        terminal.event(error);
      }
      terminal.exit(1);
      assert.equal(terminal.errors.length, 2);
      assert.match(terminal.errors[1].message, /Input OFF is not confirmed/);
      assert.match(terminal.errors[1].message, terminalEvent ? /incomplete cleanup/ : /exit code 1/);
      assert.ok(terminal.order.includes("app.quit"));
    }
  }

  const pending = deferred();
  const quitting = await ready({ load: pending });
  quitting.app.quit();
  pending.resolve();
  await flush();
  assert.equal(quitting.windows[0].shown, false);
  quitting.event({ event: "shutdown_incomplete", message: "Recovery required" });
  await flush();
  assert.equal(quitting.windows[0].shown, true);
  quitting.windows[0].close();
  quitting.exit();

  const load = deferred();
  const h = await ready({ load });
  load.reject(new Error("Load failed"));
  await flush();
  assert.equal(h.windows[0].shown, false);
  assert.match(h.errors[0].message, /Could not load.*Load failed/);
  assert.deepEqual(h.writes, ['{"command":"shutdown"}\n']);
  assert.ok(!h.order.includes("app.quit"));
  h.exit();
});

test("Renderer crash uses the existing owned recovery and no new Host", async () => {
  const decision = deferred();
  const h = await ready({ messageBox: () => decision.promise });
  assert.equal(h.windows[0].shown, true);
  h.windows[0].webContents.emit("render-process-gone", {}, { reason: "crashed" });
  assert.equal(h.windows[0].shown, false);
  assert.match(h.errors[0].message, /renderer stopped/);
  assert.equal(h.writes.length, 1);
  h.event({ event: "shutdown_incomplete", message: "Recovery required" });
  await flush();
  assert.deepEqual([...h.warnings[0].buttons], ["Open existing WebUI", "Retry Quit", "Dismiss"]);
  assert.equal(h.trays.length, 1);
  decision.resolve({ response: h.warnings[0].cancelId });
  await flush();
  assert.equal(h.writes.length, 1); // Esc only dismisses.
  assert.equal(h.trays[0].destroyed, false);
  h.trays[0].items.find(item => item.label === "Retry Quit").click();
  assert.equal(h.writes.length, 2);
  assert.equal(h.launches.length, 1);
  h.exit();
  assert.equal(h.trays[0].destroyed, true);
});

test("Fallback rejection or Esc retains explicit tray controls", async () => {
  for (const withUrl of [true, false]) {
    const h = await desktop({ windowThrows: true, messageBox: opts =>
      Promise.resolve({ response: opts.cancelId }) });
    h.event({ event: "ready", url: withUrl ? readyUrl : "invalid" });
    await flush();
    h.event({ event: "shutdown_incomplete", message: "Recovery required" });
    await flush();
    assert.equal(h.writes.length, 1);
    assert.equal(h.trays.length, 1);
    assert.equal(h.trays[0].items.some(item => item.label === "Open existing WebUI"), withUrl);
    h.trays[0].items.find(item => item.label === "Retry Quit").click();
    assert.equal(h.writes.length, 2);
    h.exit();
    assert.equal(h.trays[0].destroyed, true);
  }
  const h = await ready({ windowThrows: true,
    messageBox: () => Promise.reject(new Error("Dialog unavailable")) });
  h.event({ event: "shutdown_incomplete", message: "Recovery required" });
  await flush();
  assert.match(h.errors[1].message, /Dialog unavailable/);
  assert.equal(h.trays[0].destroyed, false);
  h.trays[0].items.find(item => item.label === "Retry Quit").click();
  assert.equal(h.writes.length, 2);
  h.exit();
});

test("Tray failure leaves a native Recovery menu after Esc or dialog rejection", async () => {
  for (const trayFailure of ["trayThrows", "trayMenuThrows"]) {
    for (const windowThrows of [false, true]) {
      for (const reject of [false, true]) {
        const h = await ready({ [trayFailure]: true, windowThrows,
          messageBox: opts => reject ? Promise.reject(new Error("Dialog unavailable")) :
            Promise.resolve({ response: opts.cancelId }) });
        if (!windowThrows) {
          h.windows[0].webContents.emit("render-process-gone", {}, { reason: "crashed" });
        }
        h.event({ event: "shutdown_incomplete", message: "Monitor CSV close failed" });
        await flush();
        const recovery = h.windows.at(-1);
        assert.equal(recovery.shown, true);
        assert.equal(h.trays.every(tray => tray.destroyed), true);
        assert.equal(h.writes.length, 1);
        assert.match(h.warnings[0].detail, /Monitor CSV close failed/);
        const menu = recovery.menu[0].submenu;
        const retry = menu.find(item => item.label === "Retry Quit");
        const open = menu.find(item => item.label === "Open existing WebUI");
        assert.equal(recovery.close().prevented, true);
        await flush();
        assert.equal(h.writes.length, 1);
        open.click();
        await flush();
        assert.deepEqual(h.external, [readyUrl + "/"]);
        retry.click();
        retry.click();
        assert.equal(h.writes.length, 2);
        h.event({ event: "shutdown_incomplete", message: "Second cleanup warning" });
        await flush();
        assert.equal(h.windows.at(-1), recovery);
        assert.match(h.warnings.at(-1).detail, /Second cleanup warning/);
        h.event({ event: "error", message: "Listener exited" });
        await flush();
        assert.equal(recovery.destroyed, true);
        retry.click();
        open.click();
        assert.equal(h.writes.length, 2);
        assert.equal(h.external.length, 1);
        h.exit(1);
      }
    }
  }
});

test("Tray retry preserves a newer incomplete result while the old dialog is pending", async () => {
  for (const response of [0, 1, 2]) {
    const first = deferred(), next = deferred();
    const choices = [first, next];
    const h = await ready({ windowThrows: true, messageBox: () => choices.shift().promise });
    h.event({ event: "shutdown_incomplete", message: "Initial timeout" });
    await flush();
    const retry = h.trays[0].items.find(item => item.label === "Retry Quit");
    retry.click();
    h.event({ event: "shutdown_incomplete", message: "Monitor CSV close failed" });
    await flush();
    retry.click(); // The newer result has not been presented yet.
    assert.equal(h.writes.length, 2);
    first.resolve({ response });
    await flush();
    assert.equal(h.warnings.length, 2);
    assert.match(h.warnings[1].detail, /Monitor CSV close failed/);
    assert.deepEqual(h.external, []);
    assert.equal(h.writes.length, 2); // No stale Open or Retry.
    next.resolve({ response: h.warnings[1].cancelId });
    await flush();
    retry.click();
    assert.equal(h.writes.length, 3);
    h.exit();
    assert.equal(h.trays[0].destroyed, true);
  }

  const decision = deferred();
  const terminal = await ready({ windowThrows: true, messageBox: () => decision.promise });
  terminal.event({ event: "shutdown_incomplete", message: "First warning" });
  await flush();
  terminal.trays[0].items.find(item => item.label === "Retry Quit").click();
  terminal.event({ event: "shutdown_incomplete", message: "Second warning" });
  terminal.event({ event: "error", message: "Listener exited" });
  decision.resolve({ response: 1 });
  await flush();
  assert.equal(terminal.warnings.length, 1);
  assert.equal(terminal.writes.length, 2);
  assert.equal(terminal.trays[0].destroyed, true);
  assert.match(terminal.errors.at(-1).message, /Second warning/);
  terminal.exit(1);

  const exited = await ready({ windowThrows: true });
  exited.exited(1);
  exited.event({ event: "shutdown_incomplete", message: "Late cleanup fault" });
  exited.exit(1);
  assert.match(exited.errors.at(-1).message, /Late cleanup fault/);
});

test("An ordinary incomplete Quit survives renderer loss without an automatic retry", async () => {
  for (const dismissed of [false, true]) {
    const ordinary = deferred(), fallback = deferred();
    const choices = [ordinary, fallback];
    const h = await ready({ messageBox: () => choices.shift().promise });
    h.windows[0].close();
    h.event({ event: "shutdown_incomplete", message: "Monitor CSV close failed" });
    await flush();
    if (dismissed) {
      ordinary.resolve({ response: 0 });
      await flush();
    }
    h.windows[0].webContents.emit("render-process-gone", {}, { reason: "crashed" });
    await flush();
    assert.equal(h.writes.length, 1);
    assert.equal(h.trays.length, 1);
    assert.match(h.warnings[1].detail, /Monitor CSV close failed/);
    if (!dismissed) ordinary.reject(new Error("Window lost"));
    fallback.resolve({ response: h.warnings[1].cancelId });
    await flush();
    assert.equal(h.writes.length, 1);
    h.trays[0].items.find(item => item.label === "Retry Quit").click();
    assert.equal(h.writes.length, 2);
    h.exit();
  }
});

test("Pending recovery Shell operation does not block a newer warning or explicit Quit", async () => {
  for (const reject of [false, true]) {
    const first = deferred(), second = deferred(), external = deferred();
    const choices = [first, second];
    const h = await ready({ windowThrows: true, externalPromise: external.promise,
      messageBox: () => choices.shift().promise });
    h.event({ event: "shutdown_incomplete", message: "Initial timeout" });
    await flush();
    first.resolve({ response: 0 });
    await flush();
    assert.equal(h.external.length, 1);
    const retry = h.trays[0].items.find(item => item.label === "Retry Quit");
    retry.click();
    h.event({ event: "shutdown_incomplete", message: "Monitor CSV close failed" });
    await flush();
    assert.equal(h.warnings.length, 2);
    assert.match(h.warnings[1].detail, /Monitor CSV close failed/);
    second.resolve({ response: h.warnings[1].cancelId });
    await flush();
    h.app.quit();
    assert.equal(h.writes.length, 3);
    if (reject) external.reject(new Error("Browser failed"));
    else external.resolve();
    await flush();
    assert.equal(h.warnings.length, 2);
    assert.equal(h.errors.some(error => error.message.includes("manually")), false);
    h.exit();
  }
});

test("Terminal Host loss retains an already presented cleanup warning", async () => {
  for (const windowThrows of [false, true]) {
    const h = await ready({ windowThrows, messageBox: opts => Promise.resolve({ response: opts.cancelId }) });
    if (!windowThrows) h.windows[0].close();
    h.event({ event: "shutdown_incomplete", message: "Monitor CSV close failed" });
    await flush();
    h.event({ event: "error", message: "Listener exited" });
    await flush();
    assert.match(h.errors.at(-1).message, /Monitor CSV close failed/);
    assert.equal(h.writes.length, 1);
    h.exit(1);
  }
});

test("Renderer loss and a late initial load rejection request only one automatic Quit", async () => {
  for (const late of [false, true]) {
    const load = deferred(), decision = deferred();
    const h = await ready({ load, messageBox: () => decision.promise });
    h.windows[0].webContents.emit("render-process-gone", {}, { reason: "crashed" });
    assert.equal(h.writes.length, 1);
    if (late) h.event({ event: "shutdown_incomplete", message: "Recovery required" });
    load.reject(new Error("Renderer load failed"));
    await flush();
    if (!late) h.event({ event: "shutdown_incomplete", message: "Recovery required" });
    await flush();
    assert.equal(h.errors.length, 1);
    assert.equal(h.writes.length, 1);
    decision.resolve({ response: h.warnings[0].cancelId });
    await flush();
    assert.equal(h.writes.length, 1);
    h.trays[0].items.find(item => item.label === "Retry Quit").click();
    assert.equal(h.writes.length, 2);
    h.exit();
  }
});

test("An ordinary incomplete warning dialog failure reports the original fault", async () => {
  const h = await ready({ messageBox: () => Promise.reject(new Error("Dialog unavailable")) });
  h.windows[0].close();
  h.event({ event: "shutdown_incomplete", message: "Monitor CSV close failed" });
  await flush();
  assert.match(h.errors[0].message, /Monitor CSV close failed/);
  assert.match(h.errors[0].message, /Dialog unavailable/);
  assert.match(h.errors[0].message, /Input OFF is not confirmed/);
  assert.equal(h.windows[0].shown, true);
  assert.equal(h.trays.length, 0);
  assert.equal(h.writes.length, 1);
  h.windows[0].close();
  assert.equal(h.writes.length, 2);
  h.exit();
});

test("Delayed recovery browser failure cannot point to an exited Host", async () => {
  for (const terminal of [false, true]) {
    const decision = deferred(), external = deferred(), next = deferred();
    const choices = [decision, next];
    const h = await ready({ windowThrows: true, externalPromise: external.promise,
      messageBox: () => choices.shift().promise });
    h.event({ event: "shutdown_incomplete", message: "Recovery required" });
    await flush();
    decision.resolve({ response: 0 });
    await flush();
    assert.equal(h.external.length, 1);
    if (terminal) {
      h.event({ event: "error", message: "Listener exited" });
      await flush();
      assert.equal(h.trays[0].destroyed, true);
    }
    external.reject(new Error("Browser failed"));
    await flush();
    assert.equal(h.errors.some(error => error.message.includes("manually")), !terminal);
    assert.equal(h.warnings.length, terminal ? 1 : 2);
    if (!terminal) {
      next.resolve({ response: h.warnings[1].cancelId });
      await flush();
    }
    assert.equal(h.writes.length, 1);
    h.exit(1);
  }
});

test("Only same-origin bundled Help opens externally with the current theme", async () => {
  const h = await ready({ preference: "dark" });
  const popup = h.windows[0].popup;
  for (const page of ["webui.html", "webui.zh-TW.html", "supported-models.html", "supported-models.zh-TW.html"]) {
    assert.equal(popup({ url: `${readyUrl}/static/help/${page}?theme=light&untrusted=value#section` }).action, "deny");
    assert.equal(h.external.at(-1), `${readyUrl}/static/help/${page}?theme=dark#section`);
  }
  const opened = h.external.length;
  for (const url of [
    `${readyUrl}/`, `${readyUrl}/static/help/cli.html`, `${readyUrl}/static/help/help.css`,
    `${readyUrl}/static/help/webui.html/extra`, `${readyUrl}/static/help/webui.html.evil`,
    `${readyUrl}/static/help/%77ebui.html`, `${readyUrl}/static/help/WEBUI.html`,
    `${readyUrl}/static/help/../../api/health`, `${readyUrl}/api/health`,
    "http://127.0.0.1:49322/static/help/webui.html", "http://localhost:49321/static/help/webui.html",
    "https://127.0.0.1:49321/static/help/webui.html", "https://example.com/static/help/webui.html",
    "http://user:secret@127.0.0.1:49321/static/help/webui.html", "file:///tmp/webui.html",
    "javascript:alert(1)", "invalid",
  ]) {
    assert.equal(popup({ url }).action, "deny");
  }
  assert.equal(h.external.length, opened);
  await flush();
  assert.equal(h.errors.length, 0);
});

test("Help browser failure reports an error while Desktop remains available", async () => {
  const h = await ready({ externalError: true });
  assert.equal(h.windows[0].popup({ url: `${readyUrl}/static/help/webui.html` }).action, "deny");
  await flush();
  assert.equal(h.errors.length, 1);
  assert.match(h.errors[0].message, /Help/);
  assert.equal(h.windows[0].destroyed, false);
  assert.equal(h.writes.length, 0);
});
