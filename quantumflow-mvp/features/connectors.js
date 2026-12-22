import { flowState } from "./state.js";
import { els } from "./dom.js";
import { renderCommunity } from "./repositories.js";
import { renderCaptainVotes, switchOpenWorldPanel } from "./world.js";
import { addLog } from "./dashboard.js";
import { loadBotMessages, loadCodeArtifacts, loadIssues, loadOutbox, loadPatchHistory } from "./activity.js";

export function openBotChatWindow() {
  els.feishuChatWindow?.classList.add("active");
  els.feishuChatWindow?.setAttribute("aria-hidden", "false");
  loadBotMessages();
  window.setTimeout(() => els.botChatInput?.focus(), 80);
}

export function closeBotChatWindow() {
  els.feishuChatWindow?.classList.remove("active");
  els.feishuChatWindow?.setAttribute("aria-hidden", "true");
}

export function openToolWindow(id) {
  const panelMap = {
    governanceWindow: "governancePanel",
    recordsWindow: "recordsPanel",
    notificationWindow: "notificationsPanel",
    repositoriesWindow: "repositoriesPanel",
    issuesWindow: "issuesPanel",
    connectorsWindow: "connectorsPanel",
  };
  if (panelMap[id]) {
    closeAllToolWindows();
    switchOpenWorldPanel(panelMap[id]);
    return;
  }
  const target = document.getElementById(id);
  if (!target) return;
  target.classList.add("active");
  target.setAttribute("aria-hidden", "false");
  if (id === "governanceWindow") renderCaptainVotes();
  if (id === "recordsWindow") loadPatchHistory();
  if (id === "notificationWindow") {
    loadConnectorConfig();
    loadOutbox();
  }
}

export function closeAllToolWindows() {
  document.querySelectorAll(".floating-tool-window.active").forEach((item) => {
    item.classList.remove("active");
    item.setAttribute("aria-hidden", "true");
  });
}

export function closeToolWindow(id) {
  const target = document.getElementById(id);
  if (!target) return;
  if (target instanceof HTMLDialogElement) return target.close();
  target.classList.remove("active");
  target.setAttribute("aria-hidden", "true");
}

const channels = {feishu:"飞书", wecom:"企业微信"};
const by = id => document.getElementById(id);
const forms = () => [...document.querySelectorAll("form[data-hook]")];
let config = {};
let revision = 0;

export function deliveryProof(item) {
  if (item.status === "local") return "本地处理";
  if (item.status === "dry_run") return "历史模拟记录 · 未发送";
  if (item.status === "sent") return "平台已接收";
  if (item.status === "failed") return "发送失败 · " + (item.result?.reason || "检查机器人设置");
  return "待发送";
}

async function api(action, body) {
  const res = await fetch("/api/connectors/" + action, body ? {
    method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)
  } : {cache:"no-store"});
  if (res.status === 404) throw Error("请等待队列结束，重启后端后再试。");
  const data = await res.json();
  if (!res.ok) throw Error(typeof data.detail === "string" ? data.detail : "请求失败，请检查服务。");
  return data;
}

function status(channel, text) {
  for (const node of document.querySelectorAll("[data-hook-status=" + channel + "]")) node.textContent = text;
}

function updateSend() {
  const channel = by("notifyChannel").value;
  const ready = config.version === 2 && config[channel + "_configured"];
  by("manualFeishuForm").querySelector("button").disabled = !ready;
  by("notifyResult").textContent = ready ? "消息将发送到已配置的" + channels[channel] + "群。" :
    (config.version === 2 ? "请先配置" + channels[channel] + "群机器人。" : "请检查后端版本与连接。");
}

function renderConfig(data) {
  config = data;
  const enabled = data.version === 2;
  for (const form of forms()) {
    const channel = form.dataset.hook;
    const ready = data[channel + "_configured"];
    const message = {missing:"未配置", invalid:"地址格式不正确", unreadable:"配置文件读取失败", configured:"已保存 · 可发送测试"};
    status(channel, enabled ? message[data[channel]] : "服务不可用或版本过旧，请重启后端");
    form.querySelector("button[type=submit]").disabled = !enabled;
    form.querySelector("[data-hook-test]").disabled = !enabled || !ready || !!form.querySelector("input").value;
  }
  for (const form of [els.botInlineForm,els.botChatForm]) {
    if (!form) continue;
    form.querySelector("button").disabled = !enabled;
    const input = form.querySelector("input");
    input.placeholder = enabled ? "/issue 任务、/code 开发需求、/status、/help" : "请先重启并连接新版后端";
  }
  updateSend();
}

export async function loadConnectorConfig() {
  const current = ++revision;
  const data = await api("config").catch(() => ({}));
  if (current === revision) renderConfig(data);
}

export function bindConnectors() {
  by("goHooks").onclick = () => switchOpenWorldPanel("connectorsPanel");
  by("goNotifications").onclick = () => switchOpenWorldPanel("notificationsPanel");
  by("notifyChannel").onchange = updateSend;
  for (const form of forms()) {
    const channel = form.dataset.hook;
    const input = form.querySelector("input");
    const test = form.querySelector("[data-hook-test]");
    input.oninput = () => {
      test.disabled = !!input.value || !config[channel + "_configured"] || config.version !== 2;
      if (input.value) status(channel,"保存后再测试新地址");
    };
    form.onsubmit = async event => {
      event.preventDefault();
      if (config.version !== 2) return;
      const value = input.value.trim();
      if (!value) return;
      const button = form.querySelector("button[type=submit]");
      button.disabled = input.disabled = true;
      ++revision;
      try {
        const data = await api("config", {[channel + "_webhook_url"]:value});
        input.value = "";
        by("notifyChannel").value = channel;
        renderConfig(data);
      } catch (error) { status(channel,error.message); }
      finally { button.disabled = input.disabled = false; }
    };
    test.onclick = async () => {
      test.disabled = input.disabled = true;
      status(channel,"正在发送测试…");
      try {
        const result = await api("test-" + channel, {});
        status(channel,deliveryProof(result));
        loadOutbox();
      } catch (error) { status(channel,error.message); }
      finally { test.disabled = input.disabled = false; }
    };
  }
  by("manualFeishuForm").onsubmit = async event => {
    event.preventDefault();
    const picker = by("notifyChannel"), channel = picker.value;
    const input = by("manualFeishuInput"), text = input.value.trim();
    const submit = event.currentTarget.querySelector("button");
    if (!text || submit.disabled || picker.disabled) return;
    submit.disabled = picker.disabled = true;
    by("notifyResult").textContent = "正在发送…";
    try {
      const result = await api("send-" + channel, {text});
      by("notifyResult").textContent = channels[channel] + " · " + deliveryProof(result);
      if (result.status === "sent" && input.value.trim() === text) input.value = "";
      loadOutbox();
    } catch (error) { by("notifyResult").textContent = error.message; }
    finally { submit.disabled = picker.disabled = false; }
  };
  loadConnectorConfig();
}


export async function sendBotChat(event) {
  event.preventDefault();
  if (config.version !== 2) return;
  if (!flowState.backendConnected) {
    addLog("后端未连接，无法进行 Bot 对话。", "System");
    return;
  }
  const form = event.currentTarget || els.botChatForm;
  const input = form === els.botInlineForm ? els.botInlineInput : els.botChatInput;
  const text = input?.value.trim() || "";
  if (!text) return;
  const button = form.querySelector("button");
  button.disabled = true;
  button.textContent = "处理中";
  appendBotChatItem("inbound", "你 / 本地", text);
  input.value = "";
  try {
    const response = await fetch("/api/bot/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, conversation_id: "desktop-chat", sender_id: "desktop-user" }),
    });
    const result = await response.json();
    if (response.ok) {
      addLog(`Bot 命令已处理：/${result.command}`, "System");
      const replyText = result.reply?.payload?.text || result.reply?.result?.response || "已处理。";
      const proof = result.reply?.status ? `\n\n[${result.reply.status}] ${deliveryProof(result.reply)}` : "";
      appendBotChatItem("outbound", "QuantumFlow Bot", `${replyText}${proof}`);
      await loadBotMessages();
      loadIssues();
      loadCodeArtifacts();
      loadOutbox();
      renderCommunity();
    } else {
      addLog(`Bot 对话失败：${result.detail || "未知错误"}`, "System");
      appendBotChatItem("outbound", "QuantumFlow Bot", `发送失败：${result.detail || "未知错误"}`);
    }
  } catch {
    addLog("Bot 对话请求失败。", "System");
    appendBotChatItem("outbound", "QuantumFlow Bot", "请求失败：后端暂时没有响应。");
  } finally {
    button.disabled = false;
    button.textContent = "发送";
  }
}

export function appendBotChatItem(direction, name, text) {
  const node = document.createElement("div");
  node.className = `bot-chat-item ${direction}`;
  const title = document.createElement("strong");
  title.textContent = name;
  const body = document.createElement("span");
  body.textContent = text;
  node.append(title, body);
  if (els.botChatList) els.botChatList.appendChild(node.cloneNode(true));
  if (els.botInlineList) els.botInlineList.appendChild(node);
  scrollBotChatToBottom();
}

export function scrollBotChatToBottom() {
  if (els.botChatList) els.botChatList.scrollTop = els.botChatList.scrollHeight;
  if (els.botInlineList) els.botInlineList.scrollTop = els.botInlineList.scrollHeight;
}
