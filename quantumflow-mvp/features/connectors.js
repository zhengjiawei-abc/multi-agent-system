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
  target.classList.remove("active");
  target.setAttribute("aria-hidden", "true");
}

export function deliveryProof(item) {
  const result = item.result || {};
  if (item.status === "dry_run") return "模拟发送，未触达飞书";
  if (item.status === "sent") {
    const code = result.json?.code;
    const msg = result.json?.msg || result.json?.message || result.proof || "飞书服务器已接收";
    return `HTTP ${result.status || 200} 路 code ${code ?? "ok"} 路 ${msg}`;
  }
  if (item.status === "failed") return result.reason || result.response || "发送失败";
  return item.created_at;
}

export async function loadConnectorConfig() {
  if (!els.connectorConfigState || !flowState.backendConnected) return;
  try {
    const response = await fetch("/api/connectors/config");
    const config = await response.json();
    els.connectorConfigState.textContent = config.feishu_configured ? "飞书已配置" : "未配置";
    els.connectorConfigState.classList.toggle("configured", Boolean(config.feishu_configured));
    if (config.feishu_configured && els.feishuWebhookInput) {
      els.feishuWebhookInput.placeholder = "已保存飞书 Webhook，可直接发送测试";
    }
  } catch {
    els.connectorConfigState.textContent = "配置读取失败";
  }
}

export async function saveConnectorConfig(event) {
  event.preventDefault();
  if (!flowState.backendConnected) {
    addLog("后端未连接，无法保存飞书配置。", "System");
    return;
  }
  const webhook = els.feishuWebhookInput?.value.trim() || "";
  if (!webhook.startsWith("https://")) {
    els.connectorConfigState.textContent = "请粘贴 https Webhook";
    addLog("飞书 Webhook 格式不正确。", "System");
    return;
  }
  const response = await fetch("/api/connectors/config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ feishu_webhook_url: webhook }),
  });
  if (!response.ok) {
    els.connectorConfigState.textContent = "保存失败";
    addLog("飞书 Webhook 保存失败。", "System");
    return;
  }
  els.feishuWebhookInput.value = "";
  els.feishuWebhookInput.placeholder = "已保存飞书 Webhook，可直接发送测试";
  els.connectorConfigState.textContent = "飞书已配置";
  els.connectorConfigState.classList.add("configured");
  addLog("飞书 Webhook 已保存。", "System");
}

export async function flushOutboxQueue() {
  if (!flowState.backendConnected) {
    addLog("后端未连接，无法发送通知队列。", "System");
    return;
  }
  els.flushOutboxBtn.disabled = true;
  els.flushOutboxBtn.textContent = "发送中";
  try {
    const response = await fetch("/api/connectors/flush-outbox", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ limit: 20 }),
    });
    const data = await response.json();
    const sent = (data.results || []).filter((item) => item.status === "sent").length;
    const dryRun = (data.results || []).filter((item) => item.status === "dry_run").length;
    const failed = (data.results || []).filter((item) => item.status === "failed").length;
    addLog(`通知队列已处理：sent ${sent} / dry-run ${dryRun} / failed ${failed}`, "System");
    if ((data.processed || 0) === 0) addLog("通知队列为空。可以先点“发送测试”验证飞书。", "System");
    if (sent > 0) addLog("飞书服务器已返回接收成功。", "System");
    if (dryRun > 0) addLog("当前是 dry-run，没有真正发到飞书。", "System");
    if (failed > 0) addLog("有通知发送失败，请查看通知队列的失败原因。", "System");
    loadOutbox();
  } catch {
    addLog("通知队列发送失败。", "System");
  } finally {
    els.flushOutboxBtn.disabled = false;
    els.flushOutboxBtn.textContent = "发送队列";
  }
}

export async function sendFeishuTest() {
  if (!flowState.backendConnected) {
    addLog("后端未连接，无法发送飞书测试。", "System");
    return;
  }
  els.testFeishuBtn.disabled = true;
  els.testFeishuBtn.textContent = "测试中";
  try {
    const response = await fetch("/api/connectors/test-feishu", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: "QuantumFlow 飞书连接测试：如果你看到这条消息，说明机器人已收到。" }),
    });
    const result = await response.json();
    if (result.status === "sent") {
      addLog("飞书测试消息已发送，飞书服务器已接收。", "System");
    } else if (result.status === "dry_run") {
      addLog("飞书测试仍是 dry-run：请先保存真实 Webhook。", "System");
    } else {
      addLog(`飞书测试失败：${result.result?.reason || result.result?.response || "未知错误"}`, "System");
    }
    loadOutbox();
  } catch {
    addLog("飞书测试发送失败。", "System");
  } finally {
    els.testFeishuBtn.disabled = false;
    els.testFeishuBtn.textContent = "发送测试";
  }
}

export async function sendManualFeishu(event) {
  event.preventDefault();
  if (!flowState.backendConnected) {
    addLog("后端未连接，无法手动发送飞书消息。", "System");
    return;
  }
  const input = event.currentTarget.querySelector("input");
  const text = input.value.trim();
  if (!text) {
    addLog("请输入要发送到飞书的内容。", "System");
    return;
  }
  const button = event.currentTarget.querySelector("button");
  button.disabled = true;
  button.textContent = "发送中";
  try {
    const response = await fetch("/api/connectors/send-feishu", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
    const result = await response.json();
    if (result.status === "sent") {
      addLog("手动飞书消息已发送，飞书服务器已接收。", "System");
      if (input.value.trim() === text) input.value = "";
    } else if (result.status === "dry_run") {
      addLog("手动飞书消息是 dry-run：请先保存真实 Webhook。", "System");
    } else {
      addLog(`手动飞书消息失败：${result.result?.reason || result.result?.response || "未知错误"}`, "System");
    }
    loadOutbox();
  } catch {
    addLog("手动飞书消息发送失败。", "System");
  } finally {
    button.disabled = false;
    button.textContent = "发送";
  }
}

export async function sendBotChat(event) {
  event.preventDefault();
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
  appendBotChatItem("inbound", "你 / 飞书", text);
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
