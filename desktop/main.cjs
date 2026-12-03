const { spawn } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const readline = require("node:readline");

const { app, BrowserWindow, dialog, Menu, nativeTheme, screen, session, shell, Tray } = require("electron");

const SHUTDOWN_COMMAND = `${JSON.stringify({ command: "shutdown" })}\n`;
const THEME_COOKIE_NAME = "electronicload-tool.webui.theme";
const LOCALE_COOKIE_NAME = "electronicload-tool.webui.locale";
const THEME_COOKIE_URL = "http://127.0.0.1/";
const THEME_PREFERENCES = new Set(["system", "light", "dark"]);

let backendProcess = null;
let mainWindow = null;
let allowedOrigin = null;
let initialThemeSync = Promise.resolve();
let backendReady = false;
let backendUrl = null;
let windowLoaded = false;
let shutdownPending = false;
let allowAppExit = false;
let fatalErrorShown = false;
let backendErrorShown = false;
let recoveryTray = null;
let recoveryDialogOpen = false;
let pendingRecoveryMessage = null;
let incompleteMessage = null;
let recoveryRevision = 0;

function backendIsRunning() {
  return (
    backendProcess !== null &&
    backendProcess.exitCode === null &&
    backendProcess.signalCode === null
  );
}

const fatalMessages = new Set();

function showFatalError(message) {
  if (fatalMessages.has(message)) return;
  fatalMessages.add(message);
  fatalErrorShown = true;
  dialog.showErrorBox("Electronic Load Tool", message);
}

async function showShutdownIncomplete(message) {
  incompleteMessage = message || "Backend cleanup is still running.";
  recoveryRevision++;
  if (fatalErrorShown) {
    void showFatalRecoveryOptions(message);
    return;
  }
  const options = {
    type: "warning",
    title: "Electronic Load Tool",
    message: "Cleanup is not complete.",
    detail: message || "Close the window again later to retry graceful shutdown.",
  };
  try {
    if (mainWindow && !mainWindow.isDestroyed()) {
      await dialog.showMessageBox(mainWindow, options);
    } else {
      await dialog.showMessageBox(options);
    }
  } catch (error) {
    // A lost window already uses the fallback controls.
    if (fatalErrorShown || backendErrorShown || allowAppExit) return;
    // The failed warning must not hide a consumed cleanup fault.
    dialog.showErrorBox("Electronic Load Tool",
      `Cleanup warning: ${options.detail} Could not display the warning dialog: ${error.message}. Instrument Input OFF is not confirmed.`);
  }
}

// Only a still-owned, reachable Host may offer recovery controls.
function canRecover() {
  return backendIsRunning() && !backendErrorShown && !shutdownPending && !allowAppExit;
}

function disposeRecoveryTray() {
  if (recoveryTray) {
    recoveryTray.destroy();
    recoveryTray = null;
  }
}

async function openRecoveryUrl(url) {
  if (!canRecover()) return;
  const revision = recoveryRevision;
  try {
    await shell.openExternal(url);
  } catch (error) {
    // The Host may have exited while the OS was opening the browser.
    if (canRecover() && revision === recoveryRevision) {
      dialog.showErrorBox("Electronic Load Tool", `Open ${url} manually: ${error.message}`);
    }
  }
}

// Only create a tray when the window cannot offer Recovery. This keeps
// explicit controls available even if the dialog is dismissed or fails.
function ensureRecoveryTray(url) {
  if (recoveryTray || !canRecover()) return;
  let tray;
  try {
    tray = new Tray(path.join(__dirname, "assets", "electronicload-icon.ico"));
    const items = [];
    if (url) items.push({ label: "Open existing WebUI", click: () => void openRecoveryUrl(url) });
    items.push({ label: "Retry Quit", click: () => {
      // Do not consume another drain result before the queued one is shown.
      if (canRecover() && pendingRecoveryMessage === null) requestDesktopExit();
    } });
    tray.setToolTip("Electronic Load Tool — cleanup incomplete");
    tray.setContextMenu(Menu.buildFromTemplate(items));
    recoveryTray = tray;
  } catch (error) {
    if (tray) tray.destroy();
    dialog.showErrorBox("Electronic Load Tool",
      `Recovery tray unavailable: ${error.message}. Instrument Input OFF is not confirmed.`);
  }
}

// A failed window cannot offer Recovery. Offer the existing owned URL
// and an explicit Quit retry, never a new server or hardware session.
async function showFatalRecoveryOptions(message) {
  if (!canRecover()) {
    // A child can exit before its final stdout lines have drained.
    // Carry an undelivered warning into the terminal report in that case.
    if (!backendErrorShown && !allowAppExit) {
      pendingRecoveryMessage = message || "Backend cleanup is still running.";
    }
    return;
  }
  if (recoveryDialogOpen) {
    // A tray retry can finish while the previous warning is still open.
    // Preserve the new result and invalidate the older dialog's actions.
    pendingRecoveryMessage = message || "Backend cleanup is still running.";
    return;
  }
  const url = backendReady ? backendUrl.href : null;
  ensureRecoveryTray(url);
  const retryId = url ? 1 : 0;
  const options = {
    type: "warning",
    title: "Electronic Load Tool",
    message: "Cleanup is not complete; the Desktop window is unavailable.",
    detail: (message || "Backend cleanup is still running.") +
      " Instrument Input OFF is not confirmed; independently make the DUT safe if needed." +
      (url ? ` Existing WebUI: ${url}` : "") +
      (recoveryTray ? " Recovery controls remain in the notification area." : ""),
    buttons: url ? ["Open existing WebUI", "Retry Quit", "Dismiss"] : ["Retry Quit", "Dismiss"],
    defaultId: url ? 0 : 1,
    cancelId: url ? 2 : 1,
    noLink: true,
  };
  let retry = false;
  const revision = recoveryRevision;
  recoveryDialogOpen = true;
  try {
    const result = await dialog.showMessageBox(options);
    if (!canRecover() || !result || pendingRecoveryMessage !== null) return;
    if (url && result.response === 0) {
      // Release the dialog slot before waiting for the OS. A newer warning
      // or explicit Retry must not be blocked by an outstanding Shell call.
      void openRecoveryUrl(url).then(() => {
        if (canRecover() && !recoveryDialogOpen && pendingRecoveryMessage === null &&
            revision === recoveryRevision) void showFatalRecoveryOptions(message);
      });
    } else if (result.response === retryId) {
      // Esc / cancelId only dismisses the dialog; it must not send Quit.
      retry = true;
    }
  } catch (error) {
    if (canRecover()) {
      dialog.showErrorBox("Electronic Load Tool", options.detail + " " + error.message);
    }
  } finally {
    recoveryDialogOpen = false;
    if (canRecover()) {
      const pending = pendingRecoveryMessage;
      pendingRecoveryMessage = null;
      if (pending !== null) void showFatalRecoveryOptions(pending);
      else if (retry) requestDesktopExit();
    }
  }
}

function requestBackendShutdown() {
  if (!backendIsRunning() || backendErrorShown || shutdownPending) {
    return;
  }

  shutdownPending = true;
  recoveryRevision++;
  try {
    backendProcess.stdin.write(SHUTDOWN_COMMAND, handleShutdownWriteError);
  } catch (error) {
    handleShutdownWriteError(error);
  }
}

function handleShutdownWriteError(error) {
  if (!error || !shutdownPending || backendErrorShown) {
    return;
  }
  shutdownPending = false;
  void showShutdownIncomplete(`Could not request graceful shutdown: ${error.message}`);
  showReadyWindow();
}

function requestDesktopExit() {
  // The child is still owned until close, even after exitCode is set.
  // Do not bypass terminal-result handling while its pipes are draining.
  if (backendProcess === null) {
    allowAppExit = true;
    app.quit();
    return;
  }
  if (pendingRecoveryMessage === null) requestBackendShutdown();
}

function handleElectronFatalError(message) {
  // Renderer loss and loadURL rejection can report the same failed window
  // on opposite sides of a recoverable Quit. Only the first initiates it.
  if (fatalErrorShown || backendErrorShown || allowAppExit) return;
  showFatalError(message);
  if (backendProcess !== null) {
    // A previous incomplete Quit has already consumed one drain attempt.
    // Losing the window changes the presentation, not the user's decision.
    if (!shutdownPending && incompleteMessage !== null) {
      void showFatalRecoveryOptions(incompleteMessage);
    } else {
      requestBackendShutdown();
    }
    return;
  }
  allowAppExit = true;
  app.quit();
}

function parseReadyUrl(value) {
  if (typeof value !== "string" || !/^http:\/\/127\.0\.0\.1:[1-9]\d{0,4}\/?$/.test(value)) {
    return null;
  }
  try {
    const readyUrl = new URL(value);
    if (
      readyUrl.protocol !== "http:" ||
      readyUrl.hostname !== "127.0.0.1" ||
      readyUrl.port === "" ||
      Number(readyUrl.port) < 1 ||
      readyUrl.username !== "" ||
      readyUrl.password !== ""
    ) {
      return null;
    }
    return readyUrl;
  } catch {
    return null;
  }
}

function navigationIsAllowed(targetUrl) {
  try {
    return new URL(targetUrl).origin === allowedOrigin;
  } catch {
    return false;
  }
}

function applyNativeThemePreference(preference) {
  try {
    nativeTheme.themeSource = THEME_PREFERENCES.has(preference) ? preference : "system";
  } catch {
    try {
      nativeTheme.themeSource = "system";
    } catch {
      // Keep Electron's current theme when native synchronization is unavailable.
    }
  }
}

async function syncNativeThemePreference(cookies) {
  let preference = "system";
  try {
    const savedCookies = await cookies.get({
      url: THEME_COOKIE_URL,
      name: THEME_COOKIE_NAME,
    });
    preference = savedCookies[0]?.value;
  } catch {
    // Native theme synchronization must not prevent Desktop startup.
  }
  applyNativeThemePreference(preference);
}

function initializeNativeThemeSynchronization() {
  try {
    const cookies = session.defaultSession.cookies;
    cookies.on("changed", (_event, cookie) => {
      if (cookie.name === THEME_COOKIE_NAME) void syncNativeThemePreference(cookies);
      if ([THEME_COOKIE_NAME, LOCALE_COOKIE_NAME].includes(cookie.name)) {
        void cookies.flushStore?.()?.catch(() => {});
      }
    });
    initialThemeSync = syncNativeThemePreference(cookies);
  } catch {
    applyNativeThemePreference("system");
  }
}

// Readiness and page loading may finish while Quit is pending. Only an
// unsuccessful shutdown may make the ready window available again.
function showReadyWindow() {
  if (!backendReady || !backendIsRunning() || shutdownPending || allowAppExit || fatalErrorShown || backendErrorShown) {
    return;
  }
  if (mainWindow && !mainWindow.isDestroyed()) {
    if (windowLoaded && !mainWindow.isVisible()) mainWindow.show();
    return;
  }
  void createMainWindow(backendUrl).catch((error) => {
    handleElectronFatalError(`Could not initialize the Desktop WebUI: ${error.message}`);
  });
}

async function createMainWindow(readyUrl) {
  const { width: workWidth, height: workHeight } =
    screen.getPrimaryDisplay().workAreaSize;
  const window = new BrowserWindow({
    width: Math.min(1920, workWidth),
    height: Math.min(1080, workHeight),
    show: false,
    title: "Electronic Load Tool",
    icon: path.join(__dirname, "assets", "electronicload-icon.ico"),
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
      webSecurity: true,
    },
  });
  mainWindow = window;
  windowLoaded = false;

  const guardNavigation = (event, targetUrl) => {
    if (!navigationIsAllowed(targetUrl)) {
      event.preventDefault();
    }
  };
  window.webContents.on("will-navigate", guardNavigation);
  window.webContents.on("will-redirect", guardNavigation);
  window.webContents.on("render-process-gone", (_event, details) => {
    if (mainWindow !== window || window.isDestroyed() || allowAppExit || backendErrorShown || fatalErrorShown) return;
    windowLoaded = false;
    window.hide();
    handleElectronFatalError(`The Desktop renderer stopped (${details.reason}).`);
  });
  window.webContents.setWindowOpenHandler(({ url }) => {
    try {
      const target = new URL(url);
      const helpPages = new Set([
        "/static/help/webui.html", "/static/help/webui.zh-TW.html",
        "/static/help/supported-models.html", "/static/help/supported-models.zh-TW.html",
      ]);
      if (target.origin === allowedOrigin && !target.username && !target.password &&
          helpPages.has(target.pathname)) {
        const preference = THEME_PREFERENCES.has(nativeTheme.themeSource)
          ? nativeTheme.themeSource : "system";
        target.search = "";
        target.searchParams.set("theme", preference);
        void shell.openExternal(target.href).catch((error) => {
          dialog.showErrorBox("Electronic Load Tool", `Could not open Help: ${error.message}`);
        });
      }
    } catch {
      // Only validated same-origin Help pages may open in the system browser.
    }
    return { action: "deny" };
  });

  window.on("close", (event) => {
    if (allowAppExit || backendProcess === null) {
      return;
    }
    event.preventDefault();
    requestDesktopExit();
  });
  window.on("closed", () => {
    if (mainWindow === window) {
      mainWindow = null;
      windowLoaded = false;
    }
  });

  try {
    await window.loadURL(readyUrl.href);
    await initialThemeSync;
    if (mainWindow === window && !window.isDestroyed()) {
      windowLoaded = true;
      showReadyWindow();
    }
  } catch (error) {
    handleElectronFatalError(`Could not load the Desktop WebUI: ${error.message}`);
  }
}

function handleBackendEvent(event) {
  if (!event || typeof event !== "object" || Array.isArray(event)) {
    return;
  }

  if (event.event === "ready" && !backendReady && !backendErrorShown) {
    const readyUrl = parseReadyUrl(event.url);
    if (!readyUrl) {
      handleElectronFatalError("The Desktop backend returned an invalid local URL.");
      return;
    }
    backendReady = true;
    backendUrl = readyUrl;
    allowedOrigin = readyUrl.origin;
    showReadyWindow();
    return;
  }

  if (event.event === "shutdown_incomplete" && !backendErrorShown) {
    shutdownPending = false;
    void showShutdownIncomplete(
      typeof event.message === "string" ? event.message : "Backend cleanup is still running."
    );
    showReadyWindow();
    return;
  }

  if (event.event === "error") {
    const message = typeof event.message === "string" ? event.message : "Unknown backend error.";
    const safety = backendReady
      ? " Instrument Input OFF is not confirmed; independently make the DUT safe if needed." : "";
    const warning = pendingRecoveryMessage ?? incompleteMessage;
    const pending = warning === null || message.includes(warning) ? "" : ` Earlier cleanup warning: ${warning}`;
    pendingRecoveryMessage = null;
    incompleteMessage = null;
    backendErrorShown = true;
    disposeRecoveryTray();
    showFatalError(`The Desktop backend could not continue: ${message}${pending}${safety}`);
  }
}

function backendCommand() {
  if (app.isPackaged) {
    return {
      command: path.join(path.dirname(process.execPath), "electronicload-tool-webui-host.exe"),
      args: [],
    };
  }
  const repositoryRoot = path.resolve(__dirname, "..");

  const hostSource = path.join(
    repositoryRoot,
    "src",
    "electronicload_tool_webui",
    "_desktop_host.py"
  );
  if (!fs.existsSync(hostSource)) {
    throw new Error(`Desktop WebUI host not found: ${hostSource}`);
  }
  return {
    command: path.join(repositoryRoot, ".venv", "Scripts", "python.exe"),
    args: ["-m", "electronicload_tool_webui._desktop_host"],
    cwd: repositoryRoot,
  };
}

function startBackend() {
  let launch;
  try {
    launch = backendCommand();
    if (!fs.existsSync(launch.command)) {
      throw new Error(`Desktop backend executable not found: ${launch.command}`);
    }
  } catch (error) {
    showFatalError(error.message);
    allowAppExit = true;
    app.quit();
    return;
  }

  const options = {
    windowsHide: true,
    stdio: ["pipe", "pipe", "pipe"],
  };
  if (launch.cwd) {
    options.cwd = launch.cwd;
  }

  const child = spawn(launch.command, launch.args, options);
  backendProcess = child;
  child.stderr.pipe(process.stderr);
  child.stdin.on("error", handleShutdownWriteError);

  const lines = readline.createInterface({
    input: child.stdout,
    crlfDelay: Infinity,
  });
  lines.on("line", (line) => {
    try {
      handleBackendEvent(JSON.parse(line));
    } catch {
      // The private host contract reserves stdout for JSONL lifecycle events.
    }
  });

  let spawnFailed = false;
  child.once("error", (error) => {
    spawnFailed = true;
    if (backendProcess === child) {
      backendProcess = null;
    }
    showFatalError(`Could not start the Desktop backend: ${error.message}`);
    allowAppExit = true;
    app.quit();
  });
  child.once("close", (code, signal) => {
    if (spawnFailed) {
      return;
    }
    const gracefulExit = shutdownPending && code === 0;
    if (backendProcess === child) {
      backendProcess = null;
    }
    shutdownPending = false;
    disposeRecoveryTray();

    if (!gracefulExit && !backendErrorShown) {
      const detail = signal ? `signal ${signal}` : `exit code ${code}`;
      const warning = pendingRecoveryMessage ?? incompleteMessage;
      const pending = warning === null ? "" : ` Earlier cleanup warning: ${warning}`;
      showFatalError(`The Desktop backend exited unexpectedly (${detail}).${pending} Instrument Input OFF is not confirmed; independently make the DUT safe if needed.`);
    }

    pendingRecoveryMessage = null;
    incompleteMessage = null;
    allowAppExit = true;
    app.quit();
  });
}

app.on("before-quit", (event) => {
  if (allowAppExit || backendProcess === null) {
    return;
  }
  event.preventDefault();
  requestDesktopExit();
});

app.on("window-all-closed", () => {
  if (backendProcess === null) {
    allowAppExit = true;
    app.quit();
  }
});

app.whenReady().then(() => {
  initializeNativeThemeSynchronization();
  startBackend();
}).catch((error) => {
  handleElectronFatalError(`Desktop startup failed: ${error.message}`);
});
