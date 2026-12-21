import { addLog } from "./dashboard.js";
import { flowState } from "./state.js";

export function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

export function setupDesktopChrome() {
  const isDesktop = Boolean(window.quantumflowDesktop) || new URLSearchParams(location.search).get("desktop") === "1";
  setupRoomAutoFit();
  if (!isDesktop) return;
  document.body.classList.add("desktop-app");
  document.getElementById("desktopMinimizeBtn")?.addEventListener("click", () => window.quantumflowDesktop?.minimize());
  document.getElementById("desktopMaximizeBtn")?.addEventListener("click", () => window.quantumflowDesktop?.toggleMaximize());
  document.getElementById("desktopCloseBtn")?.addEventListener("click", () => window.quantumflowDesktop?.close());
  setupDesktopZoomControl();
}

export async function setupDesktopZoomControl() {
  const valueNode = document.getElementById("desktopZoomValue");
  const zoomOut = document.getElementById("desktopZoomOutBtn");
  const zoomIn = document.getElementById("desktopZoomInBtn");
  if (!valueNode || !window.quantumflowDesktop?.getZoom || !window.quantumflowDesktop?.setZoom) return;
  const zoomStorageKey = "qfDesktopZoomFactor";

  const render = (factor) => {
    valueNode.textContent = `${Math.round(Number(factor || 1) * 100)}%`;
  };
  let currentZoom = await window.quantumflowDesktop.getZoom();
  const savedZoom = Number(localStorage.getItem(zoomStorageKey) || "");
  if (Number.isFinite(savedZoom) && savedZoom >= 0.85 && savedZoom <= 1.2) {
    currentZoom = await window.quantumflowDesktop.setZoom(savedZoom);
  }
  render(currentZoom);
  window.quantumflowDesktop.onZoomChanged?.((factor) => {
    currentZoom = factor;
    localStorage.setItem(zoomStorageKey, String(currentZoom));
    render(currentZoom);
  });

  const setZoom = async (delta) => {
    currentZoom = await window.quantumflowDesktop.setZoom(Number(currentZoom || 1) + delta);
    localStorage.setItem(zoomStorageKey, String(currentZoom));
    render(currentZoom);
    addLog(`桌面缩放已固定为 ${Math.round(currentZoom * 100)}%。`, "System");
  };

  zoomOut?.addEventListener("click", () => setZoom(-0.05));
  zoomIn?.addEventListener("click", () => setZoom(0.05));
}

export function setupRoomAutoFit() {
  const room = document.getElementById("room");
  const stage = document.querySelector(".room-stage");
  if (!room || !stage) return;

  const fitRoom = () => {
    const rect = room.getBoundingClientRect();
    const widthScale = Math.max(0.45, (rect.width - 24) / 1680);
    const scale = Math.min(1.08, Math.max(0.62, widthScale));
    stage.style.setProperty("--room-scene-scale", scale.toFixed(3));
    room.style.setProperty("--room-scene-scale", scale.toFixed(3));
  };

  fitRoom();
  window.addEventListener("resize", fitRoom);
  if ("ResizeObserver" in window) {
    const observer = new ResizeObserver(fitRoom);
    observer.observe(room);
  }
}

export async function syncBrowserProjectStateToDatabase() {
  if (location.protocol === "file:") return;
  try {
    const items = [];
    for (let index = 0; index < localStorage.length; index += 1) {
      const key = localStorage.key(index);
      if (!key || (!key.startsWith("qf") && !key.startsWith("quantumflow") && !key.includes("QuantumFlow"))) continue;
      const raw = localStorage.getItem(key);
      let value = raw;
      try {
        value = JSON.parse(raw);
      } catch {
        value = raw;
      }
      items.push({ key, value });
    }
    if (!items.length) return;
    await fetch("/api/project-data/browser-state", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source: "quantumflow-mvp/localStorage", items }),
    });
  } catch {
    // Browser state sync is best-effort; the app should never fail because of it.
  }
}

export async function watchAppVersion() {
  if (location.protocol === "file:") return;
  try {
    const response = await fetch(`/api/app-version?t=${Date.now()}`);
    const data = await response.json();
    if (!flowState.appVersion) {
      flowState.appVersion = data.version;
      return;
    }
    if (data.version && data.version !== flowState.appVersion) {
      flowState.appVersion = data.version;
      if (!flowState.appVersionNoticeShown) {
        flowState.appVersionNoticeShown = true;
        addLog("检测到代码更新，已停止自动刷新，避免页面闪退。需要时手动刷新即可。", "System");
      }
    }
  } catch {
    // Backend may be reloading. Keep the current page alive and retry.
  }
}
