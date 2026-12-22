import { flowState } from "./state.js";

const by = id => document.getElementById(id);
const presets = [
  {id:"default",name:"不附加业务规范",rules:[]},
  {id:"commerce",name:"电商 · 订单与支付",rules:[
    "金额使用整数分或定点数，禁止二进制浮点参与结算。",
    "提交订单须支持幂等，重复请求不得重复扣库存。",
    "为库存不足、重复提交和非法金额编写测试。"
  ]},
  {id:"enterprise",name:"企业后台 · 权限与审计",rules:[
    "服务端按角色与资源归属校验权限，不依赖前端隐藏按钮。",
    "关键变更记录操作者、发生时间和结果，日志不得写入敏感信息。",
    "覆盖越权访问及正常授权操作的测试。"
  ]},
  {id:"web",name:"Web · 组件与交互",rules:[
    "视图组件与网络请求分层，不在渲染函数内重复注册事件。",
    "表单有可访问名称，提交中禁止重复操作，失败时保留输入。",
    "页面包含加载、无数据和请求失败三种状态。"
  ]}
];
const defaults = ["按原需求检查功能完整性和前后端契约。","核对测试覆盖与异常处理；审查通过后执行运行验证。"];
const key = () => "qf:review:1:" + (flowState.currentUser?.id ?? "guest");
let owner, data;
function valid(row) {
  return row && typeof row.id === "string" && row.id.startsWith("custom-") &&
    typeof row.name === "string" && row.name.trim() && row.name.length <= 64 &&
    Array.isArray(row.rules) && row.rules.length && row.rules.length <= 12 &&
    row.rules.every(r => typeof r === "string" && r.trim() && r.length <= 200);
}
function load() {
  if (owner === key()) return;
  owner = key();
  data = {selected:"default", rows:[]};
  try {
    const saved = JSON.parse(localStorage.getItem(owner));
    if (saved?.rows?.every(valid)) data = saved;
  } catch {}
}
const all = () => [...presets,...data.rows];
const current = () => all().find(row => row.id === data.selected) || presets[0];
export function activePolicy() {
  load();
  const {name,rules} = current();
  return rules.length ? {name, rules:[...rules]} : null;
}
function choices(el,id) {
  el.replaceChildren(...all().map(row => new Option(row.name,row.id)));
  el.value = id;
}
function paint() {
  load();
  const row = current();
  choices(by("policyChoice"),row.id);
  for (const button of document.querySelectorAll(".policyPick")) {
    button.textContent = "规范 · " + row.name;
    button.title = "修改下一次任务的代码规范：" + row.name;
  }
  by("policyPreview").replaceChildren(...(row.rules.length ? row.rules : defaults).map(text => {
    const li = document.createElement("li");
    li.textContent = text;
    return li;
  }));
}
function save(next) {
  try { localStorage.setItem(owner,JSON.stringify(next)); }
  catch {
    alert("本机存储不可用，未修改已选规范。");
    paint();
    return false;
  }
  data = next;
  paint();
  return true;
}
function edit(row) {
  const library = by("policyLibrary");
  const existing = row?.id?.startsWith("custom-");
  const template = row?.id && !existing && row.id !== "default";
  library.replaceChildren(new Option("不使用模板，直接填写", ""),
    ...all().filter(item => item.id !== "default").map(item => new Option(item.name, item.id)));
  library.value = existing || template ? row.id : "";
  by("policyEditor").dataset.id = existing ? row.id : "";
  by("policyName").value = template || row?.id === "default" ? "" : row?.name || "";
  by("policyRules").value = (row?.rules || []).join("\n");
  by("policyNew").hidden = !library.value;
  by("policyCopy").hidden = by("policyRemove").hidden = !existing;
  by("policyReset").hidden = current().id === "default";
  by("policyMessage").textContent = template ? "规则已填入，可直接修改。留空名称可启用原模板。" : "";
  by("policyName").required = !template;
}
export function openStandards() {
  load();
  edit(current());
  by("policyDialog").showModal();
}
function review({detail:{task,events}}) {
  by("reviewTask").textContent = task?.title || "尚未选择任务";
  const policy = task?.review_profile;
  by("reviewApplied").textContent = !task ? "在协作看板选择任务后查看评审记录。" :
    policy ? "已锁定 · " + policy.name + " / " + policy.version :
    events.some(e => e.type === "review_policy") ? "基础审查 · 无附加业务规范" : "未记录自定义规范";
  const log = by("reviewLog");
  log.replaceChildren();
  for (const e of events) {
    if (e.agent_id !== "reviewer") continue;
    if (e.output?.id) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.dataset.artifact = e.output.id;
      btn.dataset.run = task.id;
      btn.dataset.role = e.agent_id;
      if (e.output.path) btn.dataset.path = e.output.path;
      btn.textContent = "查看评审报告 #" + e.output.id + " ↗";
      log.append(btn);
    } else if (["review_returned","review_passed","review_arbitration","decision_retry"].includes(e.type)) {
      const p = document.createElement("p");
      p.textContent = e.message;
      p.className = e.type;
      log.append(p);
    }
  }
  if (!log.children.length) log.textContent = task?.status === "blocked" ? "任务阻塞，未获得有效报告。" : "代码与测试交接后自动评审。";
}
export function bindStandards() {
  const dialog = by("policyDialog");
  const close = () => dialog.close();
  document.addEventListener("teamtrace",review);
  document.addEventListener("review-settings",openStandards);
  document.addEventListener("review-user",() => {
    if (owner !== key()) { close(); paint(); }
  });
  document.querySelectorAll("[data-policy-open]").forEach(b => b.onclick = openStandards);
  by("policyClose").onclick = close;
  by("policyChoice").onchange = e => save({...data,selected:e.target.value});
  by("policyLibrary").onchange = e => edit(all().find(row => row.id === e.target.value));
  by("policyNew").onclick = () => {edit();by("policyName").focus();};
  by("policyCopy").onclick = () => edit({name:by("policyName").value.slice(0,58)+" · 副本", rules:by("policyRules").value.split("\n")});
  by("policyReset").onclick = () => {
    if (save({...data,selected:"default"})) close();
  };
  by("policyRemove").onclick = () => {
    const id = by("policyEditor").dataset.id;
    if (!confirm("删除本机的这份规范？不影响已提交的任务。")) return;
    if (save({selected:data.selected === id ? "default" : data.selected,rows:data.rows.filter(row => row.id !== id)})) edit(current());
  };
  by("policyEditor").onsubmit = e => {
    e.preventDefault();
    const id = e.target.dataset.id || "custom-" + Date.now();
    const name = by("policyName").value.trim();
    const rules = by("policyRules").value.split("\n").map(s => s.trim()).filter(Boolean);
    const preset = presets.find(p => p.id === by("policyLibrary").value);
    if (preset && !name && JSON.stringify(rules) === JSON.stringify(preset.rules)) {
      if (save({...data, selected:preset.id})) close();
      return;
    }
    const row = {name,id,rules};
    const msg = by("policyMessage");
    if (!valid(row) || new Set(rules).size !== rules.length || [name,...rules].some(v => /[\p{C}\p{Zl}\p{Zp}]/u.test(v))) {
      msg.textContent = "填写名称及 1–12 条不重复规则，每条不超过 200 字。";return;
    }
    if (all().some(r => r.id !== id && r.name === name)) {
      msg.textContent = "名称已使用，请换一个名称。";return;
    }
    if (save({selected:id, rows:[...data.rows.filter(r => r.id !== id),row]})) close();
  };
  paint();
}
