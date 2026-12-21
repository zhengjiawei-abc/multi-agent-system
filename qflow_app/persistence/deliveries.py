from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List

from .database import Database


class DeliveryRecords(Database):
    def record_bundle(self, task_id, role, files, explanation):
        """Publish one immutable revision atomically; retain old rows for replay."""
        now = datetime.now().isoformat(timespec="seconds")
        items = []
        with self._connect() as conn:
            conn.execute(
                "UPDATE code_artifact SET status='superseded' "
                "WHERE task_id=? AND agent_id=? AND status='validated'", (task_id, role)
            )
            for key, code in files.items():
                cursor = conn.execute(
                    "INSERT INTO code_artifact(task_id,agent_id,target_key,code_text,explanation,status,created_at) "
                    "VALUES(?,?,?,?,?,'validated',?)", (task_id, role, key, code, explanation, now)
                )
                items.append(dict(id=cursor.lastrowid, task_id=task_id, agent_id=role, target_key=key,
                                  code_text=code, explanation=explanation, status="validated", created_at=now))
        return items

    def record_code_artifact(
        self,
        task_id: str,
        agent_id: str,
        target_key: str,
        code_text: str,
        explanation: str = "",
        status: str = "generated",
    ) -> Dict[str, Any]:
        created_at = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO code_artifact(
                    task_id, agent_id, target_key, code_text,
                    explanation, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (task_id, agent_id, target_key, code_text, explanation, status, created_at),
            )
            row_id = cursor.lastrowid
        return {
            "id": row_id,
            "task_id": task_id,
            "agent_id": agent_id,
            "target_key": target_key,
            "code_text": code_text,
            "explanation": explanation,
            "status": status,
            "created_at": created_at,
        }

    def artifact_by_id(self, artifact_id: int) -> dict | None:
        with self._connect() as conn:
            cursor = conn.execute(
                "SELECT id, task_id, agent_id, target_key, code_text, status FROM code_artifact WHERE id=?",
                (artifact_id,),
            )
            row = cursor.fetchone()
            return dict(zip((column[0] for column in cursor.description), row)) if row else None

    def recent_code_artifacts(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, task_id, agent_id, target_key, code_text,
                       explanation, status, created_at
                FROM code_artifact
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
                "target_key": row[3],
                "code_text": row[4],
                "explanation": row[5],
                "status": row[6],
                "created_at": row[7],
            }
            for row in rows
        ]

    def code_artifacts_for_task(self, task_id: str, limit: int = 40) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, task_id, agent_id, target_key, code_text,
                       explanation, status, created_at
                FROM code_artifact
                WHERE task_id = ? AND status != 'superseded'
                ORDER BY id DESC
                LIMIT ?
                """,
                (task_id, limit),
            ).fetchall()
        artifacts: List[Dict[str, Any]] = []
        seen_targets: set[str] = set()
        for row in rows:
            if row[3] in seen_targets:
                continue
            seen_targets.add(row[3])
            artifacts.append(
                {
                    "id": row[0],
                    "task_id": row[1],
                    "agent_id": row[2],
                    "target_key": row[3],
                    "code_text": row[4],
                    "explanation": row[5],
                    "status": row[6],
                    "created_at": row[7],
                }
            )
        return list(reversed(artifacts))

    def record_project_delivery(
        self,
        task_id: str,
        title: str,
        package_name: str,
        package_path: str,
        project_path: str,
        status: str = "ready",
        validation: str = "",
    ) -> Dict[str, Any]:
        created_at = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO project_delivery(
                    task_id, title, package_name, package_path,
                    project_path, status, validation, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (task_id, title, package_name, package_path, project_path, status, validation, created_at),
            )
            row_id = cursor.lastrowid
        return {
            "id": row_id,
            "task_id": task_id,
            "title": title,
            "package_name": package_name,
            "package_path": package_path,
            "project_path": project_path,
            "status": status,
            "validation": validation,
            "created_at": created_at,
        }

    def get_project_delivery(self, delivery_id: int) -> Dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, task_id, title, package_name, package_path,
                       project_path, status, validation, created_at,
                       last_test_status, last_test_output, last_test_at
                FROM project_delivery
                WHERE id = ?
                """,
                (delivery_id,),
            ).fetchone()
        return self._project_delivery_from_row(row) if row else None

    def recent_project_deliveries(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, task_id, title, package_name, package_path,
                       project_path, status, validation, created_at,
                       last_test_status, last_test_output, last_test_at
                FROM project_delivery
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [self._project_delivery_from_row(row) for row in rows]

    def clear_project_deliveries(self) -> int:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM project_delivery")
            return cursor.rowcount

    def update_project_delivery_test(
        self,
        delivery_id: int,
        test_status: str,
        test_output: str,
    ) -> Dict[str, Any] | None:
        tested_at = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                UPDATE project_delivery
                SET last_test_status = ?, last_test_output = ?, last_test_at = ?
                WHERE id = ?
                """,
                (test_status, test_output, tested_at, delivery_id),
            )
            if cursor.rowcount == 0:
                return None
        return self.get_project_delivery(delivery_id)

    def _project_delivery_from_row(self, row: tuple[Any, ...]) -> Dict[str, Any]:
        return {
            "id": row[0],
            "task_id": row[1],
            "title": row[2],
            "package_name": row[3],
            "package_path": row[4],
            "project_path": row[5],
            "status": row[6],
            "validation": row[7],
            "created_at": row[8],
            "last_test_status": row[9] if len(row) > 9 else None,
            "last_test_output": row[10] if len(row) > 10 else None,
            "last_test_at": row[11] if len(row) > 11 else None,
        }
