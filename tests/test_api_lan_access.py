"""局域网访问：来源白名单与可选口令门槛的回归测试。

两个开关都只通过环境变量生效，默认行为不变；这里直接构造 AppContext 验证中间件。
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import SettingsStore
from app.engine import EngineManager
from app.events import EventBus
from app.server import AppContext, create_app
from app.services import EngineService

TOKEN = "test-token"


def _client(tmp_path: Path) -> TestClient:
    settings = SettingsStore(tmp_path / "config" / "settings.json")
    engine = EngineManager(root=tmp_path / "engines" / "tela")
    bus = EventBus()
    ctx = AppContext(
        settings=settings,
        engine=engine,
        bus=bus,
        service=EngineService(engine, bus),
        token=TOKEN,
        port=8800,
        jobs_root=tmp_path / "data" / "jobs",
        library_root=tmp_path / "data" / "library",
    )
    return TestClient(create_app(ctx))


def test_extra_origin_from_env_is_accepted(tmp_path, monkeypatch):
    monkeypatch.setenv("TELA_ALLOW_ORIGINS", "http://192.168.1.6:8800 , http://other:8800/")
    with _client(tmp_path) as client:
        client.get("/")  # 首页会下发会话 cookie
        allowed = client.get("/api/settings", headers={"Origin": "http://192.168.1.6:8800"})
        assert allowed.status_code == 200
        blocked = client.get("/api/settings", headers={"Origin": "http://10.0.0.9:8800"})
        assert blocked.status_code == 403
        assert blocked.json()["error"]["code"] == "CSRF_ORIGIN"


def test_shared_secret_gates_every_entry(tmp_path, monkeypatch):
    secret = "let-me-in"
    monkeypatch.setenv("TELA_SHARED_SECRET", secret)
    with _client(tmp_path) as client:
        assert client.get("/").status_code == 401
        # 探活接口不受口令影响，便于外部监控
        assert client.get("/api/health").status_code == 200
        assert client.get("/?k=wrong").status_code == 401

        first = client.get(f"/?k={secret}", follow_redirects=False)
        assert first.status_code == 303
        assert first.cookies.get("tela_access") == hashlib.sha256(secret.encode()).hexdigest()

        # cookie 生效后与普通模式一致
        assert client.get("/").status_code == 200
        assert client.get("/api/settings").status_code == 200


def test_without_secret_nothing_changes(tmp_path):
    with _client(tmp_path) as client:
        assert client.get("/").status_code == 200


def test_denied_payload_keeps_detail_a_string(tmp_path, monkeypatch):
    monkeypatch.setenv("TELA_SHARED_SECRET", "let-me-in")
    with _client(tmp_path) as client:
        denied = client.get("/api/settings")
        assert denied.status_code == 401
        body = denied.json()["error"]
        assert body["code"] == "ACCESS_DENIED"
        # 信封契约（AGENTS.md §6.1）：detail 永远是字符串，前端按 "" 兜底
        assert isinstance(body["detail"], str)


def test_gate_page_and_redirect_carry_security_headers(tmp_path, monkeypatch):
    secret = "let-me-in"
    monkeypatch.setenv("TELA_SHARED_SECRET", secret)
    with _client(tmp_path) as client:
        page = client.get("/")
        assert page.status_code == 401
        # 口令页是一个完整 HTML 文档，必须自己挡住 iframe 嵌套与脚本
        assert page.headers["x-frame-options"] == "DENY"
        assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
        assert page.headers["referrer-policy"] == "no-referrer"
        assert page.headers["x-content-type-options"] == "nosniff"
        assert page.headers["cache-control"] == "no-store"
        assert page.headers["permissions-policy"].startswith("camera=()")

        redirect = client.get(f"/?k={secret}", follow_redirects=False)
        assert redirect.status_code == 303
        # 303 的存在意义就是让 ?k= 不进历史记录，别再让它从 Referer 漏出去
        assert redirect.headers["referrer-policy"] == "no-referrer"
        assert redirect.headers["x-frame-options"] == "DENY"
        assert redirect.headers["cache-control"] == "no-store"


def test_query_secret_is_page_only(tmp_path, monkeypatch):
    secret = "let-me-in"
    monkeypatch.setenv("TELA_SHARED_SECRET", secret)
    with _client(tmp_path) as client:
        # API 路径上的 ?k= 不授权：否则口令会进访问日志、代理日志和 Referer
        assert client.get(f"/api/settings?k={secret}").status_code == 401
        # 脚本走请求头；会话校验照旧生效
        allowed = client.get(
            "/api/settings", headers={"X-Tela-Access": secret, "X-Tela-Token": TOKEN}
        )
        assert allowed.status_code == 200
        wrong = client.get("/api/settings", headers={"X-Tela-Access": "nope", "X-Tela-Token": TOKEN})
        assert wrong.status_code == 401
        assert wrong.json()["error"]["code"] == "ACCESS_DENIED"


def test_repeated_failures_get_locked(tmp_path, monkeypatch):
    monkeypatch.setenv("TELA_SHARED_SECRET", "let-me-in")
    monkeypatch.setenv("TELA_ACCESS_MAX_FAILURES", "3")
    monkeypatch.setenv("TELA_ACCESS_LOCKOUT", "60")
    monkeypatch.setenv("TELA_ACCESS_DELAY", "0")
    with _client(tmp_path) as client:
        for _ in range(3):
            assert client.get("/?k=wrong").status_code == 401
        locked = client.get("/?k=wrong")
        assert locked.status_code == 429
        assert locked.json()["error"]["code"] == "ACCESS_LOCKED"
        assert int(locked.headers["retry-after"]) >= 1
        # 锁定期间正确口令也不行，但探活不参与锁定
        assert client.get("/?k=let-me-in").status_code == 429
        assert client.get("/api/health").status_code == 200
