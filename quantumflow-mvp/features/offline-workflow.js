import { agentTokenRefunds, flowState, generatedCodeOverrides, openWorldRepos, streamingCodeQueue, streamingCodeTimers } from "./state.js";
import { codeKey, ensureAgentDeliveryFile, ensureAgentDeliveryRepo, openAutoCodeWorkspace, renderCommunity, saveCustomInternalRepos } from "./repositories.js";
import { formatTokenCount } from "./identity.js";
import { codeTargetForAgent, dispatchReviewerTask, prependRequirementContext, startWorkerTaskFromReviewer } from "./agents.js";
import { renderTasks } from "./queue.js";
import { pushComment } from "./chat.js";
import { inferBusinessSpec, isVue3FrontendSpec } from "./requirements.js";
import { buildAgentArtifactLines } from "./offline-templates.js";
import { addLog, agentById, setAgent, updateMetrics } from "./dashboard.js";

export function runTask(index = flowState.currentTaskIndex + 1, options = {}) {
  const hasLocalRunnableTask = flowState.tasks.some((task) =>
    ["master_handoff", "reviewer_dispatch", "reviewer_package"].includes(task.source) &&
    ["pending", "assigned", "active"].includes(task.status)
  );
  if (flowState.backendConnected && flowState.socket && !options.local && !hasLocalRunnableTask) {
    flowState.socket.send(JSON.stringify({ command: "dispatch_next" }));
    return;
  }
  if (flowState.paused) return;
  if (index >= flowState.tasks.length) {
    addLog("全部任务已经完成，等待接入真实 Agent Runtime。", "Master");
    return;
  }

  flowState.currentTaskIndex = index;
  const task = flowState.tasks[index];
  if (!task) return;
  if (["done", "review", "packaged", "delivery", "delivered"].includes(task.status)) {
    const nextIndex = flowState.tasks.findIndex((item, itemIndex) => itemIndex > index && ["pending", "assigned", "active"].includes(item.status));
    if (nextIndex >= 0) runTask(nextIndex, options);
    return;
  }
  const owner = agentById(task.owner);
  if (!owner) return;
  if (task.reviewerIntake) {
    flowState.selectedReviewerIntakeKey = String(task.localWorkflowId || task.id);
    dispatchReviewerTask(flowState.selectedReviewerIntakeKey);
    return;
  }
  if (task.status === "assigned" && !options.local) {
    startWorkerTaskFromReviewer(task);
    return;
  }
  flowState.selectedAgentId = owner.id;
  task.status = "active";

  setAgent(owner.id, { status: "walking", x: task.station[0], y: task.station[1] });
  renderTasks();
  updateMetrics();
  addLog(`收到任务：${task.title}`, owner.name);

  window.setTimeout(() => {
    if (task.status !== "active") return;
    setAgent(owner.id, { status: "working" });
    addLog("开始执行，写入任务事件并更新调度中枢状态。", owner.name);
  }, 950);

  window.setTimeout(() => {
    if (task.status !== "active") return;
    const shouldBlock = task.id === 4 && Math.random() > 0.45;
    if (shouldBlock) {
      setAgent(owner.id, { status: "blocked" });
      addLog("检测到状态同步缺口，移交 Reviewer 进行仲裁。", owner.name);
      window.setTimeout(() => {
        setAgent("reviewer", { status: "walking", x: task.station[0] + 72, y: task.station[1] + 18 });
        addLog("接管阻塞任务，发起局部修复。", "代码审查者");
      }, 600);
      window.setTimeout(() => finishTask(task, owner), 2400);
      return;
    }
    finishTask(task, owner);
  }, 2300);
}

export function finishTask(task, owner) {
  const taskKey = taskDeliveryKey(task);
  if (flowState.deliveredTaskKeys.has(taskKey)) {
    task.status = "done";
    setAgent(owner.id, { status: "done", x: owner.home[0], y: owner.home[1] });
    renderTasks();
    updateMetrics();
    return;
  }
  flowState.deliveredTaskKeys.add(taskKey);
  if (task.requiresReview) {
    task.status = "review";
    writeTaskCompletionCode(task, owner);
    setAgent(owner.id, { status: "done", x: owner.home[0], y: owner.home[1] });
    setAgent("reviewer", { status: "idle", x: agentById("reviewer").home[0], y: agentById("reviewer").home[1] });
    addLog(`执行完成，等待 Reviewer 审核：${task.workflowTitle || task.title}`, owner.name);
    pushComment(owner.name, `已完成 ${task.workflowTitle || task.title}，提交给代码负责人审核。`);
    renderTasks();
    updateMetrics();
    return;
  }
  task.status = "done";
  writeCollaborativeProjectCode(task);
  setAgent(owner.id, { status: "done", x: owner.home[0], y: owner.home[1] });
  setAgent("reviewer", { status: "idle", x: agentById("reviewer").home[0], y: agentById("reviewer").home[1] });
  addLog(`任务完成：${task.title}`, owner.name);
  renderTasks();
  updateMetrics();
}

export function taskDeliveryKey(task) {
  return String(task?.backendId || task?.localWorkflowId || task?.id || task?.title || "").trim();
}

export function codeStreamDedupeKey({ repoId, fileName, taskId = "", taskTitle = "" }) {
  return [repoId, fileName, taskId || taskTitle].map((item) => String(item || "").trim()).join("::");
}

export function streamCodeLines({ repoId, fileName, lines, agentName = "Agent", taskTitle = "代码生成", replace = false, taskId = "" }) {
  const dedupeKey = codeStreamDedupeKey({ repoId, fileName, taskId, taskTitle });
  if (flowState.queuedCodeStreamKeys.has(dedupeKey) || flowState.completedCodeStreamKeys.has(dedupeKey)) {
    return false;
  }
  flowState.queuedCodeStreamKeys.add(dedupeKey);
  streamingCodeQueue.push({ repoId, fileName, lines, agentName, taskTitle, replace, taskId, dedupeKey });
  processCodeStreamQueue();
  return true;
}

export function processCodeStreamQueue() {
  if (flowState.streamingCodeActive) return;
  const next = streamingCodeQueue.shift();
  if (!next) return;
  flowState.streamingCodeActive = true;
  runCodeStream(next);
}

export function runCodeStream({ repoId, fileName, lines, agentName = "Agent", taskTitle = "代码生成", replace = false, dedupeKey = "" }) {
  const repo = openWorldRepos.find((item) => item.id === repoId);
  if (!repo || !lines?.length) {
    if (dedupeKey) {
      flowState.queuedCodeStreamKeys.delete(dedupeKey);
      flowState.completedCodeStreamKeys.add(dedupeKey);
    }
    flowState.streamingCodeActive = false;
    processCodeStreamQueue();
    return;
  }
  if (!repo.files[fileName]) repo.files[fileName] = [`// ${fileName}`, "// Created by QuantumFlow Agent."];
  const key = codeKey(repoId, fileName);
  if (streamingCodeTimers.has(key)) {
    window.clearInterval(streamingCodeTimers.get(key));
    streamingCodeTimers.delete(key);
  }
  const base = replace ? [] : [...(generatedCodeOverrides[key] || repo.files[fileName] || [])];
  generatedCodeOverrides[key] = base;
  flowState.activeRepoId = repoId;
  flowState.activeFileName = fileName;
  flowState.streamingCodeKey = key;
  flowState.streamingCodeLineIndex = Math.max(0, base.length - 1);
  renderCommunity();
  pushComment(agentName, `开始流式写入 ${repo.name}/${fileName}：${taskTitle}`, "streaming", key);

  if (lines.length > 180 || lines.join("\n").length > 12000) {
    generatedCodeOverrides[key] = [...lines];
    repo.files[fileName] = [...lines];
    repo.custom = true;
    saveCustomInternalRepos();
    flowState.streamingCodeLineIndex = -1;
    flowState.streamingCodeKey = "";
    renderCommunity();
    pushComment(agentName, `已完整写入 ${lines.length} 行代码：${taskTitle}`, "suggestion", key);
    if (dedupeKey) {
      flowState.queuedCodeStreamKeys.delete(dedupeKey);
      flowState.completedCodeStreamKeys.add(dedupeKey);
    }
    flowState.streamingCodeActive = false;
    processCodeStreamQueue();
    return;
  }

  let lineIndex = 0;
  let charIndex = 0;
  let currentLineStarted = false;
  const timer = window.setInterval(() => {
    const current = generatedCodeOverrides[key] || [];
    const sourceLine = String(lines[lineIndex] ?? "");
    if (!currentLineStarted) {
      current.push("");
      currentLineStarted = true;
    }
    const chunkSize = streamChunkSize(sourceLine, charIndex);
    current[current.length - 1] += sourceLine.slice(charIndex, charIndex + chunkSize);
    generatedCodeOverrides[key] = current;
    flowState.streamingCodeLineIndex = current.length - 1;
    renderCommunity();
    charIndex += chunkSize;
    if (charIndex >= sourceLine.length) {
      lineIndex += 1;
      charIndex = 0;
      currentLineStarted = false;
    }
    if (lineIndex >= lines.length) {
      window.clearInterval(timer);
      streamingCodeTimers.delete(key);
      repo.files[fileName] = [...(generatedCodeOverrides[key] || lines)];
      repo.custom = true;
      saveCustomInternalRepos();
      flowState.streamingCodeLineIndex = -1;
      flowState.streamingCodeKey = "";
      renderCommunity();
      pushComment(agentName, `任务需求代码写入完成，本次执行结束：${taskTitle}`, "suggestion", key);
      if (dedupeKey) {
        flowState.queuedCodeStreamKeys.delete(dedupeKey);
        flowState.completedCodeStreamKeys.add(dedupeKey);
      }
      flowState.streamingCodeActive = false;
      processCodeStreamQueue();
    }
  }, 42);
  streamingCodeTimers.set(key, timer);
}

export function streamChunkSize(line, offset) {
  if (!line) return 1;
  const remaining = line.length - offset;
  if (remaining <= 4) return remaining;
  if (/^\s*$/.test(line.slice(offset))) return Math.min(remaining, 12);
  const char = line[offset] || "";
  if (/[{}()[\],.;:]/.test(char)) return 1;
  if (/\s/.test(char)) return Math.min(remaining, 4);
  return Math.min(remaining, line.length > 100 ? 14 : 8);
}

export function collaborativeProjectPlan(task) {
  const spec = inferBusinessSpec(task.title || "");
  const items = isVue3FrontendSpec(spec)
    ? [
        { agentId: "frontend", repoId: "project", fileName: "src/App.vue" },
        { agentId: "frontend", repoId: "project", fileName: "src/main.js" },
        { agentId: "frontend", repoId: "project", fileName: "src/style.css" },
        { agentId: "frontend", repoId: "project", fileName: "package.json" },
        { agentId: "frontend", repoId: "project", fileName: "index.html" },
        { agentId: "tester", repoId: "project", fileName: "tests/book.spec.js" },
        { agentId: "reviewer", repoId: "project", fileName: "docs/review-checklist.md" },
        { agentId: "master", repoId: "project", fileName: "README.md" },
      ]
    : [
    { agentId: "frontend", repoId: "project", fileName: "app/static/app.js" },
    { agentId: "frontend", repoId: "project", fileName: "app/static/styles.css" },
    { agentId: "backend", repoId: "project", fileName: "app/main.py" },
    { agentId: "tester", repoId: "project", fileName: "tests/test_smoke.py" },
    { agentId: "reviewer", repoId: "project", fileName: "docs/review-checklist.md" },
    { agentId: "master", repoId: "project", fileName: "README.md" },
  ];
  return items.map((item) => {
    const agent = agentById(item.agentId) || agentById("master");
    return {
      ...item,
      agent,
      lines: buildAgentArtifactLines(item.agentId, task, item.fileName),
    };
  });
}

export function writeCollaborativeProjectCode(task) {
  const deliveryKey = `collab:${taskDeliveryKey(task)}`;
  if (flowState.codedTaskKeys.has(deliveryKey)) return;
  flowState.codedTaskKeys.add(deliveryKey);
  const basePlan = collaborativeProjectPlan(task);
  const deliveryRepo = ensureAgentDeliveryRepo(task, basePlan);
  const plan = basePlan.map((item) => ({
    ...item,
    repoId: deliveryRepo.id,
  }));
  const firstItem = plan[0];
  if (firstItem) {
    openAutoCodeWorkspace(firstItem.repoId, firstItem.fileName);
  }
  plan.forEach((item) => {
    ensureAgentDeliveryFile(deliveryRepo, item.fileName, item.agent?.id || item.agentId || "master");
    streamCodeLines({
      repoId: item.repoId,
      fileName: item.fileName,
      agentName: item.agent.name,
      taskTitle: `${task.title} / ${item.fileName}`,
      taskId: taskDeliveryKey(task),
      lines: item.lines,
      replace: true,
    });
  });
  const compatibility = runCompatibilityGate(task, plan);
  pushComment("测试 Agent", compatibility.ok ? compatibility.summary : `${compatibility.summary} 已退回 ${compatibility.ownerName} 免费重构。`, compatibility.ok ? "suggestion" : "issue", codeKey(deliveryRepo.id, "tests/compatibility"));
  if (!compatibility.ok && compatibility.reworkItem) {
    window.setTimeout(() => {
      ensureAgentDeliveryFile(deliveryRepo, compatibility.reworkItem.fileName, compatibility.reworkItem.agent?.id || compatibility.reworkItem.agentId || "master");
      streamCodeLines({
        repoId: compatibility.reworkItem.repoId,
        fileName: compatibility.reworkItem.fileName,
        agentName: compatibility.reworkItem.agent.name,
        taskTitle: `${task.title} / 兼容性免费重构`,
        taskId: `${taskDeliveryKey(task)}:compat:${compatibility.reworkItem.fileName}`,
        lines: compatibility.reworkItem.lines,
        replace: true,
      });
      pushComment(compatibility.reworkItem.agent.name, `已根据 Tester 兼容性门禁免费重构 ${compatibility.reworkItem.fileName}，本次不计 token 消耗。`, "suggestion", codeKey(compatibility.reworkItem.repoId, compatibility.reworkItem.fileName));
    }, plan.length * 180 + 400);
  }
}

export function runCompatibilityGate(task, plan) {
  const byFile = Object.fromEntries(plan.map((item) => [item.fileName, item]));
  const joined = Object.fromEntries(plan.map((item) => [item.fileName, item.lines.join("\n")]));
  const sourceText = task.requirementDoc?.sourceText || task.requirementDoc?.scope || task.workflowTitle || task.title || "";
  const spec = inferBusinessSpec(sourceText);
  const checks = spec.domain === "library" && !isVue3FrontendSpec(spec)
    ? [
        ["app/main.py", /\/api\/books[\s\S]*\/api\/books\/stats[\s\S]*semantic-search/],
        ["app/static/app.js", /library-admin-app[\s\S]*semanticSearch[\s\S]*\/api\/books/],
        ["tests/test_smoke.py", /test_library_health_and_catalog[\s\S]*semantic_search_contract/],
        ["docs/review-checklist.md", /图书馆领域 API|semantic-search|语义检索/],
      ]
    : isVue3FrontendSpec(spec)
    ? [
        ["package.json", /"scripts"\s*:\s*\{[\s\S]*"test"/],
        ["src/main.js", /createApp|mount/],
        ["src/App.vue", /<template>|books|filtered/i],
        ["tests/book.spec.js", /package\.json|src\/App\.vue|compat/i],
        ["docs/review-checklist.md", /兼容|运行|Vue3|Vite/],
      ]
    : [
        ["app/main.py", /@app\.get\("\/api\/health"\)[\s\S]*@app\.get\("\/api\/tasks"\)[\s\S]*@app\.post\("\/api\/tasks"\)/],
        ["app/static/app.js", /fetch\("\/api\/tasks"\)|fetch\('\/api\/tasks'\)|api\("\/api\/tasks"\)/],
        ["tests/test_smoke.py", /\/api\/health[\s\S]*\/api\/tasks[\s\S]*compat/i],
        ["docs/review-checklist.md", /跨语言|兼容|接口契约|编码/],
      ];
  const failed = checks.find(([fileName, pattern]) => !byFile[fileName] || !pattern.test(joined[fileName] || ""));
  if (!failed && spec.domain === "library") {
    const genericLeak = Object.entries(joined).find(([, text]) => /\/api\/tasks|待处理[\s\S]*进行中[\s\S]*已完成|业务事项/.test(text));
    if (genericLeak) {
      const reworkItem = byFile[genericLeak[0]] || plan.find((item) => item.agentId !== "tester") || plan[0];
      const refund = Math.ceil((reworkItem?.lines.join("\n").length || 0) / 3.8);
      if (reworkItem) agentTokenRefunds[reworkItem.agentId] = (agentTokenRefunds[reworkItem.agentId] || 0) + refund;
      return {
        ok: false,
        reworkItem,
        ownerName: reworkItem?.agent.name || "原负责 Agent",
        summary: `需求理解门禁未通过：图书馆需求中混入通用任务模板 ${genericLeak[0]}。返还 ${formatTokenCount(refund)} token 后重构。`,
      };
    }
  }
  if (!failed) {
    return { ok: true, summary: "兼容性门禁通过：功能、接口契约、运行脚本、编码格式和测试入口一致。" };
  }
  const reworkItem = byFile[failed[0]] || plan.find((item) => item.agentId !== "tester") || plan[0];
  const refund = Math.ceil((reworkItem?.lines.join("\n").length || 0) / 3.8);
  if (reworkItem) agentTokenRefunds[reworkItem.agentId] = (agentTokenRefunds[reworkItem.agentId] || 0) + refund;
  return {
    ok: false,
    reworkItem,
    ownerName: reworkItem?.agent.name || "原负责 Agent",
    summary: `兼容性门禁未通过：${failed[0]} 与项目运行/测试契约不一致。返还 ${formatTokenCount(refund)} token 后重构。`,
  };
}

export function writeSingleAgentProjectCode(task) {
  const deliveryKey = `single-agent:${taskDeliveryKey(task)}:${task.owner}`;
  if (flowState.codedTaskKeys.has(deliveryKey)) return;
  flowState.codedTaskKeys.add(deliveryKey);
  const owner = agentById(task.owner) || agentById("frontend");
  const [, fileName] = codeTargetForAgent(owner.id, task.title || "");
  const plan = [
    {
      agentId: owner.id,
      agent: owner,
      fileName,
      lines: prependRequirementContext(buildAgentArtifactLines(owner.id, task, fileName), task, owner.name, fileName),
    },
  ];
  const deliveryRepo = ensureAgentDeliveryRepo(task, plan);
  const repoId = deliveryRepo.id;
  openAutoCodeWorkspace(repoId, fileName);
  ensureAgentDeliveryFile(deliveryRepo, fileName, owner.id);
  streamCodeLines({
    repoId,
    fileName,
    agentName: owner.name,
    taskTitle: `${task.title} / ${owner.name} 定向产物`,
    taskId: taskDeliveryKey(task),
    lines: plan[0].lines,
    replace: true,
  });
}

export function writeTaskCompletionCode(task, owner) {
  const deliveryKey = `completion:${taskDeliveryKey(task)}:${owner.id}`;
  if (flowState.codedTaskKeys.has(deliveryKey)) return;
  flowState.codedTaskKeys.add(deliveryKey);
  const target = codeTargetForAgent(owner.id, task.workflowTitle || task.title || "");
  const repo = openWorldRepos.find((item) => item.id === target[0]);
  if (!repo) return;
  const fileName = target[1];
  streamCodeLines({
    repoId: target[0],
    fileName,
    agentName: owner.name,
    taskTitle: task.title,
    taskId: taskDeliveryKey(task),
    lines: prependRequirementContext(buildAgentArtifactLines(owner.id, task, fileName), task, owner.name, fileName),
    replace: true,
  });
}
