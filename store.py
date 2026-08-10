from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from privacy_engine import DEFAULT_DISABLED_TYPES, export_file, scan_file, summarize_findings


APP_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("LPW_DATA_DIR", APP_DIR / "data")).resolve()
UPLOAD_DIR = DATA_DIR / "originals"
EXPORT_DIR = DATA_DIR / "sanitized"
DB_PATH = DATA_DIR / "local_privacy.sqlite3"


def now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def safe_filename(filename: str) -> str:
    raw = Path(filename or "unnamed").name
    cleaned = re.sub(r"[^\w.\-\u3400-\u9fff（）()]+", "_", raw, flags=re.UNICODE)
    return cleaned[:180] or "unnamed"


class PrivacyStore:
    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = db_path
        for directory in (DATA_DIR, UPLOAD_DIR, EXPORT_DIR):
            directory.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _init_schema(self) -> None:
        with self.connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS privacy_tasks (
                    id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    stored_name TEXT NOT NULL,
                    mime_type TEXT,
                    size_bytes INTEGER NOT NULL,
                    sha256 TEXT NOT NULL,
                    status TEXT NOT NULL,
                    scan_json TEXT NOT NULL DEFAULT '{}',
                    output_name TEXT,
                    verification_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS idx_privacy_sha256 ON privacy_tasks(sha256);

                CREATE TABLE IF NOT EXISTS privacy_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    detail_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                """
            )

    def audit(self, task_id: str, action: str, detail: dict[str, Any] | None = None) -> None:
        safe_detail = dict(detail or {})
        for key in ("original", "text", "content", "preview"):
            safe_detail.pop(key, None)
        with self.connect() as db:
            db.execute(
                "INSERT INTO privacy_audit(task_id, action, detail_json, created_at) VALUES (?, ?, ?, ?)",
                (task_id, action, json_dumps(safe_detail), now_iso()),
            )

    @staticmethod
    def _row_to_task(row: sqlite3.Row) -> dict[str, Any]:
        task = dict(row)
        task["scan"] = json.loads(task.pop("scan_json") or "{}")
        task["verification"] = json.loads(task.pop("verification_json") or "{}")
        task["original_url"] = f"/api/privacy/tasks/{task['id']}/original"
        task["output_url"] = f"/api/privacy/tasks/{task['id']}/output" if task.get("output_name") else None
        task["finding_count"] = len(task["scan"].get("findings", []))
        task["active_count"] = sum(bool(item.get("enabled")) for item in task["scan"].get("findings", []))
        task["summary"] = summarize_findings(task["scan"].get("findings", []))
        return task

    def list_tasks(self) -> list[dict[str, Any]]:
        with self.connect() as db:
            rows = db.execute("SELECT * FROM privacy_tasks ORDER BY created_at DESC").fetchall()
        return [self._row_to_task(row) for row in rows]

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM privacy_tasks WHERE id = ?", (task_id,)).fetchone()
        return self._row_to_task(row) if row else None

    def save_upload(self, filename: str, mime_type: str, content_base64: str) -> tuple[dict[str, Any], bool]:
        encoded = content_base64.split(",", 1)[-1]
        try:
            payload = base64.b64decode(encoded, validate=True)
        except Exception as exc:
            raise ValueError("文件内容不是有效的Base64数据") from exc
        if not payload:
            raise ValueError("文件为空")
        if len(payload) > 40 * 1024 * 1024:
            raise ValueError("当前单个文件限制为40MB")
        digest = hashlib.sha256(payload).hexdigest()
        with self.connect() as db:
            existing = db.execute("SELECT * FROM privacy_tasks WHERE sha256 = ?", (digest,)).fetchone()
        if existing:
            return self._row_to_task(existing), True

        task_id = uuid.uuid4().hex[:12]
        cleaned_name = safe_filename(filename)
        stored_name = f"{task_id}_{cleaned_name}"
        source = UPLOAD_DIR / stored_name
        source.write_bytes(payload)
        created_at = now_iso()
        status = "待确认"
        try:
            scan = scan_file(source, display_name=cleaned_name)
            if not scan.get("findings"):
                status = "未发现敏感项"
        except Exception as exc:
            scan = {
                "kind": "unsupported",
                "findings": [],
                "preview": "",
                "warnings": [f"自动扫描失败：{type(exc).__name__}: {exc}"],
                "metadata": {},
            }
            status = "扫描失败"

        with self.connect() as db:
            db.execute(
                """INSERT INTO privacy_tasks
                (id, filename, stored_name, mime_type, size_bytes, sha256, status, scan_json,
                 output_name, verification_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, '{}', ?, ?)""",
                (
                    task_id,
                    cleaned_name,
                    stored_name,
                    mime_type or "application/octet-stream",
                    len(payload),
                    digest,
                    status,
                    json_dumps(scan),
                    created_at,
                    created_at,
                ),
            )
        self.audit(task_id, "upload_and_scan", {"sha256": digest, "finding_count": len(scan.get("findings", []))})
        return self.get_task(task_id), False  # type: ignore[return-value]

    def update_task(self, task_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        task = self.get_task(task_id)
        if not task:
            raise KeyError("脱敏任务不存在")
        scan = dict(task["scan"])
        existing = {item["id"]: dict(item) for item in scan.get("findings", [])}
        updates = payload.get("findings", [])
        if not isinstance(updates, list):
            raise ValueError("findings必须是列表")
        changed = 0
        for update in updates:
            if not isinstance(update, dict) or update.get("id") not in existing:
                continue
            item = existing[update["id"]]
            if "enabled" in update:
                item["enabled"] = bool(update["enabled"])
            if "replacement" in update:
                replacement = str(update["replacement"]).strip()[:100]
                if replacement:
                    item["replacement"] = replacement
            existing[item["id"]] = item
            changed += 1
        scan["findings"] = [existing[item["id"]] for item in scan.get("findings", [])]
        with self.connect() as db:
            db.execute(
                """UPDATE privacy_tasks
                SET scan_json = ?, status = '待确认', output_name = NULL, verification_json = '{}', updated_at = ?
                WHERE id = ?""",
                (json_dumps(scan), now_iso(), task_id),
            )
        self.audit(task_id, "review_update", {"changed": changed})
        return self.get_task(task_id)  # type: ignore[return-value]

    def rescan_task(self, task_id: str) -> dict[str, Any]:
        task = self.get_task(task_id)
        if not task:
            raise KeyError("脱敏任务不存在")
        source = (UPLOAD_DIR / task["stored_name"]).resolve()
        if UPLOAD_DIR.resolve() not in source.parents or not source.is_file():
            raise ValueError("原文件不存在")
        try:
            scan = scan_file(source, display_name=task["filename"])
            status = "待确认" if scan.get("findings") else "未发现敏感项"
        except Exception as exc:
            scan = {
                "kind": "unsupported",
                "findings": [],
                "preview": "",
                "warnings": [f"自动扫描失败：{type(exc).__name__}: {exc}"],
                "metadata": {},
            }
            status = "扫描失败"
        with self.connect() as db:
            db.execute(
                """UPDATE privacy_tasks
                SET scan_json = ?, status = ?, output_name = NULL, verification_json = '{}', updated_at = ?
                WHERE id = ?""",
                (json_dumps(scan), status, now_iso(), task_id),
            )
        self.audit(task_id, "rescan", {"finding_count": len(scan.get("findings", []))})
        return self.get_task(task_id)  # type: ignore[return-value]

    def export_task(self, task_id: str) -> dict[str, Any]:
        task = self.get_task(task_id)
        if not task:
            raise KeyError("脱敏任务不存在")
        if task["status"] == "扫描失败":
            raise ValueError("该文件扫描失败，不能生成脱敏副本")
        source = (UPLOAD_DIR / task["stored_name"]).resolve()
        if UPLOAD_DIR.resolve() not in source.parents:
            raise ValueError("原文件路径无效")
        output = export_file(source, EXPORT_DIR, task_id, task["scan"])

        # Register the completed file before any optional verification. A
        # multi-page PDF can take several minutes to OCR again; the safe copy
        # must remain downloadable even if that secondary pass is interrupted.
        pending_verification = {
            "checked": False,
            "remaining_count": None,
            "summary": {},
            "warning": "安全副本已生成，等待本地复检。",
            "checked_at": None,
        }
        with self.connect() as db:
            db.execute(
                "UPDATE privacy_tasks SET output_name = ?, verification_json = ?, status = ?, updated_at = ? WHERE id = ?",
                (output.name, json_dumps(pending_verification), "需再次检查", now_iso(), task_id),
            )

        # PDF safe copies are page images with the selected masks burned into
        # pixels. Running the same full-document OCR again would block the HTTP
        # response and previously left the UI without a download link. Return
        # the file immediately and require a visual review instead.
        if task.get("scan", {}).get("kind") == "pdf":
            verification = {
                "checked": False,
                "manual_review_required": True,
                "remaining_count": None,
                "summary": {},
                "warning": "PDF安全副本已生成并可下载；请人工逐页检查遮盖范围与漏检项。",
                "checked_at": now_iso(),
            }
            with self.connect() as db:
                db.execute(
                    "UPDATE privacy_tasks SET verification_json = ?, status = ?, updated_at = ? WHERE id = ?",
                    (json_dumps(verification), "需再次检查", now_iso(), task_id),
                )
            self.audit(
                task_id,
                "export_pdf_manual_verify",
                {"output_sha256": hashlib.sha256(output.read_bytes()).hexdigest(), **verification},
            )
            return self.get_task(task_id)  # type: ignore[return-value]

        verification: dict[str, Any]
        try:
            verification_scan = scan_file(output)
            remaining = [
                item
                for item in verification_scan.get("findings", [])
                if item.get("entity_type") not in DEFAULT_DISABLED_TYPES
            ]
            verification = {
                "checked": True,
                "remaining_count": len(remaining),
                "summary": summarize_findings(remaining),
                "checked_at": now_iso(),
            }
        except Exception as exc:
            verification = {
                "checked": False,
                "remaining_count": None,
                "summary": {},
                "warning": f"自动复检失败：{type(exc).__name__}",
                "checked_at": now_iso(),
            }
        status = "已生成" if verification.get("remaining_count") == 0 else "需再次检查"
        with self.connect() as db:
            db.execute(
                "UPDATE privacy_tasks SET output_name = ?, verification_json = ?, status = ?, updated_at = ? WHERE id = ?",
                (output.name, json_dumps(verification), status, now_iso(), task_id),
            )
        self.audit(
            task_id,
            "export_and_verify",
            {"output_sha256": hashlib.sha256(output.read_bytes()).hexdigest(), **verification},
        )
        return self.get_task(task_id)  # type: ignore[return-value]

    def dashboard(self) -> dict[str, Any]:
        tasks = self.list_tasks()
        return {
            "tasks": tasks,
            "stats": {
                "total": len(tasks),
                "pending": sum(task["status"] in {"待确认", "需再次检查"} for task in tasks),
                "exported": sum(task["status"] == "已生成" for task in tasks),
                "findings": sum(task["finding_count"] for task in tasks),
            },
            "runtime": {
                "local_only": True,
                "ocr_available": (Path(__file__).resolve().parent / "runtime" / "local_ocr").exists(),
                "external_api": False,
                "data_directory": str(DATA_DIR),
            },
        }
