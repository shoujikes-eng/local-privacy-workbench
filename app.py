from __future__ import annotations

import json
import mimetypes
import os
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from store import EXPORT_DIR, UPLOAD_DIR, PrivacyStore


APP_DIR = Path(__file__).resolve().parent
WEB_DIR = APP_DIR / "web"
HOST = os.environ.get("LPW_HOST", "127.0.0.1")
PORT = int(os.environ.get("LPW_PORT", "4180"))
MAX_REQUEST_BYTES = 58 * 1024 * 1024


class LocalPrivacyHandler(BaseHTTPRequestHandler):
    server_version = "LocalPrivacyWorkbench/0.1.1"

    @property
    def store(self) -> PrivacyStore:
        return self.server.store  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: object) -> None:
        sys.stdout.write(f"[{self.log_date_time_string()}] {fmt % args}\n")

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' blob: data:; style-src 'self'; script-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'",
        )
        super().end_headers()

    def send_json(self, payload: object, status: int = 200) -> None:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def read_json(self) -> dict:
        raw_length = self.headers.get("Content-Length", "0")
        try:
            length = int(raw_length)
        except ValueError as exc:
            raise ValueError("请求长度无效") from exc
        if length <= 0 or length > MAX_REQUEST_BYTES:
            raise ValueError("请求太大或内容为空")
        try:
            payload = json.loads(self.rfile.read(length))
        except json.JSONDecodeError as exc:
            raise ValueError("请求不是有效JSON") from exc
        if not isinstance(payload, dict):
            raise ValueError("请求内容必须是对象")
        return payload

    @staticmethod
    def _task_route(path: str) -> tuple[str, str] | None:
        parts = [part for part in path.split("/") if part]
        if len(parts) == 5 and parts[:3] == ["api", "privacy", "tasks"]:
            return parts[3], parts[4]
        return None

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        if path == "/api/health":
            self.send_json({"ok": True, "local_only": True, "external_api": False})
            return
        if path == "/api/bootstrap":
            self.send_json(self.store.dashboard())
            return
        route = self._task_route(path)
        if route and route[1] in {"original", "output"}:
            self._serve_task_file(route[0], route[1])
            return
        self._serve_static(path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            payload = self.read_json()
            if path == "/api/privacy/upload":
                task, duplicate = self.store.save_upload(
                    str(payload.get("filename", "unnamed")),
                    str(payload.get("mime_type", "application/octet-stream")),
                    str(payload.get("content_base64", "")),
                )
                self.send_json({"task": task, "duplicate": duplicate}, HTTPStatus.OK if duplicate else HTTPStatus.CREATED)
                return
            route = self._task_route(path)
            if route and route[1] == "export":
                self.send_json({"task": self.store.export_task(route[0])})
                return
            if route and route[1] == "rescan":
                self.send_json({"task": self.store.rescan_task(route[0])})
                return
            self.send_json({"error": "接口不存在"}, HTTPStatus.NOT_FOUND)
        except KeyError as exc:
            self.send_json({"error": str(exc.args[0])}, HTTPStatus.NOT_FOUND)
        except (ValueError, RuntimeError) as exc:
            self.send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self.send_json({"error": f"本地处理失败：{type(exc).__name__}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_PATCH(self) -> None:
        path = unquote(urlparse(self.path).path)
        route = self._task_route(path)
        if not route or route[1] != "review":
            self.send_json({"error": "接口不存在"}, HTTPStatus.NOT_FOUND)
            return
        try:
            self.send_json({"task": self.store.update_task(route[0], self.read_json())})
        except KeyError as exc:
            self.send_json({"error": str(exc.args[0])}, HTTPStatus.NOT_FOUND)
        except ValueError as exc:
            self.send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)

    def _serve_task_file(self, task_id: str, kind: str) -> None:
        task = self.store.get_task(task_id)
        if not task:
            self.send_json({"error": "脱敏任务不存在"}, HTTPStatus.NOT_FOUND)
            return
        root = UPLOAD_DIR if kind == "original" else EXPORT_DIR
        stored_name = task["stored_name"] if kind == "original" else task.get("output_name")
        if not stored_name:
            self.send_json({"error": "文件尚未生成"}, HTTPStatus.NOT_FOUND)
            return
        target = (root / stored_name).resolve()
        if root.resolve() not in target.parents or not target.is_file():
            self.send_json({"error": "文件不存在"}, HTTPStatus.NOT_FOUND)
            return
        mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        download_name = task["filename"] if kind == "original" else self._safe_output_filename(task)
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(target.stat().st_size))
        self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{_quote_filename(download_name)}")
        self.end_headers()
        with target.open("rb") as handle:
            while chunk := handle.read(1024 * 256):
                self.wfile.write(chunk)

    @staticmethod
    def _safe_output_filename(task: dict) -> str:
        original = Path(task["filename"])
        suffix = Path(task.get("output_name") or "").suffix or original.suffix or ".txt"
        filename_finding = next(
            (
                item
                for item in task.get("scan", {}).get("findings", [])
                if item.get("entity_type") == "FILE_NAME" and item.get("location") == "file:name"
            ),
            None,
        )
        if filename_finding and filename_finding.get("enabled"):
            replacement = str(filename_finding.get("replacement") or "文件")
            cleaned = replacement.strip().strip("[]") or "文件"
            category = LocalPrivacyHandler._safe_file_category(task)
            return f"脱敏副本_{category}_{cleaned}{suffix}"
        return f"已脱敏_{original.stem}{suffix}"

    @staticmethod
    def _safe_file_category(task: dict) -> str:
        """Return a non-identifying document type for the download name."""
        filename = str(task.get("filename", ""))
        preview = str(task.get("scan", {}).get("preview", ""))[:2_000]
        text = f"{filename}\n{preview}"

        if any(keyword in filename for keyword in ("租金", "收租")) and any(
            marker in filename for marker in ("管理", "表", "台账", "台賬", "明细", "明細", "清单", "清單")
        ):
            return "租金管理表"
        if "收款收据" in text or "收款收據" in text or "收据" in text or "收據" in text:
            return "收款收据"
        if "发票" in text or "發票" in text:
            return "发票"
        if "合同" in text or "协议" in text or "協議" in text:
            if any(keyword in text for keyword in ("工程", "施工", "承包")):
                return "工程承包合同"
            if any(keyword in text for keyword in ("租赁", "租賃", "出租")):
                return "租赁合同"
            if "采购" in text or "採購" in text:
                return "采购合同"
            if "劳动" in text or "勞動" in text:
                return "劳动合同"
            return "合同"
        if any(keyword in text for keyword in ("租金", "收租", "租赁台账", "租賃台賬")):
            return "租金管理表"
        if "凭证" in text or "憑證" in text:
            return "会计凭证"
        if "会议" in text or "會議" in text:
            return "会议记录"
        if "导入" in text or "導入" in text:
            return "导入数据"
        if "台账" in text or "台賬" in text:
            return "业务台账"

        return {
            "pdf": "PDF文档",
            "image": "图片",
            "xls": "数据表",
            "xlsx": "数据表",
            "doc": "文档",
            "docx": "文档",
            "text": "文本",
        }.get(str(task.get("scan", {}).get("kind", "")), "文档")

    def _serve_static(self, path: str) -> None:
        requested = "index.html" if path in {"", "/"} else path.lstrip("/")
        target = (WEB_DIR / requested).resolve()
        if WEB_DIR.resolve() not in target.parents or not target.is_file():
            target = WEB_DIR / "index.html"
        payload = target.read_bytes()
        mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{mime}; charset=utf-8" if mime.startswith("text/") or mime == "application/javascript" else mime)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def _quote_filename(value: str) -> str:
    from urllib.parse import quote

    return quote(value, safe="")


def main() -> None:
    if HOST not in {"127.0.0.1", "localhost", "::1"}:
        raise SystemExit("为保护原始数据，默认版本只允许绑定本机回环地址")
    server = ThreadingHTTPServer((HOST, PORT), LocalPrivacyHandler)
    server.store = PrivacyStore()  # type: ignore[attr-defined]
    print(f"隐私闸门已启动：http://{HOST}:{PORT}")
    print("只在本机运行·不使用外部API·按 Ctrl+C 停止")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
