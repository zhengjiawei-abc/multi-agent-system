from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict

from .database import Database


class ProjectRecords(Database):
    def upsert_project_data_item(
        self,
        namespace: str,
        data_key: str,
        value: Any = None,
        value_text: str = "",
        source: str = "",
    ) -> Dict[str, Any]:
        updated_at = datetime.now().isoformat(timespec="seconds")
        value_json = json.dumps(value, ensure_ascii=False) if value is not None else None
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO project_data_item(namespace, data_key, value_json, value_text, source, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(namespace, data_key) DO UPDATE SET
                    value_json = excluded.value_json,
                    value_text = excluded.value_text,
                    source = excluded.source,
                    updated_at = excluded.updated_at
                """,
                (namespace, data_key, value_json, value_text, source, updated_at),
            )
        return {
            "namespace": namespace,
            "data_key": data_key,
            "value": value,
            "value_text": value_text,
            "source": source,
            "updated_at": updated_at,
        }

    def upsert_project_file_snapshot(
        self,
        path: str,
        kind: str,
        size_bytes: int,
        sha256: str,
        content_text: str | None = None,
        content_base64: str | None = None,
        stored_mode: str = "metadata",
    ) -> Dict[str, Any]:
        updated_at = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO project_file_snapshot(
                    path, kind, size_bytes, sha256, content_text, content_base64, stored_mode, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    kind = excluded.kind,
                    size_bytes = excluded.size_bytes,
                    sha256 = excluded.sha256,
                    content_text = excluded.content_text,
                    content_base64 = excluded.content_base64,
                    stored_mode = excluded.stored_mode,
                    updated_at = excluded.updated_at
                """,
                (path, kind, size_bytes, sha256, content_text, content_base64, stored_mode, updated_at),
            )
        return {
            "path": path,
            "kind": kind,
            "size_bytes": size_bytes,
            "sha256": sha256,
            "stored_mode": stored_mode,
            "updated_at": updated_at,
        }

    def project_data_summary(self) -> Dict[str, Any]:
        with self._connect() as conn:
            item_count = conn.execute("SELECT COUNT(*) FROM project_data_item").fetchone()[0]
            file_count = conn.execute("SELECT COUNT(*) FROM project_file_snapshot").fetchone()[0]
            file_bytes = conn.execute(
                "SELECT COALESCE(SUM(size_bytes), 0) FROM project_file_snapshot"
            ).fetchone()[0]
            modes = conn.execute(
                "SELECT stored_mode, COUNT(*) FROM project_file_snapshot GROUP BY stored_mode ORDER BY stored_mode"
            ).fetchall()
        return {
            "project_data_items": item_count,
            "project_file_snapshots": file_count,
            "project_file_bytes": file_bytes,
            "stored_modes": {row[0]: row[1] for row in modes},
        }
