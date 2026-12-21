from __future__ import annotations

import json
from typing import Any, Dict

from orchestrator import route_score


def extract_json_object(text: str) -> Dict[str, Any]:
    stripped = str(text or "").strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        stripped = "\n".join(lines).strip()
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("Planner response did not contain a JSON object.")
    data = json.loads(stripped[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("Planner response must be a JSON object.")
    return data


def route_fix_owner(title: str) -> str:
    lowered = title.lower()
    if any(
        word in lowered
        for word in ["api", "接口", "后端", "数据库", "webhook", "connector", "飞书", "企业微信"]
    ):
        return "backend"
    return "frontend"


def default_home(agent_id: str) -> tuple[int, int]:
    homes = {
        "master": (745, 58),
        "frontend": (260, 176),
        "backend": (1230, 176),
        "reviewer": (260, 438),
        "tester": (1230, 438),
    }
    return homes[agent_id]


def choose_code_owner(title: str) -> str:
    return score_agent_candidates(title)["recommended_agent"]


def score_agent_candidates(title: str) -> Dict[str, Any]:
    lowered = title.lower()
    matrix = [
        (
            "frontend",
            "前端 Agent",
            "UI Agent",
            1.5,
            [
                "ui",
                "frontend",
                "page",
                "button",
                "layout",
                "style",
                "css",
                "html",
                "app.js",
                "页面",
                "前端",
                "按钮",
                "界面",
                "布局",
                "样式",
                "交互",
            ],
        ),
        (
            "backend",
            "后端 Agent",
            "API Agent",
            1.5,
            [
                "api",
                "backend",
                "server",
                "database",
                "sqlite",
                "storage",
                "webhook",
                "接口",
                "后端",
                "数据库",
                "存储",
                "飞书",
                "企业微信",
                "connector",
            ],
        ),
        (
            "tester",
            "测试 Agent",
            "QA Agent",
            1.2,
            [
                "test",
                "qa",
                "verify",
                "check",
                "validation",
                "bug",
                "error",
                "测试",
                "校验",
                "验收",
                "报错",
                "验证",
                "稳定",
            ],
        ),
        (
            "reviewer",
            "Reviewer",
            "Reviewer",
            1.4,
            [
                "review",
                "patch",
                "merge",
                "vote",
                "adopt",
                "security",
                "审查",
                "合并",
                "补丁",
                "采纳",
                "投票",
                "安全",
                "优化",
            ],
        ),
    ]
    scores = []
    for agent_id, label, role, weight, keywords in matrix:
        hits = [word for word in keywords if word in lowered]
        base_score = round((1 + len(hits)) * weight, 2)
        routing = route_score(base_score, agent_id)
        scores.append(
            {
                "agent_id": agent_id,
                "label": label,
                "role": role,
                "score": routing["effective_score"],
                "base_score": base_score,
                "success_rate": routing["success_rate"],
                "in_flight": routing["in_flight"],
                "circuit_open": routing["circuit_open"],
                "matched_keywords": hits[:8],
                "reason": f"命中 {', '.join(hits[:4])}，适合该角色处理。"
                if hits
                else "未命中强关键词，保留为备选角色。",
            }
        )
    scores.sort(key=lambda item: item["score"], reverse=True)
    return {"title": title, "recommended_agent": scores[0]["agent_id"], "scores": scores}


def next_station(owner_id: str) -> tuple[int, int]:
    stations = {
        "master": (745, 58),
        "frontend": (260, 176),
        "backend": (1230, 176),
        "reviewer": (260, 438),
        "tester": (1230, 438),
    }
    return stations[owner_id]
