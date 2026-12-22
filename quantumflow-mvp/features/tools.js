import { activeConnection } from "./access.js";
import { authHeaders } from "./identity.js";
import { activePolicy } from "./standards.js";
import { flowState } from "./state.js";
import { els } from "./dom.js";
import { addLog } from "./dashboard.js";
import { applySnapshot } from "./snapshot.js";
import { createTask } from "./queue.js";

export async function submitQuickTask(title, options = {}) {
  const cleanTitle = String(title || "").trim();
  if (!cleanTitle) return false;
  const submit = options.form?.querySelector('button[type="submit"]');
  if (submit?.disabled) return false;
  const label = submit?.textContent;
  if (submit) {
    submit.disabled = true;
    submit.textContent = "入队中";
  }
  addLog(`正在创建任务：${cleanTitle}`, "团队负责人");
  try {
    if (!flowState.backendConnected && location.protocol === "file:") {
      await createTask(cleanTitle, "master", { source: "desktop" });
      return true;
    }
    const response = await fetch("/api/tasks", {
      method: "POST",
      headers: { ...authHeaders(), "Content-Type": "application/json" },
      body: JSON.stringify({ title: cleanTitle, owner_id: "master", source: "desktop" , connection: activeConnection(), review_policy: activePolicy() }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || `HTTP ${response.status}`);
    applySnapshot(data);
    document.dispatchEvent(new CustomEvent("followteam", {detail:{taskId:data.created_task_id}}));
    addLog(`任务已入队，Master 开始自动组队：${cleanTitle}`, "System");
    if (options.clearInput && els.quickTaskInput?.value.trim() === cleanTitle) els.quickTaskInput.value = "";
    return true;
  } catch (error) {
    addLog(`任务创建失败：${error.message}`, "System");
    return false;
  } finally {
    if (submit) {
      submit.disabled = false;
      submit.textContent = label;
    }
  }
}
