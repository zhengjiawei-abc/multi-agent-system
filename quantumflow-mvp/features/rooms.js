import { flowState, projectRoomDocs } from "./state.js";
import { els } from "./dom.js";
import { authHeaders, renderProfile, requireDeveloperLogin } from "./identity.js";
import { addLog } from "./dashboard.js";
import { avatarInitial, isOwnMessageName, renderWorkspace } from "./admin.js";
import { switchView } from "./navigation.js";
import { escapeHtml } from "./desktop.js";

export function renderProjectRooms() {
  renderProjectRoomResult();
  const createdRoomMarkup = flowState.projectRooms.length
    ? flowState.projectRooms
        .map(
          (room) => `
            <article class="project-room-item">
              <div>
                <strong>${escapeHtml(room.name)}</strong>
                <span>${escapeHtml(room.description || "暂无说明")}</span>
              </div>
              <button type="button" data-copy-invite="${escapeHtml(room.invite_code)}">${escapeHtml(room.invite_code)}</button>
              <button type="button" data-open-room="${escapeHtml(room.id)}">进入房间</button>
              <em>${room.member_count || 0} 人</em>
            </article>
          `,
        )
        .join("")
    : '<div class="history-empty">还没有项目房间，先创建一个给朋友加入。</div>';
  const joinedRoomMarkup = flowState.myProjectRooms.length
    ? flowState.myProjectRooms
        .map(
          (room) => `
            <article class="project-room-item joined">
              <div>
                <strong>${escapeHtml(room.name)}</strong>
                <span>${escapeHtml(room.role || "Developer")} / ${escapeHtml(room.joined_at || "")}</span>
              </div>
              <button type="button" data-open-room="${escapeHtml(room.id)}">进入房间</button>
              <em>已加入</em>
            </article>
          `,
        )
        .join("")
    : '<div class="history-empty">你还没有加入项目房间。</div>';
  if (els.projectRoomList) {
    els.projectRoomList.innerHTML = createdRoomMarkup;
  }
  if (els.myProjectRoomList) {
    els.myProjectRoomList.innerHTML = joinedRoomMarkup;
  }
  if (els.oswMyProjectRoomList) {
    els.oswMyProjectRoomList.innerHTML = joinedRoomMarkup;
  }
  if (els.workspaceRoomSelect) {
    const activeValue = els.workspaceRoomSelect.value;
    const roomSource = flowState.myProjectRooms.length ? flowState.myProjectRooms : flowState.projectRooms;
    els.workspaceRoomSelect.innerHTML = [
      '<option value="">默认协作房间</option>',
      ...roomSource.map((room) => `<option value="${room.id}">${escapeHtml(room.name)}</option>`),
    ].join("");
    els.workspaceRoomSelect.value = activeValue;
  }
  bindInviteCopyButtons();
}

export function renderProjectRoomResult() {
  if (!els.projectRoomResult) return;
  if (!flowState.lastCreatedProjectRoom) {
    els.projectRoomResult.hidden = true;
    els.projectRoomResult.innerHTML = "";
    return;
  }
  els.projectRoomResult.hidden = false;
  els.projectRoomResult.innerHTML = `
    <div>
      <strong>${escapeHtml(flowState.lastCreatedProjectRoom.name)}</strong>
      <span>邀请码已生成，可以直接发给朋友加入项目房间。</span>
    </div>
    <button type="button" data-copy-invite="${escapeHtml(flowState.lastCreatedProjectRoom.invite_code)}">${escapeHtml(flowState.lastCreatedProjectRoom.invite_code)}</button>
  `;
  bindInviteCopyButtons();
}

export function bindInviteCopyButtons() {
  document.querySelectorAll("[data-copy-invite]").forEach((button) => {
    if (button.dataset.boundCopy === "1") return;
    button.dataset.boundCopy = "1";
    button.addEventListener("click", () => copyInviteCode(button));
  });
}

let roomEpoch = 0;
function messageRow(message) {
  return {
    id: message.id, name:message.author || "Developer", role:message.kind || "chat",
    text:message.file_name ? message.text + " (" + message.file_name + ")" : message.text,
  };
}

export async function openProjectRoom(roomId) {
  const room = [...flowState.myProjectRooms, ...flowState.projectRooms, flowState.lastCreatedProjectRoom]
    .find(item => item && String(item.id) === String(roomId));
  if (!room) return;
  const epoch = ++roomEpoch;
  flowState.activeProjectRoom = room;
  flowState.activeProjectRoomMessages = [];
  els.roomMessageForm.reset();
  els.workspaceTaskInput.value = "";
  document.getElementById("roomTaskResult").textContent = "";
  const state = document.getElementById("roomMessageState");
  state.textContent = "同步中…";
  switchView("projectRoom");
  try {
    const response = await fetch("/api/projects/rooms/" + room.id + "/messages?limit=100");
    if (!response.ok) throw new Error();
    const history = await response.json();
    if (epoch !== roomEpoch || flowState.activeProjectRoom !== room) return;
    const byId = new Map(history.map(item => [item.id,messageRow(item)]));
    for (const item of flowState.activeProjectRoomMessages) byId.set(item.id,item);
    flowState.activeProjectRoomMessages = [...byId.values()].sort((a,b) => a.id-b.id);
    state.textContent = "";
    renderRoomMessages();
  } catch {
    if (epoch === roomEpoch) state.textContent = "历史消息加载失败，请重新打开房间";
  }
}

export function renderProjectRoomPage() {
  if (!flowState.activeProjectRoom) return;
  if (els.roomPageTitle) els.roomPageTitle.textContent = flowState.activeProjectRoom.name || "项目房间";
  if (els.roomPageDesc) els.roomPageDesc.textContent = flowState.activeProjectRoom.description || "小组交流、文档沉淀和多人协同合作空间。";
  if (els.roomInviteCopyBtn) {
    els.roomInviteCopyBtn.textContent = flowState.activeProjectRoom.invite_code || "邀请码";
    els.roomInviteCopyBtn.dataset.copyInvite = flowState.activeProjectRoom.invite_code || "";
  }
  if (els.roomFacts) {
    els.roomFacts.innerHTML = `
      <div><span>房间 ID</span><strong>${escapeHtml(flowState.activeProjectRoom.id || "-")}</strong></div>
      <div><span>邀请码</span><strong>${escapeHtml(flowState.activeProjectRoom.invite_code || "-")}</strong></div>
      <div><span>成员</span><strong>${flowState.projectRooms.find(r => r.id === flowState.activeProjectRoom.id)?.member_count ?? flowState.activeProjectRoom.member_count ?? "—"} 人</strong></div>
      <div><span>状态</span><strong>LAN beta</strong></div>
    `;
  }
  renderRoomMessages();
  renderRoomOnline();
  renderRoomDoc();
  renderWorkspace();
  bindInviteCopyButtons();
}

export function renderRoomMessages() {
  if (!els.roomMessageList) return;
  els.roomMessageList.innerHTML = flowState.activeProjectRoomMessages.length
    ? flowState.activeProjectRoomMessages
        .map((item) => {
          const own = isOwnMessageName(item.name);
          return `
          <div class="room-message ${own ? "own" : "other"}">
            <strong>${escapeHtml(item.name)} <span>${escapeHtml(item.role || item.kind || "Developer")}</span></strong>
            <p>${escapeHtml(item.text)}</p>
          </div>`;
        })
        .join("")
    : '<div class="history-empty">还没有消息，先发一个想法。</div>';
  els.roomMessageList.scrollTop = els.roomMessageList.scrollHeight;
}

export function appendProjectRoomRealtimeMessage(message) {
  if (!message) return;
  const exists = flowState.activeProjectRoomMessages.some((item) => String(item.id || "") === String(message.id || ""));
  if (exists) return;
  flowState.activeProjectRoomMessages.push(messageRow(message));
  flowState.activeProjectRoomMessages.splice(0, Math.max(0, flowState.activeProjectRoomMessages.length - 160));
  renderRoomMessages();
}

export function renderRoomOnline() {
  if (!els.roomOnlineList) return;
  const peers = flowState.publicWorldOnlinePeers;
  els.roomOnlineList.innerHTML = peers
    .map((item) => `<div><i style="--avatar:#21d6e7">${escapeHtml(avatarInitial(item.name))}</i><span><strong>${escapeHtml(item.name)}</strong><em>${escapeHtml(item.role || "Developer")}</em></span></div>`)
    .join("");
}

function draftKey() {
  return "qf.room." + flowState.currentUser?.id + "." + flowState.activeProjectRoom.id;
}

export function renderRoomDoc() {
  const key = draftKey();
  let doc = projectRoomDocs[key];
  try { doc ||= JSON.parse(localStorage.getItem(key)); } catch { /* ignore invalid draft */ }
  els.roomDocTitle.value = doc?.title || flowState.activeProjectRoom.name;
  els.roomDocContent.value = doc?.content || "";
  els.roomDocState.textContent = doc ? "已恢复本机草稿" : "仅保存在此设备";
}

export function saveRoomDoc() {
  if (!flowState.activeProjectRoom) return;
  const key = draftKey();
  const doc = {title:els.roomDocTitle.value,content:els.roomDocContent.value};
  projectRoomDocs[key] = doc;
  try {
    localStorage.setItem(key, JSON.stringify(doc));
    els.roomDocState.textContent = "已保存到本机";
  } catch { els.roomDocState.textContent = "保存失败，请检查本机存储"; }
}

export async function submitRoomMessage(event) {
  event.preventDefault();
  if (!requireDeveloperLogin() || !flowState.activeProjectRoom) return;
  const epoch = roomEpoch;
  const text = els.roomMessageInput.value.trim();
  const file = els.roomFileInput.files[0];
  if (!text && !file) return;
  const state = document.getElementById("roomMessageState");
  const button = event.currentTarget.querySelector("button");
  if (button.disabled) return;
  button.disabled = true;
  state.textContent = "发送中…";
  try {
    const response = await fetch("/api/projects/rooms/" + flowState.activeProjectRoom.id + "/messages", {
      method:"POST", headers:{"Content-Type":"application/json", ...authHeaders()},
      body:JSON.stringify({kind:els.roomMessageKind.value, text, file_name:file?.name}),
    });
    if (!response.ok) throw new Error();
    const message = await response.json();
    if (epoch !== roomEpoch || !flowState.activeProjectRoom) return;
    appendProjectRoomRealtimeMessage(message);
    if (els.roomMessageInput.value.trim() === text) els.roomMessageInput.value = "";
    if (els.roomFileInput.files[0] === file) els.roomFileInput.value = "";
    state.textContent = file ? "仅记录文件名，未上传文件内容" : "";
  } catch {
    if (epoch === roomEpoch) state.textContent = "发送失败，内容已保留";
  } finally { button.disabled = false; }
}

export async function copyInviteCode(button) {
  const code = button.dataset.copyInvite || "";
  if (!code) return;
  try {
    await navigator.clipboard?.writeText(code);
    button.textContent = "已复制";
  } catch {
    button.textContent = code;
  }
  window.setTimeout(() => (button.textContent = code), 1000);
}

let roomListVersion = 0;
export async function loadProjectRooms() {
  const version = ++roomListVersion;
  const token = flowState.authToken;
  async function list(url, headers) {
    const response = await fetch(url, { headers });
    if (!response.ok) throw new Error();
    return response.json();
  }
  const [rooms, mine] = await Promise.all([
    list("/api/projects/rooms").catch(() => null),
    token ? list("/api/projects/my", authHeaders()).catch(() => null) : [],
  ]);
  if (version !== roomListVersion || token !== flowState.authToken) return;
  if (rooms) flowState.projectRooms = rooms;
  if (mine) flowState.myProjectRooms = mine;
  renderProjectRooms();
  if (flowState.currentUser && document.body.classList.contains("profile-mode")) {
    renderProfile();
  }
}

export async function createProjectRoom(event) {
  event.preventDefault();
  if (!requireDeveloperLogin()) return;
  const name = els.projectRoomName?.value.trim() || "";
  if (!name) return;
  await createProjectRoomFromValues(name, els.projectRoomDesc?.value.trim() || "", {
    nameInput: els.projectRoomName,
    descInput: els.projectRoomDesc,
  });
}

export async function createOpenSourceProjectRoom(event) {
  event.preventDefault();
  if (!requireDeveloperLogin()) return;
  const name = els.oswProjectRoomName?.value.trim() || "";
  if (!name) return;
  await createProjectRoomFromValues(name, els.oswProjectRoomDesc?.value.trim() || "", {
    nameInput: els.oswProjectRoomName,
    descInput: els.oswProjectRoomDesc,
  });
}

export async function createProjectRoomFromValues(name, description, options = {}) {
  const form = options.nameInput.form;
  const button = form.querySelector("button[type=submit],button:not([type])");
  if (button.disabled) return;
  const status = form.querySelector("output") || form.appendChild(document.createElement("output"));
  status.textContent = "正在创建…";
  button.disabled = true;
  const token = flowState.authToken;
  try {
    const response = await fetch("/api/projects/rooms", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({ name, description }),
    });
    const room = await response.json();
    if (token !== flowState.authToken) return;
    if (!response.ok) {
      status.textContent = room.detail || "创建失败，请重试";
      return;
    }
    flowState.lastCreatedProjectRoom = room;
    options.nameInput.value = "";
    if (options.descInput) options.descInput.value = "";
    status.textContent = "";
    await loadProjectRooms();
    if (token === flowState.authToken) openProjectRoom(room.id);
  } catch {
    status.textContent = "无法确认创建结果，请刷新房间列表";
  } finally {
    button.disabled = false;
  }
}

export async function joinProjectRoom(event) {
  event.preventDefault();
  if (!requireDeveloperLogin()) return;
  const inviteCode = els.projectInviteInput?.value.trim() || "";
  await joinProjectByInvite(inviteCode, {
    input: els.projectInviteInput,
    status: null,
    source: "开发者管理中心",
  });
}

export async function joinOpenSourceProject(event) {
  event.preventDefault();
  if (!requireDeveloperLogin()) return;
  const inviteCode = els.oswInviteInput?.value.trim() || "";
  await joinProjectByInvite(inviteCode, {
    input: els.oswInviteInput,
    status: els.oswJoinResult,
    source: "开源世界",
  });
}

export async function joinProjectByInvite(inviteCode, options = {}) {
  if (!inviteCode) return;
  const status = options.status;
  if (status) status.textContent = "正在验证邀请码...";
  try {
    const response = await fetch("/api/projects/join", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({ invite_code: inviteCode }),
    });
    if (!response.ok) {
      if (status) status.textContent = "邀请码无效或后端暂时不可用。";
      addLog("加入项目失败", options.source || "Project");
      return;
    }
    const data = await response.json();
    if (options.input) options.input.value = "";
    if (status) status.textContent = `已加入《${data.room?.name || inviteCode}》，正在进入项目房间。`;
    await loadProjectRooms();
    renderWorkspace();
    openProjectRoom(data.room?.id);
  } catch {
    if (status) status.textContent = "网络不稳定，加入项目请求没有成功。";
    addLog("加入项目请求失败，请检查后端或远程 Relay。", options.source || "Project");
  }
}
