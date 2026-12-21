from __future__ import annotations

from typing import Any, Dict, List

from fastapi import Body, FastAPI, HTTPException

from patch_service import (
    apply_candidate,
    build_candidate,
    read_history,
    validate_candidate,
)


def register(app: FastAPI, *, broadcast, get_runtime, patch_candidates, runtime_snapshot, store) -> None:
    @app.post("/api/patch/preview")
    async def patch_preview(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        try:
            candidate = build_candidate(
                str(payload.get("target_key", "")),
                str(payload.get("suggestion", "")),
                str(payload.get("base_hash") or "") or None,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        validation = validate_candidate(candidate)
        return {
            "target_key": candidate.target_key,
            "target": str(candidate.target_path),
            "preview_lines": candidate.preview_lines,
            "base_hash": candidate.base_hash,
            "language": candidate.language,
            "validation": validation,
        }

    @app.post("/api/patch/candidates")
    async def patch_candidate_create(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        try:
            candidate = build_candidate(
                str(payload.get("target_key", "")),
                str(payload.get("suggestion", "")),
                str(payload.get("base_hash") or "") or None,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        validation = validate_candidate(candidate)
        candidate_id = f"candidate-{len(patch_candidates) + 1:04d}"
        record = {
            "id": candidate_id,
            "target_key": candidate.target_key,
            "target": str(candidate.target_path),
            "suggestion": candidate.suggestion,
            "preview_lines": candidate.preview_lines,
            "base_hash": candidate.base_hash,
            "language": candidate.language,
            "validation": validation,
            "status": "ready" if validation["ok"] else "rejected",
            "task_id": str(payload.get("task_id") or "review-auto"),
            "reviewer_id": str(payload.get("reviewer_id") or "reviewer"),
            "vote_weight": float(payload.get("vote_weight") or 1),
            "vote_count": int(payload.get("vote_count") or 1),
        }
        patch_candidates[candidate_id] = record
        store.record_task_log(
            record["task_id"],
            record["reviewer_id"],
            "Reviewer",
            "patch_candidate_created",
            record["suggestion"],
            record["target_key"],
        )
        return record

    @app.get("/api/patch/candidates")
    async def patch_candidate_list() -> List[Dict[str, Any]]:
        return list(patch_candidates.values())[-20:][::-1]

    @app.post("/api/patch/candidates/{candidate_id}/apply")
    async def patch_candidate_apply(candidate_id: str) -> Dict[str, Any]:
        record = patch_candidates.get(candidate_id)
        if not record:
            raise HTTPException(status_code=404, detail="Patch candidate not found.")
        if record["status"] != "ready":
            raise HTTPException(status_code=400, detail=f"Candidate is not ready: {record['status']}")
        try:
            candidate = build_candidate(record["target_key"], record["suggestion"], record.get("base_hash"))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        result = apply_candidate(candidate)
        if not result["ok"]:
            record["status"] = "rejected"
            record["validation"] = result
            store.record_task_log(
                record["task_id"],
                "reviewer",
                "Reviewer",
                "patch_candidate_rejected",
                record["suggestion"],
                str(result),
                status="failed",
            )
            raise HTTPException(status_code=400, detail=result)

        record["status"] = "applied"
        record["result"] = result
        record["adoption"] = store.record_adoption(
            task_id=record["task_id"],
            reviewer_id=record["reviewer_id"],
            option_text=record["suggestion"],
            vote_weight=record["vote_weight"],
            vote_count=record["vote_count"],
            comment="候选补丁已通过校验并写入目标文件。",
            target_key=record["target_key"],
            candidate_id=candidate_id,
        )
        get_runtime().record("patch_applied", "master", f"已应用候选补丁：{record['target_key']}")
        store.record_task_log(
            record["task_id"],
            "master",
            "Master",
            "patch_candidate_applied",
            record["suggestion"],
            record["target_key"],
        )
        await broadcast({"kind": "snapshot", "data": runtime_snapshot()})
        return record

    @app.post("/api/patch/apply")
    async def patch_apply(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        try:
            candidate = build_candidate(
                str(payload.get("target_key", "")),
                str(payload.get("suggestion", "")),
                str(payload.get("base_hash") or "") or None,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        result = apply_candidate(candidate)
        if not result["ok"]:
            raise HTTPException(status_code=400, detail=result)
        task_id = str(payload.get("task_id") or "review-auto")
        get_runtime().record("patch_applied", "master", f"已写入代码：{candidate.target_key}")
        store.record_adoption(
            task_id=task_id,
            reviewer_id=str(payload.get("reviewer_id") or "reviewer"),
            option_text=candidate.suggestion,
            vote_weight=float(payload.get("vote_weight") or 1),
            vote_count=int(payload.get("vote_count") or 1),
            comment=str(payload.get("comment") or "直接应用补丁。"),
            target_key=candidate.target_key,
            candidate_id="direct-apply",
        )
        store.record_task_log(
            task_id, "master", "Master", "patch_applied", candidate.suggestion, candidate.target_key
        )
        await broadcast({"kind": "snapshot", "data": runtime_snapshot()})
        return result

    @app.get("/api/patch/history")
    async def patch_history(limit: int = 20) -> List[Dict[str, Any]]:
        return read_history(limit=max(1, min(limit, 100)))
