"""HTTP 服务 + 会话注册表（stdlib，零运行时依赖）。

服务层只做三件事：静态资产、JSON API、会话生命周期。推荐逻辑全在 core，
加端点不改引擎。默认只监听 127.0.0.1。
"""
from __future__ import annotations

import importlib.metadata
import importlib.resources
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from .core.agent import ConsultAgent, ConsultSession, quick_consult
from .core.card import render_card_html, render_markdown, render_watch_html
from .core.knowledge import search, styles as all_styles
from .core.llm import DEFAULT_MODEL, LLM, resolve_api_key
from .core.types import HairMuseError, LLMError

try:
    VERSION = importlib.metadata.version("hairmuse")
except importlib.metadata.PackageNotFoundError:  # pragma: no cover
    VERSION = "0+dev"

STATIC_FILES = ("index.html", "app.js", "style.css", "watch.html", "miniview.js")
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
}
MAX_BODY = 64 * 1024


def _static(name: str) -> bytes:
    return importlib.resources.files("hairmuse").joinpath("web", name).read_bytes()


class HairMuseApp:
    """不依赖 HTTP 的应用核心，便于直接单测。"""

    def __init__(self, llm: Any | None = None):
        self._llm = llm
        self.agent = ConsultAgent(llm=llm)
        self.sessions: dict[str, ConsultSession] = {}
        self.lock = threading.Lock()

    def llm_or_error(self) -> tuple[Any | None, str]:
        if self._llm is not None:
            self.agent.llm = self._llm
            return self._llm, ""
        try:
            self._llm = LLM()
        except LLMError as exc:
            return None, str(exc)
        self.agent.llm = self._llm
        return self._llm, ""

    def health(self) -> dict[str, Any]:
        try:
            resolve_api_key()
            configured = True
        except LLMError:
            configured = False
        return {
            "ok": True,
            "service": "hairmuse",
            "version": VERSION,
            "model": DEFAULT_MODEL,
            "llm_configured": configured,
            "styles": len(all_styles()),
        }

    def quick(self, payload: dict[str, Any]) -> dict[str, Any]:
        profile_payload = payload.get("profile", payload)
        result = quick_consult(profile_payload)
        return {
            "ok": True,
            "result": result.to_dict(),
            "card_html": render_card_html(result),
            "markdown": render_markdown(result),
        }

    def chat(self, session_id: str | None, message: str) -> dict[str, Any]:
        llm, reason = self.llm_or_error()
        if llm is None:
            raise LLMError(reason or "llm_unconfigured")
        with self.lock:
            session = self.sessions.get(session_id or "") or self.agent.new_session()
            self.sessions[session.id] = session
        turn = self.agent.chat(session, message)
        card_html = ""
        if session.result is not None:
            card_html = render_card_html(session.result)
        return {
            "ok": True,
            "session_id": session.id,
            "reply": turn["reply"],
            "finished": turn["finished"],
            "missing": session.profile.missing_for_recommend(),
            "result": turn["result"],
            "card_html": card_html,
            "trace": session.trace[-12:],
        }

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self.lock:
            session = self.sessions.get(session_id)
        return None if session is None else session.to_dict()


class Handler(BaseHTTPRequestHandler):
    server_version = "HairMuse/0.1"
    app: HairMuseApp  # 由 make_server 注入

    # ---------- 基础 ----------
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        print(f"[hairmuse] {self.address_string()} {format % args}")

    def _send(self, status: int, body: bytes, content_type: str, *, cache: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "public, max-age=300" if cache else "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _error(self, status: int, reason: str, hint: str = "") -> None:
        self._json(status, {"ok": False, "reason": reason, "hint": hint})

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            raise ValueError("空请求体")
        if length > MAX_BODY:
            raise ValueError("请求体过大")
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("请求体必须是 JSON 对象")
        return data

    # ---------- 路由 ----------
    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            return self._send(200, _static("index.html"), CONTENT_TYPES[".html"])
        if path == "/watch":
            return self._serve_watch()
        if path == "/card.css":
            from .core.card import CARD_CSS

            return self._send(200, CARD_CSS.encode("utf-8"), CONTENT_TYPES[".css"], cache=True)
        if path.startswith("/api/health"):
            return self._json(200, self.app.health())
        if path.startswith("/api/styles"):
            return self._json(200, {"ok": True, "styles": search("", limit=60)})
        if path.startswith("/api/sessions/"):
            sid = path.rsplit("/", 1)[-1]
            data = self.app.get_session(sid)
            if data is None:
                return self._error(404, "session_not_found")
            return self._json(200, {"ok": True, "session": data})
        if path.startswith("/api/"):
            return self._error(404, "unknown_endpoint")
        name = path.lstrip("/")
        if name in STATIC_FILES:
            ext = "." + name.rsplit(".", 1)[-1]
            return self._send(200, _static(name), CONTENT_TYPES.get(ext, "text/plain"), cache=True)
        return self._error(404, "not_found")

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            payload = self._body()
        except (ValueError, json.JSONDecodeError) as exc:
            return self._error(400, "bad_request", str(exc))
        try:
            if path == "/api/quick":
                return self._json(200, self.app.quick(payload))
            if path == "/api/chat":
                message = str(payload.get("message", "")).strip()
                if not message:
                    return self._error(400, "empty_message")
                return self._json(200, self.app.chat(payload.get("session_id"), message))
            if path == "/api/session":
                with self.app.lock:
                    session = self.app.agent.new_session()
                    self.app.sessions[session.id] = session
                return self._json(200, {"ok": True, "session_id": session.id})
            return self._error(404, "unknown_endpoint")
        except LLMError as exc:
            return self._error(503, "llm_unavailable", str(exc))
        except HairMuseError as exc:
            return self._error(422, "consult_failed", str(exc))
        except Exception as exc:  # 可观测失败，不静默
            return self._error(500, "internal_error", f"{type(exc).__name__}: {exc}")

    def _serve_watch(self) -> None:
        from urllib.parse import parse_qs

        from .core.agent import DEMO_PAYLOAD

        demo = quick_consult(DEMO_PAYLOAD)
        sid = (parse_qs(urlparse(self.path).query).get("session") or [""])[0]
        with self.app.lock:
            session = self.app.sessions.get(sid)
        result = session.result if session and session.result else demo
        html = _static("watch.html").decode("utf-8").replace("{{WATCH_BODY}}", render_watch_html(result))
        return self._send(200, html.encode("utf-8"), CONTENT_TYPES[".html"])


def make_server(host: str = "127.0.0.1", port: int = 8765, llm: Any | None = None) -> ThreadingHTTPServer:
    app = HairMuseApp(llm=llm)
    handler = type("BoundHandler", (Handler,), {"app": app})
    server = ThreadingHTTPServer((host, port), handler)
    server.app = app  # type: ignore[attr-defined]
    return server


def run(host: str = "127.0.0.1", port: int = 8765) -> None:
    server = make_server(host, port)
    print(f"HairMuse 已启动: http://{host}:{port}/  （手表视图 /watch）")
    print("Ctrl+C 停止")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        server.server_close()
