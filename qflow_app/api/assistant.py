from __future__ import annotations

import asyncio
from typing import Any, Dict, List

from fastapi import Body, FastAPI, HTTPException


def register(
    app: FastAPI, *, index_project_for_codex, learn_codex_memory, seed_codex_foundation_memory, store
) -> None:
    @app.get("/api/codex-rag/memories")
    async def codex_rag_memories(limit: int = 80) -> List[Dict[str, Any]]:
        seed_codex_foundation_memory()
        return store.recent_codex_memories(limit=max(1, min(limit, 200)))

    @app.get("/api/codex-rag/config")
    async def codex_rag_config() -> Dict[str, Any]:
        try:
            from LLM import active_codex_provider_summary

            return active_codex_provider_summary()
        except Exception:
            return {"model": None, "provider": "unavailable", "base_url": None, "has_api_key": False}

    @app.post("/api/codex-rag/learn")
    async def codex_rag_learn(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        text = str(payload.get("text") or "").strip()
        if len(text) < 12:
            raise HTTPException(status_code=400, detail="Memory text is too short.")
        source = str(payload.get("source") or "external-agent").strip()[:120] or "external-agent"
        role = str(payload.get("role") or "Agent").strip()[:80] or "Agent"
        tags = str(payload.get("tags") or "external-agent,learned").strip()[:200]
        memory = learn_codex_memory(source=source, role=role, text=text[:4000], tags=tags)
        return {"ok": True, "memory": memory}

    @app.post("/api/codex-rag/learn-project")
    async def codex_rag_learn_project(payload: Dict[str, Any] = Body(default={})) -> Dict[str, Any]:
        limit = int(payload.get("limit") or 120)
        limit = max(10, min(limit, 260))
        result = await asyncio.to_thread(index_project_for_codex, limit)
        try:
            store.record_task_log(
                None,
                "codex",
                "Codex RAG",
                "project_indexed",
                f"{result['file_count']} files",
                f"{result['memory_count']} memories",
            )
        except Exception:
            result["task_log_status"] = "skipped"
        return {"ok": True, **result}
