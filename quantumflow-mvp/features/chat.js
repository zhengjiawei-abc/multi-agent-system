import { adminChatMessageIds, adminChatMessages, codexKnowledgeProfile, flowState, publicChatMessageIds, publicChatMessages } from "./state.js";
import { escapeHtml } from "./desktop.js";
import { els } from "./dom.js";
import { codeKey } from "./repositories.js";
import { loadRealtimeServiceStatus } from "./connection.js";
import { isCodexAssistant, renderAdminChat, renderOnlineCollaborators, renderPublicChat, repairMojibake } from "./admin.js";

export function renderLiveComments() {
  if (!els.liveComments) return;
  const comments = flowState.liveComments.filter(item => item.target_key === codeKey());
  els.adoptSuggestionBtn.disabled = !comments.some(c => c.status !== "accepted" && c.kind === "suggestion");
  els.liveComments.innerHTML = comments
    .slice(-40)
    .reverse()
    .map(
      (comment, index) => `
      <div class="comment-bubble ${index < 3 ? "fresh" : ""} ${comment.status === "accepted" ? "accepted" : ""}">
        <div class="comment-head">
          <strong>${escapeHtml(comment.name)}</strong>
          <button class="vote-suggestion" data-comment="${escapeHtml(comment.id)}">赞 ${comment.votes}</button>
        </div>
        <span>${escapeHtml(comment.text)}</span>
        ${comment.status === "accepted" ? "<em>已写入代码区</em>" : ""}
      </div>
    `,
    )
    .join("");
  if (!comments.length) els.liveComments.textContent = "当前文件还没有评论。";
  document.querySelectorAll(".vote-suggestion").forEach((button) => {
    button.addEventListener("click", () => {
      const target = flowState.liveComments.find((comment) => String(comment.id) === button.dataset.comment);
      if (!target) return;
      target.votes += 1;
      renderLiveComments();
    });
  });
  els.liveComments.scrollTo({ top: 0, behavior: "smooth" });
}

export function appendCollaborationComment(comment) {
  if (!comment) return;
  const normalized = {
    id: comment.id || Date.now(),
    name: repairMojibake(comment.name || comment.author || "Guest"),
    text: repairMojibake(comment.text || ""),
    votes: Number(comment.votes || 0),
    status: repairMojibake(comment.status || "open"),
    kind: comment.kind || "suggestion",
    target_key: repairMojibake(comment.target_key || ""),
  };
  if (normalized.kind === "admin_chat") {
    if (adminChatMessageIds.has(String(normalized.id))) return;
    if (
      isCodexAssistant(normalized.name) &&
      !String(normalized.id).startsWith("local-codex") &&
      Date.now() < flowState.suppressRemoteCodexReplyUntil
    ) {
      return;
    }
    adminChatMessageIds.add(String(normalized.id));
    adminChatMessages.push({
      name: normalized.name,
      role: normalized.target_key || "Developer",
      text: normalized.text,
    });
    adminChatMessages.splice(0, Math.max(0, adminChatMessages.length - 80));
    renderAdminChat();
    return;
  }
  if (normalized.kind === "public_chat") {
    if (publicChatMessageIds.has(String(normalized.id))) return;
    publicChatMessageIds.add(String(normalized.id));
    publicChatMessages.push({
      name: normalized.name,
      role: normalized.target_key || "开源世界",
      text: normalized.text,
    });
    publicChatMessages.splice(0, Math.max(0, publicChatMessages.length - 120));
    renderPublicChat();
    return;
  }
  if (flowState.liveComments.some((item) => String(item.id) === String(normalized.id))) return;
  flowState.liveComments.push(normalized);
  flowState.liveComments.splice(0, Math.max(0, flowState.liveComments.length - 120));
  renderLiveComments();
}

export function applyChatHistory(history = {}) {
  adminChatMessages.length = 0;
  publicChatMessages.length = 0;
  adminChatMessageIds.clear();
  publicChatMessageIds.clear();
  (history.admin_chat || []).forEach(appendCollaborationComment);
  (history.public_chat || []).forEach(appendCollaborationComment);
  renderAdminChat();
  renderPublicChat();
}

export function pushComment(name, text, kind = "suggestion", targetKey = codeKey()) {
  const payload = {
    command: "comment",
    name,
    text,
    kind,
    target_key: targetKey,
  };
  if (flowState.backendConnected && flowState.socket?.readyState === WebSocket.OPEN) {
    flowState.socket.send(JSON.stringify(payload));
    return;
  }
  appendCollaborationComment({
    id: Date.now(),
    name,
    text,
    kind,
    target_key: targetKey,
    votes: name === flowState.collaboratorName ? 1 : 0,
    status: "open",
  });
}

export function pushRealtimeChat(name, text, kind, targetKey) {
  const payload = {
    command: "chat",
    name,
    text,
    kind,
    target_key: targetKey,
  };
  if (flowState.backendConnected && flowState.socket?.readyState === WebSocket.OPEN) {
    const codexReplyCount = adminChatMessages.filter((item) => isCodexAssistant(item.name)).length;
    flowState.socket.send(JSON.stringify(payload));
    scheduleLocalCodexReply(text, kind, codexReplyCount);
    return;
  }
  appendCollaborationComment({
    id: `local-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    name,
    text,
    kind,
    target_key: targetKey,
    votes: 1,
    status: "open",
  });
  scheduleLocalCodexReply(text, kind, adminChatMessages.filter((item) => isCodexAssistant(item.name)).length);
}

export function scheduleLocalCodexReply(text, kind, previousCodexReplyCount) {
  if (kind !== "admin_chat") return;
  window.setTimeout(() => {
    const currentCodexReplyCount = adminChatMessages.filter((item) => isCodexAssistant(item.name)).length;
    if (currentCodexReplyCount <= previousCodexReplyCount) appendLocalCodexReply(text, kind);
  }, flowState.backendConnected ? 9000 : 1200);
}

export function ensureCodexAdminPresence() {
  renderOnlineCollaborators(flowState.publicWorldOnlinePeers);
}

export function appendLocalCodexReply(text, kind) {
  if (kind !== "admin_chat") return;
  const normalized = String(text || "").trim().toLowerCase();
  if (!normalized) return;
  if (!isCodexAddressed(normalized)) return;
  const cleaned = stripCodexAddressing(text);
  if (isProjectLearningRequest(cleaned)) {
    startCodexProjectLearning(cleaned);
    return;
  }
  flowState.suppressRemoteCodexReplyUntil = Date.now() + 3000;
  appendCollaborationComment({
    id: `local-codex-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    name: "Codex",
    text: codexKnowledgeReply(cleaned),
    kind: "admin_chat",
    target_key: "AI Assistant",
    votes: 0,
    status: "open",
  });
}

export function isCodexAddressed(text) {
  const normalized = String(text || "").trim().toLowerCase();
  return ["@codex", "codex", "智能助手"].some((term) => normalized.includes(term));
}

export function stripCodexAddressing(text) {
  return String(text || "")
    .replace(/@?codex/gi, "")
    .replace(/智能助手/g, "")
    .trim();
}

export function handleCodexPageOperation(text) {
  const normalized = String(text || "").trim().toLowerCase();
  if (!isCodexAddressed(normalized)) return false;
  if (["清空", "清屏", "清除", "clear"].some((term) => normalized.includes(term))) {
    clearAdminChatPage("已清空当前开发者群聊页面。后端连接时会同步清空历史。");
    syncClearRealtimeChat("admin_chat");
    return true;
  }
  if (["帮助", "help", "命令", "操作"].some((term) => normalized.includes(term))) {
    appendCodexSystemMessage("可用页面操作：@Codex 清空页面 / 清屏；@Codex 滚到底部；@Codex 滚到顶部；@Codex 刷新在线。普通消息不会触发我回答。");
    return true;
  }
  if (["底部", "到底", "bottom"].some((term) => normalized.includes(term))) {
    els.adminChatList?.scrollTo({ top: els.adminChatList.scrollHeight, behavior: "smooth" });
    appendCodexSystemMessage("已滚动到群聊底部。");
    return true;
  }
  if (["顶部", "到顶", "top"].some((term) => normalized.includes(term))) {
    els.adminChatList?.scrollTo({ top: 0, behavior: "smooth" });
    appendCodexSystemMessage("已滚动到群聊顶部。");
    return true;
  }
  if (["刷新在线", "在线列表", "online"].some((term) => normalized.includes(term))) {
    renderOnlineCollaborators(flowState.publicWorldOnlinePeers);
    loadRealtimeServiceStatus();
    appendCodexSystemMessage("已刷新在线状态。");
    return true;
  }
  return false;
}

export function clearAdminChatPage(confirmText = "") {
  adminChatMessages.length = 0;
  adminChatMessageIds.clear();
  if (confirmText) appendCodexSystemMessage(confirmText);
  else renderAdminChat();
}

export function appendCodexSystemMessage(text) {
  appendCollaborationComment({
    id: `local-codex-op-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
    name: "Codex",
    text,
    kind: "admin_chat",
    target_key: "AI Assistant",
    votes: 0,
    status: "open",
  });
}

export function syncClearRealtimeChat(kind = "admin_chat") {
  if (flowState.backendConnected && flowState.socket?.readyState === WebSocket.OPEN) {
    flowState.socket.send(JSON.stringify({ command: "clear_chat", kind }));
    return;
  }
  if (location.protocol !== "file:") {
    fetch(`/api/realtime/chat?kind=${encodeURIComponent(kind)}`, { method: "DELETE" }).catch(() => {});
  }
}

export function handleRealtimeChatCleared(data = {}) {
  if ((data.kind || "admin_chat") !== "admin_chat") return;
  clearAdminChatPage("群聊页面已清空。");
}

export function textHasAny(text, terms) {
  return terms.some((term) => text.includes(term));
}

export function isProjectLearningRequest(text) {
  const normalized = String(text || "").toLowerCase();
  return textHasAny(normalized, ["学习整个项目", "学习项目", "预训练", "训练整个项目", "项目知识库", "索引整个项目"]);
}

export async function startCodexProjectLearning(text) {
  flowState.suppressRemoteCodexReplyUntil = Date.now() + 5000;
  appendCollaborationComment({
    id: `local-codex-learning-start-${Date.now()}`,
    name: "Codex",
    text: "可以做，但这里不是重新预训练模型权重，而是把整个项目扫描成 Codex 项目知识库/RAG 索引。我现在开始读取源码、文档和数据库结构。",
    kind: "admin_chat",
    target_key: "AI Assistant",
    votes: 0,
    status: "open",
  });
  try {
    const response = await fetch("/api/codex-rag/learn-project", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ limit: 160, reason: text }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || "项目学习失败");
    appendCollaborationComment({
      id: `local-codex-learning-done-${Date.now()}`,
      name: "Codex",
      text: `项目学习完成：已索引 ${result.file_count} 个文件，写入 ${result.memory_count} 条 Codex 记忆，覆盖源码、前端页面、设计文档和 SQLite 表结构。之后你问架构、接口、页面、数据库或 Agent 分工时，我会从这些项目记忆里检索上下文再回答。说明：这是项目级 RAG/上下文注入，不是真正重训模型。`,
      kind: "admin_chat",
      target_key: "AI Assistant",
      votes: 0,
      status: "open",
    });
  } catch (error) {
    appendCollaborationComment({
      id: `local-codex-learning-failed-${Date.now()}`,
      name: "Codex",
      text: `项目学习没有完成：${error.message || "未知错误"}。可以先确认后端服务是否在 127.0.0.1:8765 正常运行。`,
      kind: "admin_chat",
      target_key: "AI Assistant",
      votes: 0,
      status: "open",
    });
  }
}

export function codexKnowledgeReply(text) {
  const cleaned = stripCodexAddressing(text);
  const normalized = cleaned.toLowerCase();
  const arithmetic = answerSimpleArithmetic(cleaned);
  if (arithmetic) return arithmetic;
  if (isProjectLearningRequest(cleaned)) {
    return "可以。我会把它做成项目级 RAG/上下文索引：扫描源码、文档和数据库结构，写入 Codex 记忆。严格说这不是模型预训练，而是让当前 Codex 在回答时检索整个项目上下文。";
  }
  if (!normalized) return "我在。你可以直接问我问题，也可以让我看当前页面、解释代码、生成补丁或接入模型插件。";
  if (textHasAny(normalized, ["你好", "hello", "hi", "在吗"])) {
    return "我在。你直接问就行，我会先回答问题本身；只有你问 QuantumFlow 架构、Agent 分工或交付流程时，我才切回系统设计文档。";
  }
  if (textHasAny(normalized, ["你是谁", "你能干什么", "能做什么", "会什么", "介绍一下你"])) {
    return "我是这个 QuantumFlow 桌面里的 Codex 助手。这里我主要能做三类事：回答开发问题，帮你改页面/写代码/查 bug，以及把当前代码区的内容交给 Agent 或大模型插件生成候选补丁。";
  }
  if (textHasAny(normalized, ["deepseek", "deep seek", "深度求索"])) {
    return "模型由服务端配置。请在协作看板提交需求，团队会按职责生成并验证产物。";
  }
  if (textHasAny(normalized, ["openai", "gpt", "claude", "qwen", "通义", "gemini", "ollama", "本地模型", "大模型", "llm"])) {
    return "模型由服务端配置。请在协作看板提交需求，团队会按职责生成并验证产物。";
  }
  if (textHasAny(normalized, ["为什么", "怎么", "如何", "哪里", "哪个", "什么", "吗", "嘛", "？", "?"])) {
    return `我理解你的问题是：“${cleaned}”。这不是 QuantumFlow 设计文档里的固定条目，我先按普通助手回答：你可以把具体对象、报错或目标再补一句，我会直接给结论、原因和可执行改法，不再套任务拆解模板。`;
  }
  if (textHasAny(normalized, ["架构", "系统", "分层", "control", "plane", "master", "slave", "pulsar", "redis", "vector", "graph", "k8s"])) {
    return codexKnowledgeProfile.architecture;
  }
  if (textHasAny(normalized, ["codex", "后端", "api", "数据库", "事务", "权重"])) {
    return codexKnowledgeProfile.codex;
  }
  if (textHasAny(normalized, ["rag", "skill", "提示词", "系统提示", "预训练", "训练", "知识库", "context"])) {
    return `${codexKnowledgeProfile.llm} 这次我做的是工程化知识注入：把文档蒸馏成助手上下文和回复规则，而不是重新训练模型权重。`;
  }
  if (textHasAny(normalized, ["自愈", "gap", "测试", "qa", "错误", "修复", "路由", "插桩"])) {
    return codexKnowledgeProfile.quality;
  }
  if (textHasAny(normalized, ["流程", "交付", "步骤", "闭环", "沙箱", "git", "环境"])) {
    return codexKnowledgeProfile.workflow;
  }
  if (textHasAny(normalized, ["投票", "仲裁", "human", "否决", "gemini", "opencode"])) {
    return codexKnowledgeProfile.api;
  }
  if (textHasAny(normalized, ["愿景", "社区", "开源", "github", "未来"])) {
    return codexKnowledgeProfile.vision;
  }
  return `收到：${cleaned}。我会按普通问题处理，不再强行套 QuantumFlow 流程。你可以继续补充目标、代码片段或报错，我会直接给答案和改法。`;
}

export function answerSimpleArithmetic(text) {
  const expression = String(text || "").replace(/[=？?]/g, "").trim();
  if (!expression || !/^[\d+\-*/().\s]+$/.test(expression) || !/[+\-*/]/.test(expression)) return "";
  try {
    const value = Function(`"use strict"; return (${expression});`)();
    if (Number.isFinite(value)) return String(value);
  } catch {
    return "";
  }
  return "";
}

export async function loadRealtimeChatHistory() {
  if (location.protocol === "file:") return;
  try {
    const [adminResponse, publicResponse] = await Promise.all([
      fetch("/api/realtime/chat?kind=admin_chat&limit=100"),
      fetch("/api/realtime/chat?kind=public_chat&limit=120"),
    ]);
    const history = {
      admin_chat: adminResponse.ok ? await adminResponse.json() : [],
      public_chat: publicResponse.ok ? await publicResponse.json() : [],
    };
    applyChatHistory(history);
  } catch {
    ensureCodexAdminPresence();
    renderAdminChat();
    renderPublicChat();
  }
}
