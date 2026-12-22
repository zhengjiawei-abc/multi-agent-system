import { activeConnection } from "./access.js";
import { activePolicy } from "./standards.js";
import { adminChatMessages, adminPanelRoutes, collaboratorClientId, flowState, publicChatMessages, workspaceTasks } from "./state.js";
import { els } from "./dom.js";
import { authHeaders, renderProfile, requireDeveloperLogin, storeAuthSession } from "./identity.js";
import { appendCollaborationComment, handleCodexPageOperation, isCodexAddressed, isProjectLearningRequest, pushRealtimeChat, startCodexProjectLearning, stripCodexAddressing } from "./chat.js";
import { agentById } from "./dashboard.js";
import { loadProjectRooms } from "./rooms.js";
import { renderAdminOverviewCharts, stopAdminChatPreview } from "./navigation.js";
import { escapeHtml } from "./desktop.js";

export function adminPanelFromPath() {
  const slug = location.pathname.split("/").filter(Boolean)[1];
  const entry = Object.entries(adminPanelRoutes).find(([, value]) => value === slug);
  return entry?.[0] || "adminOverviewPanel";
}

export function switchAdminPanel(panelId) {
  const target = panelId || "adminOverviewPanel";
  document.querySelectorAll(".admin-subpanel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === target);
  });
  document.querySelectorAll("[data-admin-panel-target]").forEach((button) => {
    button.classList.toggle("active", button.dataset.adminPanelTarget === target);
  });
  if (document.body.classList.contains("admin-mode") && location.protocol !== "file:") {
    history.replaceState(null, "", `/admin/${adminPanelRoutes[target] || adminPanelRoutes.adminOverviewPanel}`);
  }
  if (target === "adminChatPanel") {
    renderAdminChat();
    renderOnlineCollaborators();
  } else {
    stopAdminChatPreview();
  }
  if (target === "adminApiPanel") loadAdminApis();
  if (target === "adminPermissionPanel") {
    loadAdminMembers();
    loadProjectRooms();
  }
  if (target === "adminOverviewPanel") {
    loadAdminApis();
    loadAdminMembers();
    renderAdminOverviewCharts();
  }
}

export function renderAdminChat() {
  if (!els.adminChatList) return;
  els.adminChatList.innerHTML = adminChatMessages.length
    ? adminChatMessages
        .map((item) => {
          const own = isOwnAdminMessage(item);
          const assistant = isCodexAssistant(item.name);
          return `
      <div class="admin-chat-item ${own ? "own" : "other"} ${assistant ? "assistant" : ""}">
        <div><strong>${escapeHtml(item.name)}</strong><span>${escapeHtml(item.role)}</span></div>
        <p>${escapeHtml(item.text)}</p>
      </div>`;
        })
        .join("")
    : '<div class="admin-chat-empty">暂无真实开发者消息。登录后的成员发言会显示在这里。</div>';
  els.adminChatList.scrollTop = els.adminChatList.scrollHeight;
}

export function isOwnAdminMessage(item) {
  const selfNames = new Set(
    [
      flowState.collaboratorName,
      flowState.currentUser?.display_name,
      flowState.currentUser?.username,
      "你",
    ]
      .filter(Boolean)
      .map((value) => String(value).trim()),
  );
  return selfNames.has(String(item?.name || "").trim());
}

export function isCodexAssistant(name) {
  return String(name || "").trim().toLowerCase() === "codex";
}

export function renderWorkspace() {
  const room = flowState.activeProjectRoom;
  if (!room || !els.workspaceTaskList) return;
  const tasks = workspaceTasks.filter(t => t.conversation_id === "room:" + room.id);
  els.workspaceTaskList.replaceChildren(...tasks.map(task => {
    const button = document.createElement("button");
    button.className = "suite-row";
    button.dataset.runId = task.id;
    button.textContent = task.title + " · " + ({active:"执行中",blocked:"阻塞",pending:"排队",done:"已归档"}[task.status] || task.status);
    return button;
  }));
  if (!tasks.length) els.workspaceTaskList.textContent = "近期没有该房间的任务";
}

export function renderWorkspaceOnline() {
  if (!els.workspaceOnlineMini) return;
  const peers = flowState.publicWorldOnlinePeers;
  const rows = peers.map((peer) => ({ name: peer.name || "Developer", role: peer.role || "Developer", color: "#21d6e7" }));
  els.workspaceOnlineMini.innerHTML = rows
    .map(
      (item) => `
      <div>
        <i style="--avatar:${item.color}">${escapeHtml(avatarInitial(item.name))}</i>
        <span><strong>${escapeHtml(item.name)}</strong><em>${escapeHtml(item.role)}</em></span>
      </div>
    `,
    )
    .join("");
}

export async function submitWorkspaceTask(event) {
  event.preventDefault();
  const room = flowState.activeProjectRoom;
  const title = els.workspaceTaskInput.value.trim();
  if (!room || !title || !requireDeveloperLogin()) return;
  const submit = event.currentTarget.querySelector("button");
  if (submit.disabled) return;
  const state = document.getElementById("roomTaskResult");
  submit.disabled = true;
  state.textContent = "正在提交…";
  try {
    const response = await fetch("/api/tasks", {
      method:"POST", headers:{"Content-Type":"application/json",...authHeaders()},
      body:JSON.stringify({title,room_id:room.id, connection: activeConnection(), review_policy: activePolicy() }),
    });
    const data = await response.json();
    if (!response.ok || !data.created_task_id) throw new Error(data.detail || "任务提交失败");
    if (flowState.activeProjectRoom !== room) return;
    if (els.workspaceTaskInput.value.trim() === title) els.workspaceTaskInput.value = "";
    state.textContent = "已入队 #" + data.created_task_id.slice(-7);
  } catch(error) {
    if (flowState.activeProjectRoom === room) state.textContent = error.message;
  } finally { submit.disabled = false; }
}

export function avatarInitial(name) {
  const clean = String(name || "U").trim();
  return clean.slice(0, 1).toUpperCase();
}

export function normalizeOnlinePeer(peer = {}, index = 0) {
  return {
    ...peer,
    id: peer.id || `online-${index}`,
    name: repairMojibake(peer.name || ""),
    role: repairMojibake(peer.role || "Developer"),
    kind: peer.kind || "developer",
    color: peer.color || (peer.kind === "assistant" ? "#2fe098" : "#21d6e7"),
    ip: repairMojibake(peer.ip || ""),
    host: repairMojibake(peer.host || ""),
    source: repairMojibake(peer.source || peer.ip || peer.host || "LAN / WebSocket"),
    status: repairMojibake(peer.status || "online"),
  };
}

export function isUsableOnlinePeer(peer = {}) {
  const name = String(peer.name || "").trim();
  if (!name) return false;
  if (/^[?\uFFFD\s]+$/.test(name)) return false;
  if (name.includes("????")) return false;
  return true;
}

export function realOnlineCollaboratorRows() {
  return flowState.publicWorldOnlinePeers
    .filter((peer) => peer.kind !== "virtual_network")
    .map(normalizeOnlinePeer)
    .filter(isUsableOnlinePeer);
}

export function renderSourceOnlineCollaborators(rows = realOnlineCollaboratorRows()) {
  if (!els.peopleList) return;
  if (els.onlineCount) els.onlineCount.textContent = String(rows.length);
  if (els.onlineMiniCount) els.onlineMiniCount.textContent = String(rows.length);
  els.peopleList.innerHTML = rows.length
    ? rows
        .map(
          (item) => `
      <div class="person-item ${escapeHtml(statusClass(item.status))}">
        <i style="background:${escapeHtml(item.color)}">${escapeHtml(avatarInitial(item.name))}</i>
        <span><strong>${escapeHtml(item.name)}</strong><em>${escapeHtml(item.role)} / ${escapeHtml(item.source)}</em></span>
        <b>${escapeHtml(item.status || "online")}</b>
      </div>
    `,
        )
        .join("")
    : '<div class="history-empty">暂无真实在线协作者</div>';
}

export function renderOnlineCollaborators(peers = flowState.publicWorldOnlinePeers) {
  const memberPeers = peers.filter((peer) => peer.kind !== "virtual_network");
  const onlinePeers = memberPeers.map(normalizeOnlinePeer).filter(isUsableOnlinePeer);
  flowState.publicWorldOnlinePeers = onlinePeers;
  if (els.adminChatOnline) els.adminChatOnline.textContent = `${onlinePeers.length} online`;
  if (els.onlineCount) els.onlineCount.textContent = String(onlinePeers.length);
  if (els.onlineMiniCount) els.onlineMiniCount.textContent = String(onlinePeers.length);
  renderSourceOnlineCollaborators(onlinePeers);
  renderAdminOnlineDevelopers();
  renderPublicWorldOnline();
  renderWorkspaceOnline();
  if (document.body.classList.contains("profile-mode")) renderProfile();
  if (document.body.classList.contains("admin-mode")) renderAdminOverviewCharts();
}

export function renderAdminOnlineDevelopers() {
  if (!els.adminOnlineList) return;
  const peers = flowState.publicWorldOnlinePeers;
  const developerRows = peers.map((peer, index) => ({
    id: peer.id || `peer-${index}`,
    name: peer.name || "Developer",
    role: peer.role || "Developer",
    kind: peer.kind || "developer",
    color: peer.color || (peer.kind === "assistant" ? "#2fe098" : "#21d6e7"),
    source: peer.source || peer.ip || peer.host || "LAN / WebSocket",
    status: peer.status || "online",
  }));
  const rows = developerRows;
  if (els.adminOnlineTotal) els.adminOnlineTotal.textContent = String(rows.length);
  if (els.adminChatOnline) els.adminChatOnline.textContent = `${developerRows.length} online`;
  els.adminOnlineList.innerHTML = rows
    .map(
      (item) => `
      <div class="admin-online-person ${escapeHtml(statusClass(item.status))}">
        <i style="--avatar:${item.color}">${escapeHtml(avatarInitial(item.name))}</i>
        <span>
          <strong>${escapeHtml(item.name)}</strong>
          <em>${escapeHtml(item.role)} / ${escapeHtml(item.source)}</em>
        </span>
        <b>${escapeHtml(item.status || "online")}</b>
      </div>
    `,
    )
    .join("");
  renderAdminOverviewRealtime(rows);
}

export function renderAdminOverviewRealtime(rows = []) {
  if (els.adminOverviewOnline) els.adminOverviewOnline.textContent = `${rows.length} online`;
  if (els.adminOverviewOnlineList) {
    els.adminOverviewOnlineList.innerHTML = rows.length
      ? rows
          .slice(0, 6)
          .map(
            (item) => `
              <div class="admin-online-person ${escapeHtml(statusClass(item.status))}">
                <i style="--avatar:${item.color}">${escapeHtml(avatarInitial(item.name))}</i>
                <span><strong>${escapeHtml(item.name)}</strong><em>${escapeHtml(item.role)} / ${escapeHtml(item.source)}</em></span>
                <b>${escapeHtml(item.status || "online")}</b>
              </div>
            `,
          )
          .join("")
      : '<div class="history-empty">暂无在线开发者。</div>';
  }
  if (els.adminPublicMessageCount) els.adminPublicMessageCount.textContent = String(publicChatMessages.length);
  if (els.adminOverviewFeed) {
    els.adminOverviewFeed.innerHTML = publicChatMessages.length
      ? publicChatMessages
          .slice(-5)
          .reverse()
          .map((item) => `<div><strong>${escapeHtml(item.name)}</strong><span>${escapeHtml(item.text)}</span></div>`)
          .join("")
      : '<div class="history-empty">暂无公开消息。</div>';
  }
}

export function renderPublicWorldOnline() {
  if (!els.publicWorldOnlineList) return;
  const peers = flowState.publicWorldOnlinePeers;
  const rows = peers;
  const onlineTotal = rows.filter((item) => String(item.status || "online").toLowerCase() === "online").length;
  if (els.publicWorldOnlineCount) els.publicWorldOnlineCount.textContent = `${onlineTotal}/${rows.length} online`;
  if (els.publicWorldOnlineTotal) els.publicWorldOnlineTotal.textContent = String(onlineTotal);
  els.publicWorldOnlineList.innerHTML = rows
    .map((item) => {
      const color = item.color || "#21d6e7";
      return `
        <div class="osw-online-person ${escapeHtml(statusClass(item.status))}">
          <i style="--avatar:${color}">${escapeHtml(avatarInitial(item.name))}</i>
          <span><strong>${escapeHtml(item.name)}</strong><em>${escapeHtml(item.role || "Developer")} / ${escapeHtml(item.source || item.ip || "WebSocket")}</em></span>
          <b>${escapeHtml(item.status || "online")}</b>
        </div>
      `;
    })
    .join("");
}

export function statusClass(status) {
  const value = String(status || "online").toLowerCase();
  if (value.includes("offline") || value.includes("离线")) return "is-offline";
  if (value.includes("denied") || value.includes("待授权")) return "is-pending";
  return "is-online";
}

export function sendAdminChat(event) {
  event.preventDefault();
  if (!requireDeveloperLogin()) return;
  const text = els.adminChatInput?.value.trim();
  if (!text) return;
  if (handleCodexPageOperation(text)) {
    els.adminChatInput.value = "";
    return;
  }
  const cleanedCodexText = stripCodexAddressing(text);
  if (isCodexAddressed(text) && isProjectLearningRequest(cleanedCodexText)) {
    appendCollaborationComment({
      id: `local-user-learning-${Date.now()}`,
      name: flowState.currentUser?.display_name || flowState.collaboratorName,
      text,
      kind: "admin_chat",
      target_key: flowState.currentUser?.role || "Developer",
      votes: 1,
      status: "open",
    });
    els.adminChatInput.value = "";
    startCodexProjectLearning(cleanedCodexText);
    return;
  }
  pushRealtimeChat(flowState.currentUser?.display_name || flowState.collaboratorName, text, "admin_chat", flowState.currentUser?.role || "Developer");
  els.adminChatInput.value = "";
}

export function renderPublicChat() {
  const markup = publicChatMessages.length
    ? publicChatMessages
        .map((item) => {
          const own = isOwnMessageName(item.name);
          return `
          <div class="bot-chat-item public-message ${own ? "own" : "other"}">
            <strong>${escapeHtml(item.name)} 路 ${escapeHtml(item.role)}</strong>
            <p>${escapeHtml(item.text)}</p>
          </div>`;
        })
        .join("")
    : '<div class="history-empty">暂无公开消息，所有用户都可以在这里交流项目建议。</div>';
  if (els.publicChatList) {
    els.publicChatList.innerHTML = markup;
    els.publicChatList.scrollTop = els.publicChatList.scrollHeight;
  }
  if (els.publicChatDockList) {
    els.publicChatDockList.innerHTML = markup;
    els.publicChatDockList.scrollTop = els.publicChatDockList.scrollHeight;
  }
  if (els.publicWorldChatList) {
    els.publicWorldChatList.innerHTML = markup;
    els.publicWorldChatList.scrollTop = els.publicWorldChatList.scrollHeight;
  }
}

export function isOwnMessageName(name) {
  const selfNames = [
    flowState.collaboratorName,
    flowState.currentUser?.display_name,
    flowState.currentUser?.username,
    "你",
  ]
    .filter(Boolean)
    .map((value) => String(value).trim());
  return selfNames.includes(String(name || "").trim());
}

export function repairMojibake(value) {
  const text = String(value ?? "");
  if (!/[\u0080-\u00ff]/.test(text)) return text;
  try {
    const bytes = Uint8Array.from(Array.from(text, (char) => char.charCodeAt(0) & 0xff));
    const decoded = new TextDecoder("utf-8", { fatal: false }).decode(bytes);
    const decodedCjk = (decoded.match(/[\u4e00-\u9fff]/g) || []).length;
    const textCjk = (text.match(/[\u4e00-\u9fff]/g) || []).length;
    const replacementCount = (decoded.match(/\uFFFD/g) || []).length;
    if (decodedCjk > textCjk && replacementCount <= 1) return decoded;
  } catch {
    return text;
  }
  return text;
}

export function sendPublicChat(event) {
  event.preventDefault();
  if (!requireDeveloperLogin()) return;
  const input =
    event.currentTarget === els.publicChatDockForm
      ? els.publicChatDockInput
      : event.currentTarget === els.publicWorldChatForm
        ? els.publicWorldChatInput
        : els.publicChatInput;
  const text = input?.value.trim();
  if (!text) return;
  pushRealtimeChat(flowState.currentUser?.display_name || flowState.collaboratorName, text, "public_chat", "开源世界");
  input.value = "";
}

export async function loadAdminApis() {
  if (!els.adminApiList) return;
  try {
    const response = await fetch("/api/admin/apis");
    const apis = await response.json();
    els.adminApiList.innerHTML = apis
      .map(
        (item) => `
        <div class="admin-row-item">
          <span><strong>${escapeHtml(item.method)} ${escapeHtml(item.path)}</strong><em>${escapeHtml(item.description || item.status)}</em></span>
          <button type="button" data-delete-api="${item.id}">删除</button>
        </div>
      `,
      )
      .join("");
    document.querySelectorAll("[data-delete-api]").forEach((button) => {
      button.addEventListener("click", () => deleteAdminApi(button.dataset.deleteApi));
    });
    renderAdminOverviewCharts();
  } catch {
    els.adminApiList.innerHTML = '<div class="history-empty">接口列表读取失败</div>';
  }
}

export async function addAdminApi(event) {
  event.preventDefault();
  const path = els.adminApiPath?.value.trim();
  if (!path) return;
  const response = await fetch("/api/admin/apis", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      method: els.adminApiMethod?.value || "GET",
      path,
      description: els.adminApiDesc?.value.trim() || "",
    }),
  });
  if (response.ok) {
    els.adminApiPath.value = "";
    els.adminApiDesc.value = "";
    loadAdminApis();
  }
}

export async function deleteAdminApi(id) {
  await fetch(`/api/admin/apis/${id}`, { method: "DELETE" });
  loadAdminApis();
}

export function setAdminLookupState(message, tone = "") {
  if (!els.adminMemberLookupState) return;
  els.adminMemberLookupState.textContent = message;
  els.adminMemberLookupState.dataset.tone = tone;
}

let memberLookupVersion = 0;

function enableMemberSubmit(enabled) {
  const submit = els.adminMemberForm?.querySelector('[type="submit"]');
  if (submit) submit.disabled = !enabled;
}

export function scheduleAdminUserLookup() {
  memberLookupVersion++;
  enableMemberSubmit(false);
  window.clearTimeout(flowState.adminLookupTimer);
  flowState.selectedAdminUser = null;
  if (els.adminMemberName) els.adminMemberName.value = "";
  const userId = els.adminMemberUserId?.value.trim() || "";
  if (!userId) {
    setAdminLookupState("输入 ID 后自动匹配姓名");
    return;
  }
  setAdminLookupState("正在匹配用户...", "pending");
  flowState.adminLookupTimer = window.setTimeout(() => lookupAdminUserById(userId), 350);
}

export async function lookupAdminUserById(userId) {
  const version = ++memberLookupVersion;
  const stale = () => version !== memberLookupVersion || els.adminMemberUserId.value.trim() !== userId;
  if (!/^\d+$/.test(String(userId || ""))) {
    setAdminLookupState("用户 ID 只能是数字", "warn");
    return;
  }
  try {
    const response = await fetch(`/api/admin/users/${encodeURIComponent(userId)}`, { headers: authHeaders() });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "未找到该用户");
    if (stale()) return;
    if (String(data.user?.id) !== userId) throw new Error("请核对用户 ID，数字前不要加零。");
    flowState.selectedAdminUser = data.user;
    const displayName = flowState.selectedAdminUser.display_name || flowState.selectedAdminUser.username || `User ${flowState.selectedAdminUser.id}`;
    if (els.adminMemberName) els.adminMemberName.value = displayName;
    if (els.adminMemberRole && flowState.selectedAdminUser.role) {
      els.adminMemberRole.value = flowState.selectedAdminUser.role;
      syncPermissionPicker(flowState.selectedAdminUser.role);
    }
    enableMemberSubmit(true);
    setAdminLookupState(`已匹配用户 ID ${userId}，请核对成员和权限后确认授权。`, "ok");
  } catch (error) {
    if (stale()) return;
    flowState.selectedAdminUser = null;
    if (els.adminMemberName) els.adminMemberName.value = "";
    setAdminLookupState(error.message || "未找到该用户", "warn");
  }
}

export async function loadAdminMembers() {
  if (!els.adminMemberList) return;
  try {
    const response = await fetch("/api/admin/members");
    const members = await response.json();
    els.adminMemberList.innerHTML = members.length
      ? members
          .map(
            (item) => {
              const displayStatus = isNameOnline(item.name) ? "online" : item.status;
              const displayRole = onlineRoleForName(item.name) || item.role;
              const accountLine = item.user_id
                ? `用户 #${item.user_id} · ${item.username || item.display_name || item.name}`
                : "未绑定系统用户";
              return `
            <div class="admin-row-item">
              <span>
                <strong>${escapeHtml(item.name)}</strong>
                <em>${escapeHtml(accountLine)} / ${escapeHtml(displayRole)} / ${escapeHtml(displayStatus)} / ${escapeHtml(item.project_scope || "QuantumFlow Core")}</em>
                <small>${renderPermissionBadges(item.permissions || {})}</small>
              </span>
              <button type="button" data-delete-member="${item.id}">删除</button>
            </div>
          `;
            },
          )
          .join("")
      : '<div class="history-empty">暂无成员，先添加一个开发者。</div>';
    document.querySelectorAll("[data-delete-member]").forEach((button) => {
      button.addEventListener("click", () => deleteAdminMember(button.dataset.deleteMember));
    });
    renderAdminOverviewCharts();
  } catch {
    els.adminMemberList.innerHTML = '<div class="history-empty">成员列表读取失败</div>';
  }
}

export function normalizedPersonName(value) {
  return repairMojibake(value || "").trim().toLowerCase();
}

export function isNameOnline(name) {
  const target = normalizedPersonName(name);
  if (!target) return false;
  return flowState.publicWorldOnlinePeers.some((peer) => {
    const names = [peer.name, peer.display_name, peer.username].map(normalizedPersonName);
    return names.includes(target);
  });
}

export function onlineRoleForName(name) {
  const target = normalizedPersonName(name);
  const peer = flowState.publicWorldOnlinePeers.find((item) => [item.name, item.display_name, item.username].map(normalizedPersonName).includes(target));
  return peer?.role ? repairMojibake(peer.role) : "";
}

export function defaultPermissionsForRole(role) {
  const normalized = String(role || "Developer").toLowerCase();
  if (normalized === "founder" || normalized === "owner") {
    return { war_room: true, source_world: true, workspace: true, api_registry: true, member_admin: true, founder_override: true, system_owner: true };
  }
  if (normalized === "admin") {
    return { war_room: true, source_world: true, workspace: true, api_registry: true, member_admin: true };
  }
  if (normalized === "reviewer") {
    return { war_room: true, source_world: true, workspace: true, api_registry: false, member_admin: false };
  }
  if (normalized === "guest") {
    return { war_room: false, source_world: true, workspace: false, api_registry: false, member_admin: false };
  }
  return { war_room: true, source_world: true, workspace: true, api_registry: false, member_admin: false };
}

export function permissionLabels() {
  return {
    war_room: "调度中枢",
    source_world: "开源世界",
    workspace: "项目房间",
    api_registry: "接口",
    member_admin: "成员管理",
    founder_override: "创始人覆盖权",
    system_owner: "系统 Owner",
  };
}

export function currentAdminPermissions() {
  const permissions = {};
  document.querySelectorAll("[data-admin-permission-toggle]").forEach((button) => {
    permissions[button.dataset.adminPermissionToggle] = button.getAttribute("aria-pressed") === "true";
  });
  return permissions;
}

export function syncPermissionPicker(role = els.adminMemberRole?.value) {
  const defaults = defaultPermissionsForRole(role);
  document.querySelectorAll("[data-admin-permission-toggle]").forEach((button) => {
    button.setAttribute("aria-pressed", String(Boolean(defaults[button.dataset.adminPermissionToggle])));
  });
}

export function renderPermissionBadges(permissions) {
  const labels = permissionLabels();
  return Object.entries(labels)
    .filter(([key]) => Boolean(permissions[key]))
    .map(([, label]) => `<i>${escapeHtml(label)}</i>`)
    .join("") || "<i>只读</i>";
}

export async function addAdminMember(event) {
  event.preventDefault();
  const userId = els.adminMemberUserId?.value.trim() || "";
  const name = els.adminMemberName?.value.trim();
  const form = els.adminMemberForm;
  if (form.getAttribute("aria-busy") === "true" || !name || !flowState.selectedAdminUser ||
      String(flowState.selectedAdminUser.id) !== userId) return;
  const controls = Array.from(form.elements).filter(control => !control.disabled);
  form.setAttribute("aria-busy", "true");
  controls.forEach(control => { control.disabled = true; });
  try {
    const role = els.adminMemberRole?.value || "Developer";
    const permissions = role === "Founder" ? defaultPermissionsForRole("Founder") : currentAdminPermissions();
    const response = await fetch("/api/admin/members", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({
        user_id: Number(userId),
        name,
        role,
        project_scope: els.adminMemberProject?.value.trim() || "QuantumFlow Core",
        permissions,
      }),
    });
    const result = await response.json().catch(() => ({}));
    if (response.ok) {
      if (flowState.currentUser && Number(flowState.currentUser.id) === Number(userId)) {
        flowState.currentUser = { ...flowState.currentUser, ...(result.user || {}), role: result.user?.role || role };
        storeAuthSession(flowState.authToken, flowState.currentUser);
        renderProfile();
      }
      if (els.adminMemberUserId) els.adminMemberUserId.value = "";
      els.adminMemberName.value = "";
      if (els.adminMemberProject) els.adminMemberProject.value = "";
      flowState.selectedAdminUser = null;
      setAdminLookupState("已授权并同步到用户账号。", "ok");
      els.adminMemberRole.value = "Developer";
      syncPermissionPicker();
      loadAdminMembers();
    } else {
      setAdminLookupState(result.detail || "授权失败", "warn");
    }
  } catch {
    setAdminLookupState("未能确认授权结果，请刷新成员列表核对。", "warn");
  } finally {
    form.removeAttribute("aria-busy");
    controls.forEach(control => { control.disabled = false; });
    enableMemberSubmit(Boolean(flowState.selectedAdminUser));
  }
}

export async function deleteAdminMember(id) {
  await fetch(`/api/admin/members/${id}`, { method: "DELETE" });
  loadAdminMembers();
}
