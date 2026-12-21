import { flowState, publicChatMessages } from "./state.js";
import { els } from "./dom.js";
import { enforceLoginGate, isAuthRoute, renderProfile, switchProfileTab, syncLoginSystemName } from "./identity.js";
import { closeAgentQuickPanel, renderAgents } from "./agents.js";
import { renderAgentStrip, renderAutoAgentMonitor, renderTasks } from "./queue.js";
import { renderRuntimeEnvironment } from "./preview.js";
import { renderCommunity } from "./repositories.js";
import { switchOpenSourcePanel, switchOpenWorldPanel } from "./world.js";
import { loadRealtimeChatHistory } from "./chat.js";
import { updateMetrics } from "./dashboard.js";
import { loadRealtimeServiceStatus } from "./connection.js";
import { adminPanelFromPath, renderPublicChat, switchAdminPanel } from "./admin.js";
import { loadProjectRooms, renderProjectRoomPage } from "./rooms.js";
import { loadBotMessages, loadCodeArtifacts, loadIssues, loadOutbox, loadPatchHistory, loadTaskLogs } from "./activity.js";
import { closeAllToolWindows, closeBotChatWindow, loadConnectorConfig } from "./connectors.js";
import { escapeHtml } from "./desktop.js";

export function renderAll() {
  if (flowState.currentView === "developerAdmin") renderAdminOverviewCharts();
  renderAgents();
  renderAgentStrip();
  renderTasks(false);
  renderAutoAgentMonitor();
  if (document.body.classList.contains("profile-mode")) renderProfile();
  updateMetrics();
  renderRuntimeEnvironment();
  renderCommunity();
}

export function renderAdminOverviewCharts() {
  if (!els.adminOverviewCharts) return;
  const data = [
    ["执行中", flowState.backendQueueStats.active || 0, "#65d7ff"],
    ["待调度", flowState.backendQueueStats.pending || 0, "#b797ff"],
    ["阻塞", flowState.backendQueueStats.blocked || 0, "#ff958c"],
    ["已交付", flowState.projectDeliveries.filter(d => d.status === "ready").length, "#59d8bf"],
  ];
  document.getElementById("adminHealth").textContent = flowState.backendConnected ? "实时连接正常" : "连接中断";
  const max = Math.max(1,...data.map((item) => item[1]), 1);
  els.adminOverviewCharts.innerHTML = data
    .map(
      ([label, value, color]) => `
      <div class="admin-chart-card">
        <div><strong>${escapeHtml(label)}</strong><span>${value}</span></div>
        <i><b style="--bar:${color}; width:${(value / max) * 100}%"></b></i>
      </div>
    `,
    )
    .join("");
}

export function startAdminChatPreview() {
  return;
}

export function stopAdminChatPreview() {
  if (!flowState.adminChatTimer) return;
  window.clearInterval(flowState.adminChatTimer);
  flowState.adminChatTimer = null;
}

export function switchView(view, options = {}) {
  if (!flowState.currentUser && !isAuthRoute()) {
    enforceLoginGate();
    return;
  }
  closeAllToolWindows();
  closeBotChatWindow();
  closeAgentQuickPanel();
  if (view === "projectRoom" && !flowState.activeProjectRoom) view = "openSourceWorld";
  const targetView = ["warRoom", "runtimeEnvironment", "community", "openSourceWorld", "developerAdmin", "profile", "projectRoom"].includes(view) ? view : "warRoom";
  flowState.currentView = targetView;
  const runtimeEnvironmentMode = targetView === "runtimeEnvironment";
  const platformMode = targetView === "community";
  const openSourceMode = targetView === "openSourceWorld";
  const adminMode = targetView === "developerAdmin";
  const profileMode = targetView === "profile";
  const projectRoomMode = targetView === "projectRoom";
  document.body.classList.toggle("runtime-environment-mode", runtimeEnvironmentMode);
  document.body.classList.toggle("platform-mode", platformMode);
  document.body.classList.toggle("open-source-mode", openSourceMode);
  document.body.classList.toggle("admin-mode", adminMode);
  document.body.classList.toggle("profile-mode", profileMode);
  document.body.classList.toggle("project-room-mode", projectRoomMode);
  document.querySelectorAll(".tab-button").forEach((item) => item.classList.toggle("active", item.dataset.view === targetView));
  els.warRoomView.classList.toggle("active", targetView === "warRoom");
  els.runtimeEnvironmentView?.classList.toggle("active", runtimeEnvironmentMode);
  els.communityView.classList.toggle("active", platformMode);
  els.openSourceWorldView?.classList.toggle("active", openSourceMode);
  els.profileView?.classList.toggle("active", profileMode);
  els.developerAdminView?.classList.toggle("active", adminMode);
  els.projectRoomView?.classList.toggle("active", projectRoomMode);
  els.warRoomView.hidden = targetView !== "warRoom";
  if (els.runtimeEnvironmentView) els.runtimeEnvironmentView.hidden = !runtimeEnvironmentMode;
  els.communityView.hidden = !platformMode;
  if (els.openSourceWorldView) els.openSourceWorldView.hidden = !openSourceMode;
  if (els.profileView) els.profileView.hidden = !profileMode;
  if (els.developerAdminView) els.developerAdminView.hidden = !adminMode;
  if (els.projectRoomView) els.projectRoomView.hidden = !projectRoomMode;
  els.pageTitle.textContent = adminMode
    ? "开发者管理中心"
    : openSourceMode
      ? "协作空间"
      : platformMode
        ? "代码与评审"
        : runtimeEnvironmentMode
          ? "运行与交付"
          : "协作工作台";
  if (profileMode) els.pageTitle.textContent = "个人与团队";
  if (projectRoomMode) els.pageTitle.textContent = "项目房间";
  syncLoginSystemName();
  if (runtimeEnvironmentMode && els.runtimeQueueMetric) {
    els.runtimeQueueMetric.textContent = `${flowState.backendQueueStats.pending || 0}/${flowState.backendQueueStats.active || 0}`;
    renderRuntimeEnvironment();
  }
  if (platformMode) {
    if (location.protocol !== "file:") history.replaceState(null, "", "/platform");
    stopAdminChatPreview();
    switchOpenWorldPanel(options.worldPanel || "codePanel");
    renderCommunity();
    loadPatchHistory();
    loadIssues();
    loadTaskLogs();
    loadCodeArtifacts();
    loadOutbox();
    loadConnectorConfig();
    loadBotMessages();
  } else if (openSourceMode) {
    if (location.protocol !== "file:") history.replaceState(null, "", "/open-source");
    stopAdminChatPreview();
    switchOpenSourcePanel("oswDashboardPanel");
    renderPublicChat();
    loadRealtimeChatHistory();
    loadRealtimeServiceStatus();
  } else if (adminMode) {
    switchAdminPanel(adminPanelFromPath());
    loadRealtimeChatHistory();
    loadRealtimeServiceStatus();
  } else if (profileMode) {
    if (location.protocol !== "file:") history.replaceState(null, "", "/profile");
    stopAdminChatPreview();
    loadProjectRooms();
    renderProfile();
    switchProfileTab("overview");
  } else if (projectRoomMode) {
    if (location.protocol !== "file:") history.replaceState(null, "", "/project-room");
    stopAdminChatPreview();
    renderProjectRoomPage();
  } else if (runtimeEnvironmentMode) {
    if (location.protocol !== "file:") history.replaceState(null, "", "/runtime-environment");
    stopAdminChatPreview();
  } else {
    if (location.protocol !== "file:" && !isAuthRoute()) history.replaceState(null, "", "/war-room");
    stopAdminChatPreview();
  }
}
