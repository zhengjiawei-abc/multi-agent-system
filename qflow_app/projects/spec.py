from __future__ import annotations

import re
from typing import Any, Dict


def safe_repo_name(name: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", name).strip(".-")
    return safe[:80] or "quantumflow-project"


def target_key_for_agent(agent_id: str, title: str = "") -> str:
    spec = analyze_business_spec(title, "") if title else {}
    if spec.get("scope") == "frontend_only" and spec.get("framework") == "vue3":
        return {
            "master": "project/README.md",
            "frontend": "project/src/App.vue",
            "backend": "project/docs/api-assumption.md",
            "reviewer": "project/docs/review-checklist.md",
            "tester": "project/tests/book.spec.js",
        }.get(agent_id, "runtime/server.py")
    return {
        "master": "project/README.md",
        "frontend": "project/app/static/app.js",
        "backend": "project/app/main.py",
        "reviewer": "project/docs/review-checklist.md",
        "tester": "project/tests/test_smoke.py",
    }.get(agent_id, "runtime/server.py")


def analyze_business_spec(title: str, task_id: str) -> Dict[str, Any]:
    raw_title = title.replace("\n", " ").strip() or "业务管理系统"
    lowered = raw_title.lower()
    frontend_only = any(word in lowered for word in ["前端", "frontend", "ui", "页面"]) and not any(
        word in lowered for word in ["后端", "接口", "api", "数据库", "全栈"]
    )
    framework = "vue3" if any(word in lowered for word in ["vue3", "vue 3", "vue"]) else "vanilla"
    library_signal = any(
        word in lowered
        for word in [
            "图书",
            "图书馆",
            "书籍",
            "借阅",
            "馆藏",
            "库存",
            "归还",
            "library",
            "book",
            "catalog",
            "isbn",
        ]
    )
    library_signal = library_signal or (
        any(word in lowered for word in ["langchain", "faiss", "gpt-4v", "gpt4v", "embedding", "semantic"])
        and any(word in lowered for word in ["fastapi", "python", "vue", "api", "检索", "识别", "多模态"])
    )
    if library_signal:
        domain = "library"
        entity_label = "图书"
        owner_label = "馆藏管理员"
        seed_items = ["《人月神话》", "《代码大全》", "《深入理解计算机系统》"]
    elif any(word in lowered for word in ["客户", "crm", "客服", "销售"]):
        domain = "crm"
        entity_label = "客户"
        owner_label = "客户经理"
        seed_items = ["重点客户跟进", "合同续签提醒", "售后问题处理"]
    elif any(word in lowered for word in ["订单", "电商", "商城", "交易"]):
        domain = "order"
        entity_label = "订单"
        owner_label = "运营负责人"
        seed_items = ["待支付订单", "发货异常订单", "售后退款订单"]
    elif any(word in lowered for word in ["员工", "人事", "hr", "考勤"]):
        domain = "hr"
        entity_label = "员工事项"
        owner_label = "HR 负责人"
        seed_items = ["入职资料确认", "考勤异常处理", "绩效面谈安排"]
    elif any(word in lowered for word in ["项目", "研发", "开发", "代码", "仓库"]):
        domain = "development"
        entity_label = "开发任务"
        owner_label = "技术负责人"
        seed_items = ["前端页面实现", "后端接口联调", "测试验收通过"]
    else:
        domain = "generic"
        entity_label = "业务事项"
        owner_label = "负责人"
        seed_items = ["需求确认", "执行推进", "结果验收"]
    blueprint = build_system_blueprint(raw_title, domain, entity_label, owner_label)
    return {
        "task_id": task_id,
        "title": raw_title,
        "entity_label": entity_label,
        "owner_label": owner_label,
        "seed_items": seed_items,
        "domain": domain,
        "framework": framework,
        "scope": "frontend_only" if frontend_only else "fullstack",
        "blueprint": blueprint,
    }


def build_system_blueprint(raw_text: str, domain: str, entity_label: str, owner_label: str) -> Dict[str, Any]:
    text = raw_text.strip()
    lowered = text.lower()
    has_auth = bool(re.search(r"登录|注册|认证|权限|角色|auth|login|user", text, re.I))
    has_search = bool(re.search(r"搜索|检索|筛选|查询|search|filter|semantic|faiss|向量", text, re.I))
    has_media = bool(re.search(r"多模态|图片|拍照|封面|识别|ocr|vision|gpt-?4v", text, re.I))
    has_inventory = bool(re.search(r"库存|入库|出库|馆藏|借阅|归还|订单|状态|流转", text, re.I))
    has_report = bool(re.search(r"统计|报表|看板|dashboard|分析", text, re.I))

    modules = [
        {"name": f"{entity_label}管理", "description": f"{entity_label}列表、详情、创建、编辑和状态维护。"},
        {"name": "运行与验收", "description": "健康检查、启动脚本、烟测和 Reviewer 清单。"},
    ]
    if has_auth:
        modules.insert(0, {"name": "用户认证与权限", "description": "登录态、角色边界和受保护接口。"})
    if has_search:
        modules.append({"name": "检索与筛选", "description": "关键词检索、条件筛选和语义检索接口占位。"})
    if has_media:
        modules.append({"name": "多模态识别", "description": "图片上传/识别流程和外部 AI 服务接入占位。"})
    if has_inventory:
        modules.append({"name": "状态流转", "description": "核心业务状态切换、审计事件和异常反馈。"})
    if has_report:
        modules.append({"name": "统计看板", "description": "总量、状态分布和关键指标。"})

    statuses = ["pending", "active", "blocked", "done"]
    if domain == "library":
        statuses = ["available", "borrowed", "reserved", "maintenance"]
    elif domain == "order":
        statuses = ["pending", "paid", "shipping", "refunded"]
    elif domain == "crm":
        statuses = ["lead", "contacted", "negotiating", "won"]

    entities = [
        {
            "name": entity_label,
            "fields": ["id", "title", "owner", "status", "priority", "created_at", "updated_at"],
            "statuses": statuses,
        }
    ]
    if has_auth:
        entities.append(
            {
                "name": "用户",
                "fields": ["id", "name", "role", "last_login"],
                "statuses": ["active", "disabled"],
            }
        )
    if has_media:
        entities.append(
            {
                "name": "识别任务",
                "fields": ["id", "image_url", "result", "confidence", "status"],
                "statuses": ["queued", "matched", "failed"],
            }
        )

    api_prefix = "tasks"
    if domain == "library":
        api_prefix = "books"
    elif domain == "crm":
        api_prefix = "customers"
    elif domain == "order":
        api_prefix = "orders"
    elif domain == "hr":
        api_prefix = "employees"

    endpoints = [
        f"GET /api/{api_prefix}",
        f"POST /api/{api_prefix}",
        f"PATCH /api/{api_prefix}/{{id}}",
        "GET /api/health",
    ]
    if has_search:
        endpoints.append(f"GET /api/{api_prefix}/search")
    if has_report:
        endpoints.append(f"GET /api/{api_prefix}/stats")
    if has_media:
        endpoints.append(f"POST /api/{api_prefix}/vision-match")

    views = [
        f"{entity_label}列表页",
        f"{entity_label}创建/编辑表单",
        "状态流转操作区",
    ]
    if has_search:
        views.append("检索筛选区")
    if has_report:
        views.append("统计看板")
    if has_media:
        views.append("多模态识别入口")

    workflows = [
        f"{owner_label}创建{entity_label}并进入默认状态。",
        f"使用者按关键词/状态定位{entity_label}。",
        f"{owner_label}更新状态，系统记录更新时间并刷新前端。",
    ]
    if has_auth:
        workflows.insert(0, "用户登录后按角色进入对应工作台。")
    if has_media:
        workflows.append("上传图片后生成识别结果，并与现有业务数据匹配。")

    acceptance = [
        "项目必须包含可运行入口、前端页面、后端 API、测试和 Review 清单。",
        "生成内容必须引用需求里的实体、流程和技术栈，不能只改标题。",
        "前后端接口路径、字段名、状态枚举必须一致。",
        "空状态、异常请求和核心状态流转必须有可见反馈。",
    ]
    if "mysql" in lowered or "redis" in lowered or "faiss" in lowered or "langchain" in lowered:
        acceptance.append("外部中间件或 AI 能力未真实接入时，必须保留清晰的适配层/占位接口，不能伪装已上线。")

    return {
        "summary": f"按需求生成 {entity_label} 领域系统，而不是通用任务模板。",
        "roles": [owner_label, "普通使用者", "Reviewer"],
        "modules": modules,
        "entities": entities,
        "api_prefix": api_prefix,
        "endpoints": endpoints,
        "views": views,
        "workflows": workflows,
        "acceptance": acceptance,
        "signals": {
            "auth": has_auth,
            "search": has_search,
            "media": has_media,
            "inventory": has_inventory,
            "report": has_report,
        },
    }
