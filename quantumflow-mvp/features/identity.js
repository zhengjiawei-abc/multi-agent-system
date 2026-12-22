import { AUTH_REMEMBER_KEY, AUTH_SESSION_KEY, agents, collaboratorClientId, flowState, openWorldRepos, publicChatMessages } from "./state.js";
import { els } from "./dom.js";
import { statusLabel } from "./agents.js";
import { agentById } from "./dashboard.js";
import { avatarInitial, isNameOnline, isOwnMessageName, onlineRoleForName } from "./admin.js";
import { switchView } from "./navigation.js";
import { escapeHtml } from "./desktop.js";

export function authHeaders() {
  return flowState.authToken ? { Authorization: `Bearer ${flowState.authToken}` } : {};
}

export function inferAuthChannel(target) {
  return String(target || "").includes("@") ? "email" : "phone";
}

export function setAuthStatus(message, tone = "") {
  if (!els.authStatus) return;
  els.authStatus.textContent = message;
  els.authStatus.dataset.tone = tone;
}

export function syncLoginSystemName() {
  if (!els.loginSubmitBtn) return;
  const systemName = String(els.pageTitle?.textContent || "QuantumFlow Agent Mesh").trim();
  els.loginSubmitBtn.textContent = `进入 ${systemName}`;
}

export function showAuthView(view = "login", push = true) {
  const panels = {
    login: els.loginPanel,
    register: els.registerPanel,
    forgot: els.forgotPanel,
  };
  if (view === "login") document.getElementById("localLogin").hidden = !document.getElementById("localStart").hidden;
  const target = panels[view] ? view : "login";
  Object.entries(panels).forEach(([key, panel]) => panel?.classList.toggle("active", key === target));
  els.authShell?.classList.add("active");
  els.authShell?.setAttribute("aria-hidden", "false");
  document.body.classList.add("auth-mode");
  if (push && location.protocol !== "file:") {
    const path = target === "forgot" ? "/forgot-password" : `/${target}`;
    history.replaceState(null, "", path);
  }
}

export function hideAuthShell() {
  els.authShell?.classList.remove("active");
  els.authShell?.setAttribute("aria-hidden", "true");
  document.body.classList.remove("auth-mode");
  if (isAuthRoute()) {
    if (location.protocol !== "file:") history.replaceState(null, "", "/war-room");
  }
}

export function enterDefaultAfterAuth() {
  const targetView = flowState.pendingAuthView || flowState.currentView || "warRoom";
  flowState.pendingAuthView = "";
  hideAuthShell();
  switchView(targetView);
}

export function isAuthRoute(pathname = location.pathname) {
  return pathname.includes("login") || pathname.includes("register") || pathname.includes("forgot-password");
}

export function enforceLoginGate() {
  if (flowState.currentUser) return false;
  flowState.pendingAuthView = viewFromPath() || flowState.currentView || "warRoom";
  showAuthView(location.pathname.includes("register") ? "register" : location.pathname.includes("forgot-password") ? "forgot" : "login", false);
  return true;
}

export function viewFromPath(pathname = location.pathname) {
  if (pathname.includes("runtime-environment")) return "runtimeEnvironment";
  if (pathname.includes("admin")) return "developerAdmin";
  if (pathname.includes("open-source")) return "openSourceWorld";
  if (pathname.includes("platform")) return "community";
  if (pathname.includes("profile")) return "profile";
  if (pathname.includes("project-room")) return "projectRoom";
  return "warRoom";
}

export function todayKey() {
  return new Date().toISOString().slice(0, 10);
}

export function loadRememberedLogin() {
  let remembered = {};
  try {
    remembered = JSON.parse(localStorage.getItem(AUTH_REMEMBER_KEY) || "{}");
  } catch {
    remembered = {};
  }
  if (els.loginAccount && remembered.account) els.loginAccount.value = remembered.account;
  if (els.rememberAccount) els.rememberAccount.checked = remembered.rememberAccount !== false;
  saveRememberedLogin(remembered.account || "");
}

export function saveRememberedLogin(account) {
  const rememberAccount = Boolean(els.rememberAccount?.checked);
  const payload = {rememberAccount, account: rememberAccount ? account : ""};
  localStorage.setItem(AUTH_REMEMBER_KEY, JSON.stringify(payload));
}

export function readStoredAuthSession() {
  try {
    const session = JSON.parse(localStorage.getItem(AUTH_SESSION_KEY) || "{}");
    if (session.date !== todayKey() || !session.token || !session.user) {
      localStorage.removeItem(AUTH_SESSION_KEY);
      return null;
    }
    return session;
  } catch {
    localStorage.removeItem(AUTH_SESSION_KEY);
    return null;
  }
}

export function storeAuthSession(token, user) {
  flowState.authToken = token || flowState.authToken;
  flowState.currentUser = user || flowState.currentUser;
  if (flowState.authToken && flowState.currentUser && !flowState.currentUser.temporary) {
    localStorage.setItem(AUTH_SESSION_KEY, JSON.stringify({ token: flowState.authToken, user: flowState.currentUser, date: todayKey() }));
  }
  if (flowState.currentUser?.display_name) {
    flowState.collaboratorName = flowState.currentUser.display_name;
    localStorage.setItem("qfDisplayName", flowState.collaboratorName);
  }
  updateAuthChrome();
  sendHello();
}

export function updateAuthChrome() {
  document.dispatchEvent(new Event("review-user"));
  if (!els.authUserBtn) return;
  if (flowState.currentUser) {
    const name = flowState.currentUser.display_name || flowState.currentUser.username || "Developer";
    els.authUserBtn.textContent = name;
    els.authUserBtn.title = "查看用户信息";
    els.authUserBtn.classList.add("logged-in");
  } else {
    els.authUserBtn.textContent = "登录 / 注册";
    els.authUserBtn.removeAttribute("title");
    els.authUserBtn.classList.remove("logged-in");
  }
}

export function isFounderUser(user = flowState.currentUser) {
  const role = String(user?.role || "").trim().toLowerCase();
  const title = String(user?.title || "").trim().toLowerCase();
  return Boolean(user?.founder) || role === "founder" || title === "创始人" || title === "founder";
}

export function displayRoleLabel(role, user = flowState.currentUser) {
  if (isFounderUser(user)) return "创始人";
  return role || "Developer";
}

export function renderProfile() {
  if (!flowState.currentUser) {
    setAuthStatus("请先登录后查看用户页。", "warn");
    showAuthView("login", false);
    return;
  }
  const name = flowState.currentUser.display_name || flowState.currentUser.username || "Developer";
  const founder = isFounderUser(flowState.currentUser);
  const rawRole = flowState.currentUser.role || onlineRoleForName(name) || "Developer";
  const syncedRole = displayRoleLabel(rawRole, flowState.currentUser);
  const syncedStatus = isNameOnline(name) ? "online" : flowState.currentUser.status || "active";
  if (els.profileAvatar) els.profileAvatar.textContent = avatarInitial(name);
  if (els.profileName) els.profileName.textContent = name;
  if (els.profileMeta) els.profileMeta.innerHTML = `${escapeHtml(syncedRole)} / ${escapeHtml(syncedStatus)}${founder ? '<b class="founder-title-badge">Founder</b>' : ""}`;
  const form = els.profileForm;
  if (form.dataset.owner !== String(flowState.currentUser.id) || !form.dataset.dirty) {
    form.dataset.owner = String(flowState.currentUser.id);
    delete form.dataset.dirty;
    els.profileUsername.value = flowState.currentUser.username || "";
    els.profileEmail.value = flowState.currentUser.email || "";
    els.profilePhone.value = flowState.currentUser.phone || "";
  }
  form.oninput = () => {
    form.dataset.dirty = "1";
    els.profileSaveState.textContent = "尚未保存";
  };
  const roomCount = flowState.myProjectRooms.length;
  const commentCount = flowState.liveComments.filter((item) => isOwnMessageName(item.name)).length;
  const publicCount = publicChatMessages.filter((item) => isOwnMessageName(item.name)).length;
  if (els.profileSideMetrics) {
    els.profileSideMetrics.innerHTML = `
      <div><strong>${roomCount}</strong><span>项目房间</span></div>
      <div><strong>${commentCount + publicCount}</strong><span>协作发言</span></div>
    `;
  }
  if (els.profileOverviewGrid) {
    els.profileOverviewGrid.innerHTML = `
      <article><span>角色</span><strong>${escapeHtml(syncedRole)}</strong><em>当前权限</em></article>
      <article><span>状态</span><strong>${escapeHtml(syncedStatus)}</strong><em>实时在线状态</em></article>
      <article><span>项目</span><strong>${roomCount}</strong><em>已加入房间</em></article>
      <article><span>消息</span><strong>${commentCount + publicCount}</strong><em>本地协作记录</em></article>
      ${
        founder
          ? `<article class="founder-privilege-card"><span>Founder Privilege</span><strong>系统创始人</strong><em>永久全权限 / 不可降级 / 最终 Owner 门禁</em></article>`
          : ""
      }
    `;
  }
  renderProfileAgentRuntime();
  if (els.profileFacts) {
    els.profileFacts.innerHTML = `
      <div><span>用户 ID</span><strong>${escapeHtml(flowState.currentUser.id || "-")}</strong></div>
      <div><span>用户名</span><strong>${escapeHtml(flowState.currentUser.username || "-")}</strong></div>
      <div><span>显示名称</span><strong>${escapeHtml(flowState.currentUser.display_name || "-")}</strong></div>
      <div><span>邮箱</span><strong>${escapeHtml(flowState.currentUser.email || "未绑定")}</strong></div>
      <div><span>手机</span><strong>${escapeHtml(flowState.currentUser.phone || "未绑定")}</strong></div>
      <div><span>账号角色</span><strong>${escapeHtml(syncedRole)}</strong></div>
      ${founder ? '<div><span>专属头衔</span><strong>创始人 Founder</strong></div>' : ""}
      ${founder ? '<div><span>Founder 特权</span><strong>全权限、成员管理、接口注册、系统 Owner 覆盖权</strong></div>' : ""}
      <div><span>实时状态</span><strong>${escapeHtml(syncedStatus)}</strong></div>
      <div><span>创建时间</span><strong>${escapeHtml(flowState.currentUser.created_at || "-")}</strong></div>
      <div><span>最近登录</span><strong>${escapeHtml(flowState.currentUser.last_login_at || "刚刚")}</strong></div>
    `;
  }
  if (els.profileRoomList) {
    els.profileRoomList.innerHTML = flowState.myProjectRooms.length
      ? flowState.myProjectRooms
          .map(
            (room) => `
            <article>
              <div><strong>${escapeHtml(room.name)}</strong><span>${escapeHtml(room.description || "暂无说明")}</span></div>
              <button type="button" data-open-room="${Number(room.id)}">打开房间 ↗</button>
            </article>
          `,
          )
          .join("")
      : '<div class="profile-empty">还没有加入项目房间，可以去协作空间的项目房间创建或输入邀请码加入。</div>';
  }
  if (els.profileActivityList) {
    const activities = [
      ...flowState.liveComments.filter((item) => isOwnMessageName(item.name)).slice(-4).map((item) => ({ title: "代码区建议", text: item.text, meta: `${item.votes || 0} 票` })),
      ...publicChatMessages.filter((item) => isOwnMessageName(item.name)).slice(-4).map((item) => ({ title: "公开聊天", text: item.text, meta: item.role || "源文明" })),
    ].slice(-6).reverse();
    els.profileActivityList.innerHTML = activities.length
      ? activities
          .map(
            (item) => `
            <article>
              <strong>${escapeHtml(item.title)}</strong>
              <p>${escapeHtml(item.text)}</p>
              <em>${escapeHtml(item.meta)}</em>
            </article>
          `,
          )
          .join("")
      : '<div class="profile-empty">暂无协作记录。你在代码区、公开聊天或项目房间里的发言会显示在这里。</div>';
  }
  if (els.profileRepoList) {
    els.profileRepoList.innerHTML = openWorldRepos
      .map((repo) => {
        const fileCount = Object.keys(repo.files || {}).length;
        return `
          <article class="profile-repo-card">
            <div>
              <strong>${escapeHtml(repo.name)}</strong>
              <p>${escapeHtml(repo.desc)}</p>
            </div>
            <div class="profile-repo-meta">
              <span>${escapeHtml(repo.lang)}</span>
              <span>${fileCount} files</span>
            </div>
          </article>
        `;
      })
      .join("");
  }
}

export function renderProfileAgentRuntime() {
  els.profileAgentRuntimeList.replaceChildren(...agents.map(agent => {
    const row = document.createElement("article");
    row.className = "suite-row";
    const label = document.createElement("strong");
    label.textContent = agent.name + " · " + (statusLabel(agent.status) || "待命");
    const activity = document.createElement("span");
    activity.textContent = agent.activity || "等待分工";
    row.append(label,activity);
    if (agent.artifactId) {
      const file = document.createElement("button");
      file.dataset.artifact = agent.artifactId;
      file.dataset.run = agent.currentTaskId || "";
      file.dataset.role = agent.id;
      file.textContent = "查看产物 ↗";
      row.append(file);
    }
    return row;
  }));
}

export function formatTokenCount(value) {
  const number = Math.max(0, Math.round(Number(value) || 0));
  if (number >= 1000000) return `${(number / 1000000).toFixed(1)}M`;
  if (number >= 1000) return `${(number / 1000).toFixed(1)}K`;
  return String(number);
}

export function switchProfileTab(tab = "overview") {
  const next = ["overview", "repositories", "projects", "activity", "personal"].includes(tab) ? tab : "overview";
  document.querySelectorAll("[data-profile-tab]").forEach((button) => {
    button.classList.toggle("active", button.dataset.profileTab === next);
  });
  document.querySelectorAll("[data-profile-panel]").forEach((panel) => {
    panel.classList.toggle("active", panel.dataset.profilePanel === next);
  });
}

export async function sendAuthCode(targetInput, purpose, button, codeInput) {
  const target = targetInput?.value.trim() || "";
  if (!target) {
    setAuthStatus("请先填写邮箱或手机号。", "warn");
    return;
  }
  if (button.disabled) return;
  button.disabled = true;
  button.textContent = "发送中…";
  if (codeInput) codeInput.value = "";
  try {
    const response = await fetch("/api/auth/request-code", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target, channel: inferAuthChannel(target), purpose }),
    });
    if ([404,405].includes(response.status)) throw Error("请先更新并重启后端，旧版无法发送验证码。");
    const data = await response.json();
    if (!response.ok || !data.ok) throw Error(data.detail || "验证码发送失败");
    const channel = data.channel === "phone" ? "短信" : "邮件";
    setAuthStatus(`${channel}服务已受理，请查收 ${data.target} 的验证码，5 分钟内有效。`, "ok");
    codeInput?.focus();
    const end = Date.now() + 60000;
    const tick = () => {
      const left = Math.ceil((end - Date.now()) / 1000);
      button.textContent = left > 0 ? `${left} 秒后重发` : "重新发送";
      button.disabled = left > 0;
      if (left > 0) setTimeout(tick, 1000);
    };
    tick();
  } catch (error) {
    setAuthStatus(error.message || "验证码发送失败。", "warn");
    button.disabled = false;
    button.textContent = "发送验证码";
  }
}

export async function submitLogin(event) {
  event.preventDefault();
  const account = els.loginAccount?.value.trim() || "";
  const password = els.loginPassword?.value || "";
  try {
    const response = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ account, password }),
    });
    const data = await response.json();
    if (response.status === 405 || response.status === 404) throw new Error("本地登录接口不可用，请检查后端服务。");
    if (response.status === 401) throw new Error("账号或密码不正确，请重新输入。");
    if (!response.ok) throw new Error(data.detail || "登录失败");
    saveRememberedLogin(account);
    els.loginPassword.value = "";
    storeAuthSession(data.token, data.user);
    setAuthStatus("登录成功，已进入 QuantumFlow 测试版。", "ok");
    enterDefaultAfterAuth();
  } catch (error) {
    setAuthStatus(error.message || "登录失败。", "warn");
  }
}

export async function submitRegister(event) {
  event.preventDefault();
  const target = els.registerTarget?.value.trim() || "";
  const body = {
    username: els.registerUsername?.value.trim() || "",
    display_name: els.registerDisplayName?.value.trim() || "",
    password: els.registerPassword?.value || "",
    code: els.registerCode?.value.trim() || "",
    email: target.includes("@") ? target : "",
    phone: target.includes("@") ? "" : target,
  };
  try {
    const response = await fetch("/api/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "注册失败");
    storeAuthSession(data.token, data.user);
    setAuthStatus("注册成功，已自动登录。", "ok");
    enterDefaultAfterAuth();
  } catch (error) {
    setAuthStatus(error.message || "注册失败。", "warn");
  }
}

export async function submitForgotPassword(event) {
  event.preventDefault();
  try {
    const response = await fetch("/api/auth/reset-password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        target: els.forgotTarget?.value.trim() || "",
        code: els.forgotCode?.value.trim() || "",
        new_password: els.forgotPassword?.value || "",
      }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "重置失败");
    setAuthStatus("密码已重置，可以重新登录。", "ok");
    showAuthView("login");
  } catch (error) {
    setAuthStatus(error.message || "重置失败。", "warn");
  }
}

export async function submitProfile(event) {
  event.preventDefault();
  if (!flowState.currentUser) return;
  const username = els.profileUsername?.value.trim() || flowState.currentUser.username || "";
  const email = els.profileEmail?.value.trim() || "";
  const phone = els.profilePhone?.value.trim() || "";
  const validationError =
    !/^[a-zA-Z0-9_.-]{3,32}$/.test(username)
      ? "用户名只能包含字母、数字、下划线、点或短横线，长度 3-32 位。"
      : email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)
        ? "邮箱格式不正确。"
        : phone && !/^\+?\d[\d\s-]{5,20}$/.test(phone)
          ? "手机号格式不正确。"
          : "";
  if (validationError) {
    if (els.profileSaveState) {
      els.profileSaveState.textContent = validationError;
      els.profileSaveState.dataset.tone = "warn";
    }
    setAuthStatus(validationError, "warn");
    return;
  }
  const token = flowState.authToken;
  const form = els.profileForm;
  if (form.dataset.saving) return;
  form.dataset.saving = "1";
  els.profileSaveState.textContent = "正在保存…";
  try {
    const response = await fetch("/api/auth/profile", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({ username, email, phone }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "保存失败");
    if (token !== flowState.authToken) return;
    storeAuthSession(token, data.user);
    const changed = els.profileUsername.value.trim() !== username || els.profileEmail.value.trim() !== email || els.profilePhone.value.trim() !== phone;
    if (!changed) delete form.dataset.dirty;
    renderProfile();
    updateAuthChrome();
    setAuthStatus("用户资料已保存。", "ok");
    if (els.profileSaveState) {
      els.profileSaveState.textContent = changed ? "还有未保存的更改" : "已同步";
      els.profileSaveState.dataset.tone = "ok";
    }
  } catch (error) {
    if (token !== flowState.authToken) return;
    const message = error.message || "同步失败，请稍后重试。";
    setAuthStatus(`资料未同步：${message}`, "warn");
    if (els.profileSaveState) {
      els.profileSaveState.textContent = `未同步：${message}`;
      els.profileSaveState.dataset.tone = "warn";
    }
  } finally { delete form.dataset.saving; }
}

export function openProfileEditor() {
  if (!flowState.currentUser) {
    showAuthView("login", false);
    return;
  }
  switchProfileTab("personal");
  window.setTimeout(() => els.profileUsername?.focus(), 0);
}

export async function logout() {
  document.dispatchEvent(new Event("clear-connections"));
  flowState.activeProjectRoom = null;
  flowState.myProjectRooms = [];
  flowState.activeProjectRoomMessages = [];
  delete els.profileForm.dataset.dirty;
  els.profileForm.reset();
  els.profileSaveState.textContent = "";
  if (flowState.authToken) {
    await fetch(flowState.currentUser?.temporary ? "/api/auth/key/logout" : "/api/auth/logout", { method: "POST", headers: authHeaders() }).catch(() => {});
  }
  flowState.authToken = "";
  flowState.currentUser = null;
  localStorage.removeItem(AUTH_SESSION_KEY);
  updateAuthChrome();
  sendHello();
  setAuthStatus("已退出登录。", "ok");
  showAuthView("login");
}

export async function restoreAuthSession() {
  loadRememberedLogin();
  const storedSession = readStoredAuthSession();
  if (storedSession) {
    flowState.authToken = storedSession.token;
    flowState.currentUser = storedSession.user;
    updateAuthChrome();
    hideAuthShell();
  }
  updateAuthChrome();
  if (!flowState.authToken) {
    enforceLoginGate();
    return;
  }
  try {
    const response = await fetch("/api/auth/me", { headers: authHeaders() });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "session expired");
    storeAuthSession(flowState.authToken, data.user);
  } catch {
    flowState.authToken = "";
    flowState.currentUser = null;
    localStorage.removeItem(AUTH_SESSION_KEY);
    updateAuthChrome();
    enforceLoginGate();
  }
}

export function sendHello() {
  if (!flowState.socket || flowState.socket.readyState !== WebSocket.OPEN) return;
  flowState.socket.send(
    JSON.stringify({
      command: "hello",
      client_id: flowState.currentUser ? `user-${flowState.currentUser.id}` : collaboratorClientId,
      name: flowState.currentUser?.display_name || flowState.collaboratorName,
      role: flowState.currentUser?.role || "Developer",
    }),
  );
}

export function requireDeveloperLogin() {
  if (flowState.currentUser) return true;
  setAuthStatus("请先登录或注册测试账号，再进入联机开发协作。", "warn");
  showAuthView("login");
  return false;
}
