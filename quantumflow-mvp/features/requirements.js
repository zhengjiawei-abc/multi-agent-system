import { els } from "./dom.js";
import { agentById } from "./dashboard.js";
import { escapeHtml } from "./desktop.js";

export function inferBusinessSpec(title) {
  const text = String(title || "").toLowerCase();
  const frontendOnly = /(前端|frontend|ui|页面|界面)/.test(text) && !/(后端|接口|api|数据库|全栈|fullstack)/.test(text);
  const framework = /(vue3|vue 3|vue)/.test(text) ? "vue3" : "vanilla";
  const base = {
    domain: "generic",
    framework,
    scope: frontendOnly ? "frontend_only" : "fullstack",
    entityLabel: "业务事项",
    ownerLabel: "负责人",
    seedItems: ["需求确认", "执行推进", "结果验收"],
  };
  const librarySignal = /(图书|图书馆|书籍|借阅|馆藏|库存|归还|library|book|catalog|isbn)/.test(text)
    || (/(langchain|faiss|gpt-?4v|embedding|semantic|redis|mysql)/.test(text) && /(fastapi|python|vue|api|后端|检索|识别|多模态)/.test(text));
  if (librarySignal) {
    return {
      ...base,
      domain: "library",
      entityLabel: "图书",
      ownerLabel: "馆藏管理员",
      seedItems: ["人月神话", "代码大全", "深入理解计算机系统"],
    };
  }
  if (/(客户|crm|客服|销售)/.test(text)) {
    return { ...base, domain: "crm", entityLabel: "客户", ownerLabel: "客户经理", seedItems: ["重点客户跟进", "合同续签提醒", "售后问题处理"] };
  }
  if (/(订单|电商|商城|交易)/.test(text)) {
    return { ...base, domain: "order", entityLabel: "订单", ownerLabel: "运营负责人", seedItems: ["待支付订单", "发货异常订单", "售后退款订单"] };
  }
  if (/(员工|人事|hr|考勤)/.test(text)) {
    return { ...base, domain: "hr", entityLabel: "员工事项", ownerLabel: "HR 负责人", seedItems: ["入职资料确认", "考勤异常处理", "绩效面谈安排"] };
  }
  if (/(oa|办公|审批|请假|报销|流程|公文|公告|会议)/.test(text)) {
    return { ...base, domain: "oa", entityLabel: "OA流程", ownerLabel: "行政负责人", seedItems: ["请假审批", "费用报销", "会议室预定"] };
  }
  if (/(项目|研发|开发|代码|仓库)/.test(text)) {
    return { ...base, domain: "development", entityLabel: "开发任务", ownerLabel: "技术负责人", seedItems: ["前端页面实现", "后端接口联调", "测试验收通过"] };
  }
  return base;
}

export function isVue3FrontendSpec(spec) {
  return spec.scope === "frontend_only" && spec.framework === "vue3";
}

export function analyzeRequirementText(rawText = "") {
  const text = String(rawText || "").trim();
  const spec = inferBusinessSpec(text);
  const normalized = text.replace(/\s+/g, " ");
  const title = requirementTitleFromText(text, spec);
  const featureHints = [
    ["登录/权限", /(登录|注册|权限|角色|用户|账号|auth|login)/i],
    ["列表/检索", /(列表|搜索|筛选|排序|分页|查询|filter|search)/i],
    ["表单/编辑", /(新增|创建|编辑|修改|删除|表单|录入|submit|form)/i],
    ["状态流转", /(状态|审批|流转|待办|完成|驳回|审核|review)/i],
    ["数据持久化", /(数据库|存储|mysql|sqlite|持久化|保存|数据)/i],
    ["借阅/库存", /(借阅|归还|馆藏|库存|入库|book|library)/i],
    ["多模态/语义检索", /(多模态|封面|识别|gpt-4v|langchain|faiss|语义|向量|embedding)/i],
    ["运行预览", /(运行|预览|部署|启动|页面|界面|web ui)/i],
  ];
  const features = featureHints.filter(([, pattern]) => pattern.test(text)).map(([label]) => label);
  if (!features.length) features.push(`${spec.entityLabel || "业务"}管理`, "基础增删改查", "验收反馈");
  const acceptance = extractRequirementBullets(text, /(验收|完成标准|acceptance|测试|必须|需要|应当|要)/i);
  const constraints = extractRequirementBullets(text, /(约束|限制|不能|不要|必须|技术栈|兼容|安全|权限|性能)/i);
  const risks = [];
  if (text.length < 40) risks.push("需求文本偏短，Agent 可能只能生成通用模板。");
  if (!/(验收|测试|通过|标准|acceptance)/i.test(text)) risks.push("缺少明确验收标准，已补充基础运行和 Review 门禁。");
  if (!/(用户|角色|管理员|客户|负责人|agent|开发者)/i.test(text)) risks.push("缺少目标用户或角色描述，技术书会要求先明确默认角色。");
  const owners = recommendRequirementOwners(text, spec);
  return {
    rawText: text,
    title,
    spec,
    domainLabel: spec.entityLabel || "通用业务",
    features,
    owners,
    confidence: Math.min(96, Math.max(45, 54 + features.length * 7 + acceptance.length * 6 - risks.length * 8)),
    scope: `围绕“${title}”实现：${features.join("、")}；需求原文长度 ${text.length} 字，必须以需求理解和验收标准驱动代码。`,
    userStories: [
      `作为${spec.ownerLabel || "业务负责人"}，我需要围绕${spec.entityLabel || "业务事项"}完成核心操作。`,
      `作为使用者，我需要页面/接口能直接运行，并能看到真实状态反馈。`,
    ],
    acceptance: [
      ...acceptance,
      "实现必须贴合需求文本，不允许生成无关通用模板。",
      "运行入口、核心交互、异常/空状态和 Review 记录必须完整。",
      "测试 Agent 需要基于需求文本补充可执行或可检查的验收点。",
    ].slice(0, 8),
    constraints: [
      ...constraints,
      "所有 Agent 必须引用同一份技术书，不允许各写各的理解。",
    ].slice(0, 6),
    risks,
    summary: `识别为${spec.entityLabel || "通用业务"}需求，建议 ${owners.map((id) => agentById(id)?.name || id).join("、")} 参与。`,
  };
}

export function requirementTitleFromText(text, spec) {
  const firstLine = text.split(/\r?\n/).map((line) => line.trim()).find(Boolean) || "";
  const cleaned = firstLine.replace(/^(需求|标题|任务|prd|#)+[:：\s-]*/i, "").slice(0, 42);
  if (cleaned.length >= 6) return cleaned;
  return `${spec.entityLabel || "业务"}需求实现`;
}

export function extractRequirementBullets(text, sectionPattern) {
  const lines = text
    .split(/\r?\n/)
    .map((line) => line.trim().replace(/^[-*·\d.、\s]+/, ""))
    .filter((line) => line.length >= 6 && line.length <= 120);
  return lines.filter((line) => sectionPattern.test(line)).slice(0, 4);
}

export function recommendRequirementOwners(text, spec) {
  const owners = new Set(["frontend", "tester", "reviewer"]);
  if (spec.scope !== "frontend_only" || /(后端|接口|api|数据库|mysql|sqlite|服务|鉴权|权限)/i.test(text)) owners.add("backend");
  return [...owners];
}

export function renderRequirementReview(review) {
  if (!review) {
    if (els.requirementReaderOutput) els.requirementReaderOutput.textContent = "打开需求工作台";
    if (els.requirementReviewOutput) els.requirementReviewOutput.textContent = "等待需求文本。";
    return;
  }
  if (els.requirementReaderOutput) {
    els.requirementReaderOutput.textContent = `${review.confidence}% / ${review.features.slice(0, 2).join("、")}`;
  }
  if (!els.requirementReviewOutput) return;
  els.requirementReviewOutput.innerHTML = `
    <strong>${escapeHtml(review.title)}</strong>
    <span>理解置信度 ${escapeHtml(String(review.confidence))}% / ${escapeHtml(review.summary)}</span>
    <ul>
      ${review.features.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}
      ${review.risks.map((item) => `<li class="warn">${escapeHtml(item)}</li>`).join("")}
    </ul>
  `;
}
