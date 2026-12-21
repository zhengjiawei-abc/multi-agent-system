import { flowState } from "./state.js";
import { els } from "./dom.js";
import { focusAgentCodeTarget } from "./agents.js";
import { openDeliveryRuntimeEnvironment, openProjectDeliveryRuntime, setActiveRuntimeDelivery } from "./preview.js";
import { codeKey } from "./repositories.js";
import { pushComment } from "./chat.js";
import { applySnapshot } from "./snapshot.js";
import { switchView } from "./navigation.js";

export function selectAutoAgent(id) {
  if (!["frontend","backend","tester","reviewer"].includes(id)) return;
  flowState.selectedAgentId = id;
  for (const button of document.querySelectorAll("[data-auto-agent]")) {
    button.classList.toggle("active", button.dataset.autoAgent === id);
  }
  focusAgentCodeTarget(id, "");
  switchView("community", {worldPanel:"codePanel"});
}

export async function syncGitRepository(event) {
  event.preventDefault();
  const url = els.gitSyncUrl?.value.trim();
  const name = els.gitSyncName?.value.trim();
  if (!url) {
    if (els.gitSyncResult) els.gitSyncResult.textContent = "请先填写 Git URL、本地路径或 file:// 地址。";
    return;
  }
  const button = els.gitSyncForm?.querySelector("button");
  if (button) {
    button.disabled = true;
    button.textContent = "同步中...";
  }
  if (els.gitSyncResult) els.gitSyncResult.textContent = "正在执行 Git 同步，远端仓库可能需要一点时间。";
  try {
    const response = await fetch("/api/git/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, name }),
    });
    const result = await response.json();
    if (!response.ok) {
      const detail = result.detail;
      const message = typeof detail === "string" ? detail : detail?.stderr || detail?.message || "Git sync failed.";
      throw new Error(message);
    }
    if (els.gitSyncResult) {
      els.gitSyncResult.textContent = `${result.mode === "pull" ? "已更新" : "已拉取"}：${result.path}`;
    }
    pushComment("Git Bridge", `${result.repo} ${result.mode} 完成：${result.path}`, "suggestion", codeKey());
    if (result.snapshot) applySnapshot(result.snapshot);
    if (result.delivery?.id) {
      setActiveRuntimeDelivery(result.delivery.id);
      if (!flowState.projectDeliveries.some((item) => String(item.id) === String(result.delivery.id))) {
        flowState.projectDeliveries.unshift(result.delivery);
      }
      if (els.gitSyncResult) els.gitSyncResult.textContent = `${result.mode === "pull" ? "已更新" : "已拉取"}并登记运行项目：${result.path}`;
      openDeliveryRuntimeEnvironment(result.delivery.id);
      await openProjectDeliveryRuntime(result.delivery.id, { openExternal: false });
    }
  } catch (error) {
    if (els.gitSyncResult) els.gitSyncResult.textContent = `Git 同步失败：${error.message}`;
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = "拉取 / 同步";
    }
  }
}
