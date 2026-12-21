import { setupAccess } from "/static/features/access.js";
import { loadCustomInternalRepos, createInternalRepo, createInternalRepoFile, describeIssueFromKeywords, loadWorkspaceInternalRepos, openInternalRepoCreateForm, renderCommunity, submitManualIssue, syncRepoCreateTypeDefaults } from "/static/features/repositories.js";
import { flowState } from "/static/features/state.js";
import { els } from "/static/features/dom.js";
import { logout, openProfileEditor, restoreAuthSession, sendAuthCode, showAuthView, submitForgotPassword, submitLogin, submitProfile, submitRegister, switchProfileTab } from "/static/features/identity.js";
import { closeAgentQuickPanel, closeCoderStudio, deliverMasterTask, dispatchReviewerTask, findWorkflowTask, openReviewerDispatchPanel, openSelectedAgentEditor } from "/static/features/agents.js";
import { openDeliveryRuntimeEnvironment, getActiveRuntimeDelivery, openProjectDeliveryRuntime, openRuntimeRepoInCode, previewRuntimeRepo, renderRuntimeRepoTester, requestProjectDeliveryFix, setActiveRuntimeRepo, testProjectDelivery, testRuntimeRepo } from "/static/features/preview.js";
import { bindHub, handleOpenSourceClick, switchOpenSourcePanel, openRuntimeFeature, switchOpenWorldPanel } from "/static/features/world.js";
import { selectAutoAgent, syncGitRepository } from "/static/features/editor.js";
import { ensureCodexAdminPresence } from "/static/features/chat.js";
import { bindStandards, openStandards } from "/static/features/standards.js";
import { addLog, agentById } from "/static/features/dashboard.js";
import { runTask, streamCodeLines } from "/static/features/offline-workflow.js";
import { clearTaskQueue, resetAll } from "/static/features/queue.js";
import { openRuntimeToolsWindow, runCliTool, runOcrTool, runVerifyTool, runYoloTool, submitQuickTask } from "/static/features/tools.js";
import { acceptMasterHandoff, closeMasterHandoffDialog, closeRequirementDrawer, openRequirementDrawer, readRequirementFile, submitRequirementReader, toggleMasterHandoffWorker } from "/static/features/handoff.js";
import { connectBackend, saveRemoteRelay } from "/static/features/connection.js";
import { renderAll, switchView } from "/static/features/navigation.js";
import { addAdminApi, addAdminMember, renderAdminChat, renderOnlineCollaborators, scheduleAdminUserLookup, sendAdminChat, sendPublicChat, submitWorkspaceTask, switchAdminPanel, syncPermissionPicker } from "/static/features/admin.js";
import { createOpenSourceProjectRoom, createProjectRoom, joinOpenSourceProject, joinProjectRoom, openProjectRoom, saveRoomDoc, submitRoomMessage } from "/static/features/rooms.js";
import { closeBotChatWindow, closeToolWindow, flushOutboxQueue, openBotChatWindow, openToolWindow, saveConnectorConfig, sendBotChat, sendFeishuTest, sendManualFeishu } from "/static/features/connectors.js";
import { setupDesktopChrome, syncBrowserProjectStateToDatabase, watchAppVersion } from "/static/features/desktop.js";
import { bindTrace } from "/static/features/trace.js";

import { bindArtifacts } from "/static/features/artifacts.js";

loadCustomInternalRepos();
import { bindDesk } from "/static/features/desk.js";
bindStandards();
bindDesk(switchView, submitQuickTask, openDeliveryRuntimeEnvironment);
bindHub();
bindTrace();
bindArtifacts();
window.quantumflowStreamCodeLines = streamCodeLines;
restoreAuthSession();
els.nextBtn?.addEventListener("click", () => runTask());
els.resetBtn.addEventListener("click", resetAll);
els.requirementOpenBtn?.addEventListener("click", openRequirementDrawer);
els.requirementCloseBtn?.addEventListener("click", closeRequirementDrawer);
els.requirementDrawer?.addEventListener("click", (event) => {
  if (event.target === els.requirementDrawer) closeRequirementDrawer();
});
els.requirementReaderFile?.addEventListener("change", readRequirementFile);
els.requirementReviewBtn?.addEventListener("click", submitRequirementReader);
els.pauseBtn.addEventListener("click", () => {
  flowState.paused = !flowState.paused;
  els.pauseBtn.textContent = flowState.paused ? "▶" : "⏸";
  addLog(flowState.paused ? "调度已暂停。" : "调度已继续。", "System");
});
els.runtimeProjectTestBtn?.addEventListener("click", () => testProjectDelivery(getActiveRuntimeDelivery()?.id));
els.runtimeProjectOpenBtn?.addEventListener("click", () => openProjectDeliveryRuntime(getActiveRuntimeDelivery()?.id));
els.runtimeProjectFixBtn?.addEventListener("click", () => requestProjectDeliveryFix(getActiveRuntimeDelivery()?.id));
els.runtimeRepoSelect?.addEventListener("change", () => {
  setActiveRuntimeRepo(els.runtimeRepoSelect.value);
  renderRuntimeRepoTester();
});
els.runtimeRepoTestBtn?.addEventListener("click", () => testRuntimeRepo(els.runtimeRepoSelect?.value));
els.runtimeRepoPreviewBtn?.addEventListener("click", () => previewRuntimeRepo(els.runtimeRepoSelect?.value));
els.runtimeRepoOpenCodeBtn?.addEventListener("click", openRuntimeRepoInCode);
els.runtimePreviewRefreshBtn?.addEventListener("click", () => {
  const url = els.runtimeProjectFrame?.src || "";
  if (!url) return;
  els.runtimeProjectFrame.src = url;
});
els.runtimeProjectFrame?.addEventListener("load", () => {
  try {
    const doc = els.runtimeProjectFrame.contentDocument;
    const labels = { pending: "等待", active: "进行中", blocked: "阻塞", done: "完成", normal: "普通", high: "高", urgent: "紧急" };
    doc?.querySelectorAll("button, small").forEach((node) => {
      Object.entries(labels).forEach(([from, to]) => {
        node.textContent = String(node.textContent || "").replace(new RegExp(`\\b${from}\\b`, "g"), to);
      });
    });
  } catch {
    // Cross-origin previews cannot be patched; generated local projects are same-origin.
  }
});
els.quickTaskForm?.addEventListener("submit", (event) => {
  event.preventDefault();
  submitQuickTask(els.quickTaskInput?.value, { clearInput: true, form: els.quickTaskForm });
});
document.querySelectorAll("[data-quick-task-prompt]").forEach((button) => {
  button.addEventListener("click", () => {
    if (!els.quickTaskInput) return;
    els.quickTaskInput.value = button.dataset.quickTaskPrompt || "";
    els.quickTaskInput.focus();
  });
});
els.runtimeToolsBtn?.addEventListener("click", openRuntimeToolsWindow);
els.cliToolForm?.addEventListener("submit", runCliTool);
els.verifyToolForm?.addEventListener("submit", runVerifyTool);
els.ocrToolForm?.addEventListener("submit", runOcrTool);
els.yoloToolForm?.addEventListener("submit", runYoloTool);
els.clearTasksBtn?.addEventListener("click", clearTaskQueue);
els.issueDescribeBtn?.addEventListener("click", describeIssueFromKeywords);
els.issueCreateForm?.addEventListener("submit", submitManualIssue);
els.repoQuickCreateBtn?.addEventListener("click", openInternalRepoCreateForm);
els.repoCreateToggleBtn?.addEventListener("click", openInternalRepoCreateForm);
els.repoCreateType?.addEventListener("change", syncRepoCreateTypeDefaults);
els.repoCreateForm?.addEventListener("submit", createInternalRepo);
els.repoFileCreateForm?.addEventListener("submit", createInternalRepoFile);
document.querySelectorAll(".repo-search").forEach((input) => {
  input.addEventListener("input", () => {
    flowState.repoInlineQuery = input.value || "";
    document.querySelectorAll(".repo-search").forEach((peer) => {
      if (peer !== input) peer.value = flowState.repoInlineQuery;
    });
    renderCommunity();
  });
});
els.connectorConfigForm?.addEventListener("submit", saveConnectorConfig);
els.flushOutboxBtn?.addEventListener("click", flushOutboxQueue);
els.testFeishuBtn?.addEventListener("click", sendFeishuTest);
document.querySelectorAll("#manualFeishuForm, #floatingFeishuForm").forEach(form => form.addEventListener("submit", sendManualFeishu));
els.gitSyncForm?.addEventListener("submit", syncGitRepository);
els.botChatForm?.addEventListener("submit", sendBotChat);
els.botInlineForm?.addEventListener("submit", sendBotChat);
els.adminChatForm?.addEventListener("submit", sendAdminChat);
els.publicChatForm?.addEventListener("submit", sendPublicChat);
els.publicChatDockForm?.addEventListener("submit", sendPublicChat);
els.publicWorldChatForm?.addEventListener("submit", sendPublicChat);
els.adminApiForm?.addEventListener("submit", addAdminApi);
els.adminMemberForm?.addEventListener("submit", addAdminMember);
els.adminMemberUserId?.addEventListener("input", scheduleAdminUserLookup);
els.adminMemberRole?.addEventListener("change", () => syncPermissionPicker());
document.querySelectorAll("[data-admin-permission-toggle]").forEach((button) => {
  button.addEventListener("click", () => {
    const active = button.getAttribute("aria-pressed") === "true";
    button.setAttribute("aria-pressed", String(!active));
  });
});
els.projectRoomForm?.addEventListener("submit", createProjectRoom);
els.projectJoinForm?.addEventListener("submit", joinProjectRoom);
els.oswProjectRoomForm?.addEventListener("submit", createOpenSourceProjectRoom);
els.oswJoinProjectForm?.addEventListener("submit", joinOpenSourceProject);
els.remoteRelayForm?.addEventListener("submit", saveRemoteRelay);
els.roomMessageForm?.addEventListener("submit", submitRoomMessage);
document.getElementById("useRoomDoc").onclick = () => {
  els.workspaceTaskInput.value = [els.roomDocTitle.value, els.roomDocContent.value].join("\n").trim();
  els.workspaceTaskInput.focus();
};
els.roomDocSaveBtn?.addEventListener("click", saveRoomDoc);
els.roomBackBtn?.addEventListener("click", () => {
  switchView("openSourceWorld");
  switchOpenSourcePanel("oswJoinProjectPanel");
});
document.addEventListener("click", (event) => {
  const reviewerQuickRun = event.target.closest?.("[data-reviewer-quick-run]");
  if (reviewerQuickRun) {
    event.preventDefault();
    event.stopPropagation();
    dispatchReviewerTask(reviewerQuickRun.dataset.reviewerQuickRun);
    return;
  }
  const reviewerChoice = event.target.closest?.("[data-reviewer-task]");
  if (reviewerChoice) {
    event.preventDefault();
    event.stopPropagation();
    const task = findWorkflowTask(reviewerChoice.dataset.reviewerTask);
    if (task?.reviewerIntake) {
      flowState.selectedReviewerIntakeKey = String(task.localWorkflowId || task.id);
      openReviewerDispatchPanel(agentById("reviewer"));
    }
    return;
  }
  const handoffAccept = event.target.closest?.("[data-master-handoff-accept]");
  if (handoffAccept) {
    acceptMasterHandoff();
    if (els.quickTaskInput) els.quickTaskInput.value = "";
    return;
  }
  const handoffWorker = event.target.closest?.("[data-master-handoff-worker]");
  if (handoffWorker) {
    toggleMasterHandoffWorker(handoffWorker.dataset.masterHandoffWorker);
    return;
  }
  const handoffClose = event.target.closest?.("[data-master-handoff-close]");
  if (handoffClose) {
    closeMasterHandoffDialog();
    return;
  }
  const openRoomButton = event.target.closest?.("[data-open-room]");
  if (openRoomButton) openProjectRoom(openRoomButton.dataset.openRoom);
  const reviewerDispatchSubmit = event.target.closest?.("[data-reviewer-dispatch-submit]");
  if (reviewerDispatchSubmit) {
    dispatchReviewerTask(reviewerDispatchSubmit.dataset.reviewerDispatchSubmit);
  }
  const masterDeliver = event.target.closest?.("[data-master-deliver-task]");
  if (masterDeliver) {
    deliverMasterTask(masterDeliver.dataset.masterDeliverTask);
  }
  const reviewerDispatch = event.target.closest?.("[data-reviewer-dispatch-owner]");
  if (reviewerDispatch) {
    dispatchReviewerTask(reviewerDispatch.dataset.reviewerDispatchOwner);
  }
});
els.workspaceTaskForm?.addEventListener("submit", submitWorkspaceTask);
els.botChatOpen?.addEventListener("click", openBotChatWindow);
els.botChatClose?.addEventListener("click", closeBotChatWindow);
els.agentQuickClose?.addEventListener("click", closeAgentQuickPanel);
els.agentQuickEditorBtn?.addEventListener("click", openSelectedAgentEditor);
els.authUserBtn?.addEventListener("click", () => (flowState.currentUser ? switchView("profile") : showAuthView("login")));
els.loginForm?.addEventListener("submit", submitLogin);
els.registerForm?.addEventListener("submit", submitRegister);
els.forgotForm?.addEventListener("submit", submitForgotPassword);
els.profileForm?.addEventListener("submit", submitProfile);
els.profileEditBtn?.addEventListener("click", openProfileEditor);
els.sendRegisterCodeBtn?.addEventListener("click", () => sendAuthCode(els.registerTarget, "register", els.sendRegisterCodeBtn, els.registerCode));
els.sendForgotCodeBtn?.addEventListener("click", () => sendAuthCode(els.forgotTarget, "reset_password", els.sendForgotCodeBtn, els.forgotCode));
els.logoutBtn?.addEventListener("click", logout);
document.querySelectorAll("[data-auth-view]").forEach((button) => {
  button.addEventListener("click", () => showAuthView(button.dataset.authView));
});
document.querySelectorAll("[data-profile-tab]").forEach((button) => {
  button.addEventListener("click", () => switchProfileTab(button.dataset.profileTab));
});
document.querySelectorAll("[data-world-panel-target]").forEach((button) => {
  button.addEventListener("click", (event) => {
    event.stopPropagation();
    switchOpenWorldPanel(button.dataset.worldPanelTarget);
  });
});
els.communityView?.addEventListener("click", (event) => {
  const button = event.target.closest("[data-world-panel-target]");
  if (!button || !els.communityView.contains(button)) return;
  switchOpenWorldPanel(button.dataset.worldPanelTarget);
});
document.querySelectorAll("[data-runtime-open-view]").forEach((button) => {
  button.addEventListener("click", () => openRuntimeFeature(button));
});
els.openSourceWorldView?.addEventListener("click", handleOpenSourceClick);
document.querySelectorAll("[data-window]").forEach((button) => {
  button.addEventListener("click", () => openToolWindow(button.dataset.window));
});
document.querySelectorAll("[data-close-window]").forEach((button) => {
  button.addEventListener("click", () => closeToolWindow(button.dataset.closeWindow));
});
document.querySelectorAll("[data-auto-agent]").forEach((button) => {
  button.addEventListener("click", () => {
    const id = button.dataset.autoAgent;
    if (id === "reviewer") return openStandards();
    selectAutoAgent(id);
  });
});
els.studioClose.addEventListener("click", closeCoderStudio);
document.querySelectorAll(".tab-button").forEach((button) => {
  button.addEventListener("click", () => {
    if (button.dataset.view) switchView(button.dataset.view);
  });
});
document.querySelectorAll("[data-admin-panel-target]").forEach((button) => {
  button.addEventListener("click", () => switchAdminPanel(button.dataset.adminPanelTarget));
});
window.setInterval(() => {
  els.clock.textContent = new Date().toLocaleTimeString("zh-CN", { hour12: false });
}, 1000);
setupDesktopChrome();
renderAll();
loadWorkspaceInternalRepos();
ensureCodexAdminPresence();
renderAdminChat();
renderOnlineCollaborators();
addLog("协作工作台已启动。", "System");
const initialDesktopView = new URLSearchParams(location.search).has("desktop") && location.pathname.includes("platform") ? "warRoom" : "";
switchView(
  initialDesktopView ||
  (location.pathname.includes("admin")
    ? "developerAdmin"
    : location.pathname.includes("open-source")
      ? "openSourceWorld"
      : location.pathname.includes("platform")
        ? "community"
        : location.pathname.includes("runtime-environment")
          ? "runtimeEnvironment"
          : location.pathname.includes("profile")
            ? "profile"
            : "warRoom"),
);
if (location.pathname.includes("register")) showAuthView("register", false);
else if (location.pathname.includes("forgot-password")) showAuthView("forgot", false);
else if (location.pathname.includes("login")) showAuthView("login", false);
connectBackend();
syncBrowserProjectStateToDatabase();
watchAppVersion();
window.setInterval(watchAppVersion, 2500);


setupAccess();
