import { flowState } from "./state.js";
import { els } from "./dom.js";
import { sendHello } from "./identity.js";
import { appendCollaborationComment, applyChatHistory, handleRealtimeChatCleared } from "./chat.js";
import { addLog } from "./dashboard.js";
import { applySnapshot } from "./snapshot.js";
import { loadAdminApis, loadAdminMembers, renderOnlineCollaborators } from "./admin.js";
import { appendProjectRoomRealtimeMessage } from "./rooms.js";
import { escapeHtml } from "./desktop.js";

let retryTimer;
let retryDelay = 1000;

export function connectBackend() {
  clearTimeout(retryTimer);
  if (location.protocol === "file:") {
    els.connectionState.textContent = "local demo";
    return;
  }

  if (flowState.socket && [WebSocket.OPEN, WebSocket.CONNECTING].includes(flowState.socket.readyState)) {
    flowState.socket.close();
  }

  const wsUrl = collaborationSocketUrl();
  if (els.remoteRelayInput) els.remoteRelayInput.value = flowState.remoteRelayUrl;
  if (els.remoteRelayStatus) els.remoteRelayStatus.textContent = flowState.remoteRelayUrl ? "连接中" : "本机";
  const remoteMode = Boolean(flowState.remoteRelayUrl);
  flowState.backendConnected = false;
  let socket;
  try { socket = new WebSocket(wsUrl); }
  catch {
    els.connectionState.textContent = "连接地址无效";
    return;
  }
  flowState.socket = socket;

  socket.addEventListener("open", () => {
    if (socket !== flowState.socket) return;
    retryDelay = 1000;
    flowState.backendConnected = true;
    els.connectionState.textContent = remoteMode ? "remote relay connected" : "backend connected";
    if (els.remoteRelayStatus) els.remoteRelayStatus.textContent = remoteMode ? "远程已连接" : "本机";
    addLog(remoteMode ? "已连接公网协作 Relay。" : "已连接 QuantumFlow Runtime。", "System");
    sendHello();
    flowState.socket.send(JSON.stringify({ command: "snapshot" }));
  });

  flowState.socket.addEventListener("message", (event) => {
    if (socket !== flowState.socket) return;
    let payload;
    try { payload = JSON.parse(event.data); } catch { return; }
    if (!payload || typeof payload !== "object") return;
    if (payload.kind === "snapshot") applySnapshot(payload.data);
    if (payload.kind === "online") renderOnlineCollaborators(payload.data || []);
    if (payload.kind === "chat_cleared") handleRealtimeChatCleared(payload.data || {});
    if (payload.kind === "collaboration_comment") appendCollaborationComment(payload.data);
    if (payload.kind === "collaboration_comments") {
      (payload.data || []).forEach(appendCollaborationComment);
    }
    if (payload.kind === "chat_history") applyChatHistory(payload.data || {});
    if (payload.kind === "chat_message") appendCollaborationComment(payload.data);
    if (payload.kind === "project_room_message" && flowState.activeProjectRoom && String(payload.room_id) === String(flowState.activeProjectRoom.id)) {
      appendProjectRoomRealtimeMessage(payload.data);
    }
    if (payload.kind === "admin_members") loadAdminMembers();
    if (payload.kind === "admin_apis") loadAdminApis();
  });

  flowState.socket.addEventListener("close", ({target: eventTarget}) => {
    if (eventTarget !== flowState.socket) return;
    flowState.backendConnected = false;
    renderOnlineCollaborators([]);
    els.connectionState.textContent = "连接中断，正在重连";
    retryTimer = setTimeout(connectBackend, retryDelay);
    retryDelay = Math.min(30000, retryDelay * 2);
    if (els.remoteRelayStatus) els.remoteRelayStatus.textContent = remoteMode ? "远程断开" : "本机";
    addLog(remoteMode ? "公网协作 Relay 已断开，请检查网络或地址。" : "实时连接已断开，暂时无法同步任务进度。", "System");
  });

  socket.addEventListener("error", () => {
    if (socket !== flowState.socket) return;
    if (els.remoteRelayStatus) els.remoteRelayStatus.textContent = remoteMode ? "连接失败" : "本机异常";
  });
}

export function collaborationSocketUrl() {
  if (!flowState.remoteRelayUrl) {
    const protocol = location.protocol === "https:" ? "wss" : "ws";
    return `${protocol}://${location.host}/ws`;
  }
  const raw = flowState.remoteRelayUrl.trim().replace(/\/$/, "");
  if (raw.startsWith("ws://") || raw.startsWith("wss://")) return raw.endsWith("/ws") ? raw : `${raw}/ws`;
  if (raw.startsWith("https://")) return `wss://${raw.slice("https://".length)}${raw.endsWith("/ws") ? "" : "/ws"}`;
  if (raw.startsWith("http://")) return `ws://${raw.slice("http://".length)}${raw.endsWith("/ws") ? "" : "/ws"}`;
  return `wss://${raw}${raw.endsWith("/ws") ? "" : "/ws"}`;
}

export function saveRemoteRelay(event) {
  event.preventDefault();
  const value = els.remoteRelayInput?.value.trim() || "";
  flowState.remoteRelayUrl = value;
  if (value) localStorage.setItem("qfRemoteRelayUrl", value);
  else localStorage.removeItem("qfRemoteRelayUrl");
  if (els.remoteRelayStatus) els.remoteRelayStatus.textContent = value ? "连接中" : "本机";
  connectBackend();
}

export async function loadRealtimeServiceStatus() {
  if (location.protocol === "file:") return;
  try {
    const response = await fetch(`/api/realtime/status?t=${Date.now()}`);
    const data = await response.json();
    if (Array.isArray(data.online)) renderOnlineCollaborators(data.online);
    const virtual = data.virtual_network || {};
    if (els.networkFacts) {
      els.networkFacts.innerHTML = `
        <div><span>本机 WebSocket</span><code>${escapeHtml(data.local_ws || "-")}</code></div>
        <div><span>局域网 WebSocket</span><code>${escapeHtml(data.lan_ws || "-")}</code></div>
        <div><span>虚拟网络 ID</span><code>${escapeHtml(virtual.network_id || "-")}</code></div>
        <div><span>虚拟网络状态</span><code>${escapeHtml(virtual.status || "offline")}${virtual.assigned_ips?.length ? ` / ${escapeHtml(virtual.assigned_ips.join(", "))}` : ""}</code></div>
        <div><span>实时频道</span><code>${escapeHtml((data.channels || []).join(" / "))}</code></div>
        <div><span>在线连接</span><code>${escapeHtml(String(data.online_count || 0))} online</code></div>
      `;
    }
    renderPublicTunnelStatus(data.public_tunnel);
  } catch {
    if (els.networkFacts) els.networkFacts.innerHTML = '<div><span>联网服务</span><code>读取失败，请确认后端服务运行中</code></div>';
    renderPublicTunnelStatus(null);
  }
}

export function renderPublicTunnelStatus(tunnel) {
  if (!els.adminPublicEntry && !els.adminPublicTunnelState) return;
  if (tunnel?.public_url) {
    if (els.adminPublicTunnelState) els.adminPublicTunnelState.textContent = "已启动";
    if (els.adminPublicEntry) {
      els.adminPublicEntry.innerHTML = `
        <strong>公网入口已就绪</strong>
        <code>${escapeHtml(tunnel.public_url)}</code>
        <p>把这个地址发给朋友，登录后即可实时协作。</p>
      `;
    }
    return;
  }
  if (els.adminPublicTunnelState) els.adminPublicTunnelState.textContent = "未启动";
  if (els.adminPublicEntry) {
    els.adminPublicEntry.innerHTML = `
      <strong>等待公网入口</strong>
      <p>运行 start_public_tunnel.ps1 后，这里会显示可分享给朋友的公网地址。</p>
    `;
  }
}
