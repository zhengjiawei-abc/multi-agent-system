const roles = [
  ["master", "01", "团队负责人", "拆分需求，定义接口与验收条件", "#e9b959"],
  ["frontend", "02 A", "前端开发", "根据契约开发界面，核对后端实现", "#a997ff"],
  ["backend", "02 B", "后端开发", "明确接口与数据约束，核对页面调用", "#49cce1"],
  ["tester", "03", "测试工程师", "读取双方实现，编写用例并运行验证", "#57dcbc"],
  ["reviewer", "04", "代码审查者", "核对实现和用例，批准或退回责任人", "#ff889d"],
];
const get = id => document.getElementById(id);
function node(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
}

function fileButton(file, task, label) {
  const button = node("button", label);
  button.dataset.artifact = file.id;
  button.dataset.run = task.id;
  if (file.role) button.dataset.role = file.role;
  if (file.path) button.dataset.path = file.path;
  button.title = label;
  return button;
}

function paintTeam({task, events, names, deliveries}, openDelivery) {
  const expanded = new Set([...document.querySelectorAll("details[data-group][open]")].map(el => el.dataset.group));
  function group(key, label) {
    const el = node("details", "");
    el.dataset.group = task.id + ":" + key;
    el.open = expanded.has(el.dataset.group);
    el.append(node("summary", label));
    return el;
  }
  const blocked = task?.status === "blocked";
  const complete = events.some(e => e.type === "collab_done");
  const skipped = events.some(e => e.type === "peer_skipped");
  const cards = roles.map(([id, step, name, description, color]) => {
    const own = events.filter(e => e.agent_id === id);
    const intake = own.findLast(e => e.inputs && e.type !== "peer_started");
    const outputs = own.filter(e => e.output);
    const file = outputs.at(-1)?.output;
    const card = node("article", "");
    card.style.setProperty("--role", color);
    const head = node("header", "");
    head.append(node("small",step), node("strong",name));
    if (file) head.append(node("em", file.source + (outputs.length > 1 ? " · v" + outputs.length : "")));
    if (id === "reviewer") {
      const settings = node("button", "配置规范");
      settings.type = "button";
      settings.dataset.reviewSettings = "true";
      head.append(settings);
    }
    card.append(head);
    const latest = own.findLast(e => !["task_created","task_archived","dispatch","work_started","code_generated","done"].includes(e.type));
    let text = latest?.message || description;
    if (complete && id === "tester") text = "已执行运行验证，结果通过。";
    if (file && skipped && ["frontend","backend"].includes(id)) text = "已交付模板实现，未进行模型互审。";
    if (blocked && id === "master") {
      card.classList.add("needs-attention");
      text = events.findLast(e => e.type === "blocked")?.message || "任务阻塞，当前记录缺少具体原因。";
      const retry = node("button", "编辑原需求");
      retry.type = "button";
      retry.dataset.editRequest = task.id;
      retry.title = "填回需求框，修改后按当前模型与规范创建新任务，不会自动提交";
      head.append(retry);
    }
    const activity = node("p", text);
    activity.title = text;
    card.append(activity);
    const chosen = own.findLast(e => e.type === "decision_selected" || e.type === "decision_unavailable");
    if (chosen) {
      const panel = group(id + ":choice", chosen.type === "decision_selected" ? "方案比较与验证" : "方案生成不可用");
      const start = own.lastIndexOf(chosen);
      const candidates = own[start-1];
      if (candidates?.type === "decision_options") panel.append(node("p", candidates.message));
      for (const item of own.slice(start).filter(e => e.type.startsWith("decision_"))) {
        panel.append(node("p", item.message));
      }
      card.append(panel);
    }
    if (intake?.inputs.length) {
      const refs = node("footer","读取 ");
      for (const ref of intake.inputs) {
        const label = (names.get(ref.role) || ref.role) + (ref.path ? " · " + ref.path.split("/").pop() : "");
        refs.append(ref.id ? fileButton(ref, task, label) : node("span",label));
      }
      card.append(refs);
    }
    if (file?.id) {
      const members = file.files || [file];
      const list = group(id + ":files", members.length + " 个文件 · 展开查看");
      for (const item of members) list.append(fileButton(item,task,item.path + " ↗"));
      card.append(members.length > 1 ? list : fileButton(file,task,file.path + " ↗"));
    }
    return card;
  });
  get("deskTitle").textContent = task ? "#" + task.id.slice(-7) + " · " + task.title : "团队分工";
  get("deskRoles").replaceChildren(...cards.map(c => c.cloneNode(true)));
  get("workRoles").replaceChildren(...cards);
  const delivery = task && deliveries.find(d => d.task_id === task.id);
  const feed = get("workFeed");
  feed.previousElementSibling.textContent = "交接记录";
  if (delivery) {
    const button = node("button","查看运行与交付 ↗");
    button.onclick = () => openDelivery(delivery.id);
    feed.previousElementSibling.append(button);
  }
  const rows = events.filter(e => !["task_archived","done","work_started"].includes(e.type)).reverse().map(e => {
    const li = node("li", "");
    const time = e.created_at?.slice(11,19) || "";
    li.append(node("time",time), node("b",names.get(e.agent_id) || e.agent_id), node("p",e.message));
    if (e.type === "peer_started") {
      for (const ref of e.inputs || []) {
        if (ref.id) li.append(fileButton(ref, task, (names.get(ref.role) || ref.role) + " · " + (ref.path || "初稿") + " ↗ "));
      }
    }
    if (e.output?.id) {
      for (const item of e.output.files || [e.output]) {
        li.append(fileButton(item, task, (item.path || "查看此版") + " ↗"));
      }
    }
    if (/blocked|skipped|revise|revision|unavailable|review_returned|decision_retry/.test(e.type)) li.className = "notice";
    return li;
  });
  if (task) feed.previousElementSibling.firstChild.nodeValue = "交接记录 · " + rows.length;
  feed.replaceChildren(...(rows.length ? rows : [node("li",task ? "没有此任务的交接记录。" : "提交需求后，这里会显示每次交接、审查意见和验证结果。")]));
}

export function bindDesk(switchView, submit, openDelivery) {
  document.addEventListener("click", event => {
    if (event.target.closest?.("[data-review-settings]")) document.dispatchEvent(new Event("review-settings"));
  });
  let current;
  document.addEventListener("teamtrace", e => {
    current = e.detail.task;
    paintTeam(e.detail, openDelivery);
  });
  document.addEventListener("click", event => {
    const edit = event.target.closest?.("[data-edit-request]");
    if (!edit || current?.status !== "blocked" || edit.dataset.editRequest !== current.id) return;
    const input = get("quickTaskInput");
    if (input.value.trim() && input.value !== current.title && !confirm("用原需求替换输入框中未提交的内容？")) return;
    if (edit.closest("#deskRoles")) get("goBoard").click();
    input.value = current.title;
    input.focus();
    input.setSelectionRange(input.value.length, input.value.length);
  });
  for (const [id,key] of [["explorerTabs","explorer"],["inspectorTabs","inspector"]]) {
    const tabs = get(id);
    for (const button of tabs.children) button.onclick = () => {
      tabs.parentElement.dataset[key] = button.dataset[key];
      for (const tab of tabs.children) tab.setAttribute("aria-pressed",String(tab === button));
    };
  }
  const filter = () => {
    const query = get("fileQuery").value.trim().toLowerCase();
    let matches = 0;
    for (const item of get("fileTree").children) {
      item.hidden = !item.dataset.file.toLowerCase().includes(query);
      if (!item.hidden) matches++;
    }
    get("fileEmpty").hidden = !!matches;
  };
  get("fileQuery").oninput = filter;
  get("repoList").addEventListener("click", e => {
    if (!e.target.closest("[data-repo]")) return;
    get("fileQuery").value = "";
    filter();
    get("explorerTabs").firstElementChild.click();
  });
  get("goBoard").onclick = () => {
    switchView("warRoom");
    document.querySelector("[data-board=work]").click();
  };
  for (const id of ["returnTeam","returnCode"]) {
    get(id).onclick = () => {
      const deliveryId = get("deliveryChoice").value;
      document.dispatchEvent(new CustomEvent("selectdelivery", {detail:deliveryId}));
      if (id === "returnTeam") get("goBoard").click();
      else switchView("community", {worldPanel:"codePanel"});
    };
  }
  get("teamRequest").onsubmit = async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const input = form.querySelector("textarea");
    const output = form.querySelector("output");
    output.textContent = "";
    if (!input.value.trim()) return;
    const draft = input.value;
    if (await submit(draft, {form})) {
      if (input.value === draft) input.value = "";
      output.textContent = "已加入团队队列";
    } else output.textContent = "提交失败，请检查服务连接。";
  };
}
