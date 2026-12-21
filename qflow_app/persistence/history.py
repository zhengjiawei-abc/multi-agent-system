from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, List

from .database import Database


class HistoryRecords(Database):
    def save(self, snapshot: Dict[str, Any]) -> None:
        # Keep bulk snapshots small: terminal evidence is stored once in team_run.
        payload = json.dumps({k: v for k, v in snapshot.items() if k != "traces"}, ensure_ascii=False)
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO snapshots(created_at, data) VALUES (?, ?)",
                (datetime.now().isoformat(timespec="seconds"), payload),
            )

            traces = snapshot.get("traces", {})
            for task in [*snapshot.get("tasks", []), *snapshot.get("queue", {}).get("archived_recent", [])]:
                if task["status"] not in ("blocked", "done") or task["id"] not in traces:
                    continue
                run = {key: task[key] for key in ("id", "title", "status", "created_at")}
                if task.get("review_profile"):
                    run["review_profile"] = task["review_profile"]
                key = task.get("conversation_id") or ""
                if key.startswith("room:") and key[5:].isdigit():
                    run["conversation_id"] = key
                run["events"] = traces[task["id"]]
                conn.execute(
                    "INSERT OR IGNORE INTO team_run(task_id, data) VALUES (?, ?)",
                    (task["id"], json.dumps(run, ensure_ascii=False)),
                )

    def recent_runs(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute("SELECT data FROM team_run ORDER BY rowid DESC LIMIT 20").fetchall()
        return [json.loads(row[0]) for row in rows]

    def recent(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, created_at, data FROM snapshots ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()

        history = []
        for row_id, created_at, data in rows:
            history.append(
                {
                    "id": row_id,
                    "created_at": created_at,
                    "data": json.loads(data),
                }
            )
        return history

    def record_adoption(
        self,
        task_id: str,
        reviewer_id: str,
        option_text: str,
        vote_weight: float,
        vote_count: int,
        comment: str = "",
        target_key: str = "",
        candidate_id: str = "",
    ) -> Dict[str, Any]:
        adopted_at = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO adopt_record(
                    task_id, reviewer_id, option_text, vote_weight, vote_count,
                    comment, target_key, candidate_id, adopted_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    reviewer_id,
                    option_text,
                    vote_weight,
                    vote_count,
                    comment,
                    target_key,
                    candidate_id,
                    adopted_at,
                ),
            )
            row_id = cursor.lastrowid
        return {
            "id": row_id,
            "task_id": task_id,
            "reviewer_id": reviewer_id,
            "option_text": option_text,
            "vote_weight": vote_weight,
            "vote_count": vote_count,
            "comment": comment,
            "target_key": target_key,
            "candidate_id": candidate_id,
            "adopted_at": adopted_at,
        }

    def recent_adoptions(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, task_id, reviewer_id, option_text, vote_weight, vote_count,
                       comment, target_key, candidate_id, adopted_at
                FROM adopt_record
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            {
                "id": row[0],
                "task_id": row[1],
                "reviewer_id": row[2],
                "option_text": row[3],
                "vote_weight": row[4],
                "vote_count": row[5],
                "comment": row[6],
                "target_key": row[7],
                "candidate_id": row[8],
                "adopted_at": row[9],
            }
            for row in rows
        ]

    def record_task_log(
        self,
        task_id: str | None,
        agent_id: str,
        role: str,
        action: str,
        input_text: str = "",
        output_text: str = "",
        duration_ms: int = 0,
        status: str = "ok",
    ) -> Dict[str, Any]:
        created_at = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO task_execution_log(
                    task_id, agent_id, role, action, input_text, output_text,
                    duration_ms, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (task_id, agent_id, role, action, input_text, output_text, duration_ms, status, created_at),
            )
            row_id = cursor.lastrowid
        return {
            "id": row_id,
            "task_id": task_id,
            "agent_id": agent_id,
            "role": role,
            "action": action,
            "input_text": input_text,
            "output_text": output_text,
            "duration_ms": duration_ms,
            "status": status,
            "created_at": created_at,
        }

    def recent_task_logs(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, task_id, agent_id, role, action, input_text, output_text,
                       duration_ms, status, created_at
                FROM task_execution_log
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            {
                "id": row[0],
                "task_id": row[1],
                "agent_id": row[2],
                "role": row[3],
                "action": row[4],
                "input_text": row[5],
                "output_text": row[6],
                "duration_ms": row[7],
                "status": row[8],
                "created_at": row[9],
            }
            for row in rows
        ]
