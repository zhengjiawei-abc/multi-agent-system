from __future__ import annotations

import json
from typing import Any, Dict

from qflow_app.projects.fullstack import (
    generated_backend_main_py,
    generated_frontend_app_js,
    generated_project_readme,
    generated_review_checklist,
    generated_smoke_tests,
    generated_workspace_css,
    generated_workspace_index_html,
)
from qflow_app.projects.library import (
    generated_library_backend_main_py,
    generated_library_frontend_app_js,
    generated_library_readme,
    generated_library_review_checklist,
    generated_library_smoke_tests,
    generated_vue3_frontend_readme,
    generated_vue3_frontend_review,
    generated_vue3_library_app_vue,
    generated_vue3_library_css,
    generated_vue3_library_test_js,
)
from qflow_app.projects.spec import analyze_business_spec, safe_repo_name


def business_project_files(title: str, task_id: str) -> Dict[str, str]:
    spec = analyze_business_spec(title, task_id)
    safe_title = spec["title"]
    entity_label = spec["entity_label"]
    owner_label = spec["owner_label"]
    if spec["domain"] == "library" and spec["scope"] != "frontend_only":
        return library_fullstack_project_files(task_id, safe_title, spec)
    if spec["scope"] == "frontend_only" and spec["framework"] == "vue3":
        return vue3_frontend_project_files(task_id, safe_title, spec)
    return {
        "README.md": generated_project_readme(task_id, safe_title, spec),
        "requirements.txt": "fastapi>=0.110\nuvicorn>=0.29\npydantic>=2\nhttpx>=0.27\n",
        "start.ps1": '$ErrorActionPreference = "Stop"\npython -m uvicorn app.main:app --host 127.0.0.1 --port 9000\n',
        "start.bat": "@echo off\npython -m uvicorn app.main:app --host 127.0.0.1 --port 9000\n",
        "app/__init__.py": "",
        "app/main.py": generated_backend_main_py(task_id, safe_title, spec),
        "app/static/index.html": generated_workspace_index_html(safe_title),
        "app/static/styles.css": generated_workspace_css(),
        "app/static/app.js": generated_frontend_app_js(task_id, safe_title, spec),
        "tests/test_smoke.py": generated_smoke_tests(task_id, safe_title, spec),
        "docs/review-checklist.md": generated_review_checklist(task_id, safe_title, spec),
    }


def library_fullstack_project_files(task_id: str, title: str, spec: Dict[str, Any]) -> Dict[str, str]:
    return {
        "README.md": generated_library_readme(task_id, title),
        "requirements.txt": "fastapi>=0.110\nuvicorn>=0.29\npydantic>=2\nhttpx>=0.27\n",
        "start.ps1": '$ErrorActionPreference = "Stop"\npython -m uvicorn app.main:app --host 127.0.0.1 --port 9000\n',
        "start.bat": "@echo off\npython -m uvicorn app.main:app --host 127.0.0.1 --port 9000\n",
        "app/__init__.py": "",
        "app/main.py": generated_library_backend_main_py(task_id, title),
        "app/static/index.html": """<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>多模态智能图书馆管理系统</title>
    <link rel="stylesheet" href="/static/styles.css" />
  </head>
  <body>
    <div id="app"></div>
    <script src="/static/app.js"></script>
  </body>
</html>
""",
        "app/static/styles.css": "/* styles are injected by app.js so previews never degrade to unstyled HTML. */\n",
        "app/static/app.js": generated_library_frontend_app_js(task_id, title),
        "tests/test_smoke.py": generated_library_smoke_tests(task_id),
        "docs/review-checklist.md": generated_library_review_checklist(task_id, title),
    }


def vue3_frontend_project_files(task_id: str, title: str, spec: Dict[str, Any]) -> Dict[str, str]:
    books = [
        {"title": "人月神话", "author": "Frederick P. Brooks", "category": "软件工程", "status": "在馆"},
        {"title": "代码大全", "author": "Steve McConnell", "category": "编程实践", "status": "借出"},
        {
            "title": "深入理解计算机系统",
            "author": "Randal E. Bryant",
            "category": "计算机系统",
            "status": "预约",
        },
    ]
    return {
        "README.md": generated_vue3_frontend_readme(task_id, title, spec),
        "package.json": json.dumps(
            {
                "name": safe_repo_name(title)[:48] or "quantumflow-vue3-library",
                "version": "0.1.0",
                "private": True,
                "type": "module",
                "scripts": {
                    "dev": "vite --host 127.0.0.1",
                    "build": "vite build",
                    "test": "node tests/book.spec.js",
                },
                "dependencies": {"@vitejs/plugin-vue": "^5.0.0", "vite": "^5.0.0", "vue": "^3.4.0"},
                "devDependencies": {},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        "index.html": """<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Vue3 图书管理系统</title>
    <link rel="stylesheet" href="/src/style.css" />
  </head>
  <body>
    <div id="app"></div>
    <script type="module" src="/src/main.js"></script>
  </body>
</html>
""",
        "src/main.js": "import {createApp} from 'vue';\nimport App from './App.vue';\ncreateApp(App).mount('#app');\n",
        "vite.config.js": "import vue from '@vitejs/plugin-vue';\nexport default {plugins:[vue()]};\n",
        "src/App.vue": generated_vue3_library_app_vue(title, books),
        "src/style.css": generated_vue3_library_css(),
        "tests/book.spec.js": generated_vue3_library_test_js(task_id),
        "docs/api-assumption.md": generated_code_text(task_id, title, "backend"),
        "docs/review-checklist.md": generated_vue3_frontend_review(task_id, title),
    }


def generated_code_text(task_id: str, title: str, owner_id: str) -> str:
    safe_title = title.replace("\n", " ").strip() or "QuantumFlow Generated Project"
    spec = analyze_business_spec(safe_title, task_id)
    if spec["domain"] == "library" and spec["scope"] != "frontend_only":
        if owner_id == "frontend":
            return generated_library_frontend_app_js(task_id, safe_title)
        if owner_id == "backend":
            return generated_library_backend_main_py(task_id, safe_title)
        if owner_id == "tester":
            return generated_library_smoke_tests(task_id)
        if owner_id == "reviewer":
            return generated_library_review_checklist(task_id, safe_title)
        return generated_library_readme(task_id, safe_title)
    if spec["scope"] == "frontend_only" and spec["framework"] == "vue3":
        books = [
            {"title": "人月神话", "author": "Frederick P. Brooks", "category": "软件工程", "status": "在馆"},
            {"title": "代码大全", "author": "Steve McConnell", "category": "编程实践", "status": "借出"},
            {
                "title": "深入理解计算机系统",
                "author": "Randal E. Bryant",
                "category": "计算机系统",
                "status": "预约",
            },
        ]
        if owner_id == "frontend":
            return generated_vue3_library_app_vue(safe_title, books)
        if owner_id == "backend":
            return "# API 约束说明\n\n本次需求被识别为 Vue3 前端页面任务，Backend Agent 不强行生成后端服务。\n\n- GET /api/books：读取图书列表。\n- POST /api/books：新增图书。\n- PATCH /api/books/{id}：更新借阅状态。\n"
        if owner_id == "tester":
            return generated_vue3_library_test_js(task_id)
        if owner_id == "reviewer":
            return generated_vue3_frontend_review(task_id, safe_title)
        return generated_vue3_frontend_readme(task_id, safe_title, spec)
    if owner_id == "frontend":
        return generated_frontend_app_js(task_id, safe_title, spec)
    if owner_id == "backend":
        return generated_backend_main_py(task_id, safe_title, spec)
    if owner_id == "tester":
        return generated_smoke_tests(task_id, safe_title, spec)
    if owner_id == "reviewer":
        return generated_review_checklist(task_id, safe_title, spec)
    return generated_project_readme(task_id, safe_title, spec)
