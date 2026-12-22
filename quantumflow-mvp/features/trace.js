// Derive the timeline from runtime evidence, not timers or an inferred success.
const stages = ["分工", "开发", "交接", "测试", "终审", "验证"];
const stageOf = {
  project_analysis: 0, parallel_dev: 1, implementation_ready: 2, peer_started: 2, peer_revise: 2, peer_pass: 2,
  peer_unavailable: 2, peer_skipped: 2, peer_revision: 2, peer_revised: 2,
  qa_started: 3, review_returned: 4, review_arbitration: 4, review_skipped: 4, review_passed: 4,
  verification_started: 5, project_packaged: 5, collab_done: 5,
};
const attention = new Set(["runtime_revision", "decision_retry", "decision_unavailable", "blocked", "review_returned", "peer_revise", "peer_unavailable", "peer_revision", "revision", "review_skipped", "peer_skipped"]);
let last;
let filtered = false;

export function traceFor(snapshot, selected = "") {
  const tasks = snapshot.tasks || [];
  const runs = [...tasks, ...(snapshot.queue?.archived_recent || []), ...(snapshot.saved || [])];
  const task = runs.find(t => t.id === selected) || tasks.find(t => t.status === "active") || tasks.find(t => t.status === "pending")
    || tasks.find(t => t.status === "blocked") || snapshot.queue?.archived_recent?.at(-1);
  const events = task ? (snapshot.traces?.[task.id] || task.events || snapshot.events || []).filter(e => e.task_id === task.id) : [];
  const states = stages.map(() => "waiting");
  let current = -1;
  for (const event of events) {
    const next = event.type === "runtime_revision" ? 1 :
      event.type === "revision" ? (event.agent_id === "tester" ? 3 : 1) : stageOf[event.type];
    if (Number.isInteger(next)) {
      if (next < current) {
        // Runtime repair reuses the exact test suite; its old result is invalid.
        if (event.type !== "runtime_revision") states[3] = "waiting";
        states[4] = states[5] = "waiting";
      }
      if (next > current && states[current] === "running") states[current] = "done";
      current = next;
      if (states[next] !== "skipped") states[next] = "running";
    }
    if (current >= 0 && ["peer_skipped", "review_skipped", "peer_unavailable"].includes(event.type)) states[current] = "skipped";
    if (current >= 0 && event.type === "collab_done") states[current] = "done";
  }
  if (current >= 0 && task?.status === "blocked") states[current] = "blocked";
  return { task, events, states, names: new Map((snapshot.agents || []).map(a => [a.id, a.name])) };
}

const byId = id => document.getElementById(id);
function element(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

function showEvents() {
  const rows = last.events.filter(e => !filtered || attention.has(e.type)).reverse().map(event => {
    const row = element("li", "");
    row.classList.toggle("attention", attention.has(event.type));
    const time = new Date(event.created_at).toLocaleTimeString("zh-CN", {hour12:false});
    row.append(element("time", time), element("b", last.names.get(event.agent_id) || event.agent_id), element("span", event.message));
    return row;
  });
  byId("flowEvents").replaceChildren(...(rows.length ? rows : [element("li", filtered ? "当前记录中没有异常或返工" : "暂时没有交接记录")]));
}

let latest = {};
let saved = [];
let selected = "";

export function renderTrace(snapshot) {
  latest = snapshot;
  for (const task of [...(snapshot.queue?.archived_recent || []), ...(snapshot.tasks || [])]) {
    if (["blocked","done"].includes(task.status) && snapshot.traces?.[task.id]) {
      saved = [{...task, events:snapshot.traces[task.id]}, ...saved.filter(t => t.id !== task.id)].slice(0,20);
    }
  }
  paint();
}

function paint() {
  const runs = [...(latest.tasks || []), ...saved];
  if (selected && !runs.some(t => t.id === selected)) {
    const delivery = latest.deliveries?.find(d => d.task_id === selected);
    if (delivery) runs.push({id:selected, title:delivery.title, created_at:delivery.created_at, status:"无协作记录"});
    else selected = "";
  }
  const picker = byId("runChoice");
  const options = [...new Map(runs.slice().reverse().map(t => [t.id,t])).values()].reverse();
  const signature = JSON.stringify(options.map(t => [t.id,t.status,t.title,t.created_at]));
  if (signature !== picker.dataset.signature) {
    picker.dataset.signature = signature;
    picker.replaceChildren(new Option(picker.dataset.compat ? "跟随当前任务 · 兼容模式" : "跟随当前任务", ""), ...options.map(t =>
      new Option(({active:"执行中",blocked:"阻塞",done:"已归档",pending:"排队中"}[t.status] || t.status) + " · " + t.title + " · " + t.id.slice(-5),t.id)));
  }
  picker.value = selected;
  last = traceFor({...latest, saved:runs}, selected);
  document.dispatchEvent(new CustomEvent("teamtrace", {detail:{...last, deliveries:latest.deliveries || [], runs:options.map(t => ({
    ...t, events:latest.traces?.[t.id] || t.events || [],
  }))}}));
  const {task, states} = last;
  byId("focusTask").textContent = task ? "#" + task.id.slice(-7) + " · " + ({active:"执行中",blocked:"阻塞",done:"已归档",pending:"排队中"}[task.status] || task.status) : "协作进度";
  byId("focusTitle").textContent = task?.title || "等待新需求";
  byId("focusTitle").title = task?.title || "";
  const labels = {waiting:"等待",running:"执行中",done:"完成",skipped:"未完整执行",blocked:"阻塞"};
  byId("flowSteps").replaceChildren(...stages.map((label, i) => {
    const item = element("li", label);
    item.dataset.state = states[i];
    item.title = label + " · " + labels[states[i]];
    item.setAttribute("aria-label", item.title);
    return item;
  }));
  if (!byId("flowHistory").hidden) showEvents();
}

export function bindTrace() {
  byId("runChoice").onchange = event => {
    selected = event.target.value;
    if (!byId("room").hidden) document.querySelector("[data-board=work]").click();
    paint();
  };
  document.addEventListener("selectdelivery", event => {
    const delivery = latest.deliveries?.find(item => String(item.id) === event.detail);
    selected = delivery?.task_id || "";
    paint();
  });
  document.addEventListener("followteam", event => {
    selected = event.detail?.taskId || "";
    paint();
  });
  renderTrace({});
  fetch("/api/team-runs").then(response => {
    if (response.status === 404) {
      byId("runChoice").dataset.compat = "true";
      byId("runChoice").options[0].textContent = "跟随当前任务 · 兼容模式";
    }
    if (!response.ok) throw new Error();
    return response.json();
  }).then(rows => {
    saved = [...saved, ...rows.filter(t => !saved.some(r => r.id === t.id))].slice(0,20);
    paint();
  }).catch(() => { byId("runChoice").title = "历史记录不可用，仅显示本次会话"; });
  const buttons = document.querySelectorAll("[data-board]");
  for (const button of buttons) {
    button.addEventListener("click", () => {
      const history = button.dataset.board === "history";
      for (const tab of buttons) tab.setAttribute("aria-pressed", String(tab === button));
      byId("warRoomView").classList.toggle("show-trace", history);
      byId("flowHistory").hidden = !history;
      const map = button.dataset.board === "team";
      byId("warRoomView").dataset.board = button.dataset.board;
      byId("room").hidden = !map;
      byId("workBoard").hidden = map || history;
      byId("resetBtn").hidden = !map;
      byId("runChoice").hidden = map;
      if (map) { selected = ""; paint(); }
      if (history) showEvents();
    });
  }
  document.querySelector("[data-board=work]").click();
  byId("flowFilter").addEventListener("click", event => {
    filtered = !filtered;
    event.currentTarget.setAttribute("aria-pressed", String(filtered));
    showEvents();
  });
}
