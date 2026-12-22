const { app, BrowserWindow, ipcMain, dialog } = require("electron");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");

const ROOT = path.resolve(__dirname, "..");
const CONFIG_PATH = path.join(ROOT, "desktop.config.json");
let serverProcess = null;

function readDesktopConfig() {
  try {
    return JSON.parse(fs.readFileSync(CONFIG_PATH, "utf8"));
  } catch {
    return {};
  }
}

function writeDesktopConfig(config) {
  fs.writeFileSync(CONFIG_PATH, `${JSON.stringify(config, null, 2)}\n`, "utf8");
}

function clampZoom(value) {
  const next = Number(value);
  if (!Number.isFinite(next)) return 1;
  return Math.min(1.2, Math.max(0.85, Math.round(next * 100) / 100));
}

function getZoomFactor() {
  const config = readDesktopConfig();
  return clampZoom(config.window?.zoomFactor ?? 1);
}

function saveZoomFactor(value) {
  const config = readDesktopConfig();
  config.window = config.window || {};
  config.window.zoomFactor = clampZoom(value);
  writeDesktopConfig(config);
  return config.window.zoomFactor;
}

async function waitForServer(url, timeoutMs = 8000) {
  const deadline = Date.now() + timeoutMs;
  do {
    const status = await new Promise(resolve => {
      const req = http.get(url, res => {
        let body = "";
        res.setEncoding("utf8");
        res.on("error", () => resolve("invalid"));
        res.on("data", chunk => {
          body += chunk;
          if (body.length > 8192) { resolve("invalid"); res.destroy(); }
        });
        res.on("end", () => {
          try {
            const methods = JSON.parse(body);
            if (res.statusCode === 200 && methods.local === true &&
                typeof methods.key === "boolean" && typeof methods.google === "boolean") {
              return resolve("ready");
            }
          } catch {}
          resolve("invalid");
        });
      });
      req.on("error", err => resolve(err.code === "ECONNREFUSED" ? "offline" : "invalid"));
      req.setTimeout(2000, () => req.destroy());
    });
    if (status !== "offline") return status;
    await new Promise(done => setTimeout(done, 300));
  } while (Date.now() < deadline);
  return "offline";
}

function startServer() {
  const config = readDesktopConfig();
  const port = config.port || 8765;
  const bindHost = config.bindHost || "127.0.0.1";
  const python = [".venv-qflow", ".venv"]
    .map((name) => path.join(ROOT, name, "Scripts", "python.exe"))
    .find((file) => fs.existsSync(file));
  if (!python) return;
  serverProcess = spawn(python, ["-m", "uvicorn", "server:app", "--host", bindHost, "--port", String(port)], {
    cwd: ROOT,
    windowsHide: true,
    stdio: "ignore",
  });
  serverProcess.on("error", () => { serverProcess = null; });
}

function createWindow() {
  const config = readDesktopConfig();
  const width = config.window?.width || 1680;
  const height = config.window?.height || 980;
  const port = config.port || 8765;
  const win = new BrowserWindow({
    width,
    height,
    minWidth: 1360,
    minHeight: 820,
    title: config.appName || "QuantumFlow Desktop",
    backgroundColor: "#0d1020",
    frame: false,
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  win.webContents.on("did-finish-load", () => {
    win.webContents.setZoomFactor(getZoomFactor());
  });

  win.webContents.on("before-input-event", (event, input) => {
    if (!input.control && !input.meta) return;
    const key = String(input.key || "").toLowerCase();
    const isPlus = key === "+" || key === "=" || key === "add";
    const isMinus = key === "-" || key === "_" || key === "subtract";
    const isReset = key === "0";
    if (!isPlus && !isMinus && !isReset) return;
    event.preventDefault();
    const current = getZoomFactor();
    const next = isReset ? 1 : current + (isPlus ? 0.05 : -0.05);
    const factor = saveZoomFactor(next);
    win.webContents.setZoomFactor(factor);
    win.webContents.send("zoom:changed", factor);
  });

  win.webContents.setWindowOpenHandler(({ url }) => {
    const target = new URL(url);
    if (target.origin === "https://accounts.google.com" && target.pathname === "/o/oauth2/v2/auth") {
      require("electron").shell.openExternal(url).catch(() => {});
      return { action: "deny" };
    }
    return { action: target.origin === "http://127.0.0.1:" + port ? "allow" : "deny" };
  });
  win.loadURL(`http://127.0.0.1:${port}/war-room?desktop=1`);
}

ipcMain.handle("window:minimize", (event) => {
  BrowserWindow.fromWebContents(event.sender)?.minimize();
});

ipcMain.handle("window:toggle-maximize", (event) => {
  const win = BrowserWindow.fromWebContents(event.sender);
  if (!win) return false;
  if (win.isMaximized()) win.unmaximize();
  else win.maximize();
  return win.isMaximized();
});

ipcMain.handle("window:close", (event) => {
  BrowserWindow.fromWebContents(event.sender)?.close();
});

ipcMain.handle("zoom:get", () => getZoomFactor());

ipcMain.handle("zoom:set", (event, value) => {
  const factor = saveZoomFactor(value);
  BrowserWindow.fromWebContents(event.sender)?.webContents.setZoomFactor(factor);
  return factor;
});

app.whenReady().then(async () => {
  const config = readDesktopConfig();
  const port = config.port || 8765;
  const url = `http://127.0.0.1:${port}/api/auth/methods`;
  let state = await waitForServer(url, 900);
  if (state === "offline") {
    startServer();
    state = await waitForServer(url, 15000);
  }
  if (state !== "ready") {
    dialog.showErrorBox("QuantumFlow", state === "invalid"
      ? `端口 ${port} 的服务未通过登录接口检查。请保存任务并关闭旧服务，再重新启动 QuantumFlow。`
      : "服务启动超时，请检查 Python 环境和端口。");
    if (serverProcess) serverProcess.kill();
    app.quit();
    return;
  }
  createWindow();
});

app.on("window-all-closed", () => {
  if (serverProcess) serverProcess.kill();
  app.quit();
});
