"""Windowed-startup safeguards."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

from app import main as main_mod


def test_ensure_std_streams_replaces_missing_streams(monkeypatch) -> None:
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)

    main_mod._ensure_std_streams()

    assert sys.stdout is not None
    assert sys.stderr is not None


def test_runner_shutdown_call_sites_use_keyword_timeout() -> None:
    """``JobRunner.shutdown`` is keyword-only; a positional call raises TypeError.

    The exit path in ``app/main.py`` swallowed that TypeError, so the runner
    thread was never joined and a running job was never cancelled on quit.
    """

    root = Path(main_mod.__file__).resolve().parent
    offenders: list[str] = []
    for path in sorted(root.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not isinstance(func, ast.Attribute) or func.attr != "shutdown":
                continue
            if any(isinstance(arg, ast.Starred) for arg in node.args):
                offenders.append(f"{path.name}:{node.lineno} (starred args)")
            elif node.args:
                offenders.append(f"{path.name}:{node.lineno} (positional args)")

    assert not offenders, "shutdown() takes keyword-only arguments: " + ", ".join(offenders)


def test_start_server_disables_uvicorn_log_config(monkeypatch) -> None:
    import uvicorn

    captured: dict[str, object] = {}

    class FakeConfig:
        def __init__(self, app, **kwargs) -> None:  # noqa: ANN001
            captured.update(kwargs)

    class FakeServer:
        def __init__(self, config) -> None:  # noqa: ANN001
            self.should_exit = False

        def run(self) -> None:
            return None

    monkeypatch.setattr(uvicorn, "Config", FakeConfig)
    monkeypatch.setattr(uvicorn, "Server", FakeServer)

    _, thread = main_mod._start_server(object(), 1234)
    thread.join(timeout=2)

    assert captured["log_config"] is None


# --- LAN bind is refused in window mode (review issue 6) -------------------


def test_loopback_spellings_are_recognised() -> None:
    for host in ("127.0.0.1", "localhost", "LOCALHOST", " 127.0.0.1 ", "::1"):
        assert main_mod.is_loopback(host), host


def test_non_loopback_hosts_are_not_loopback() -> None:
    for host in ("0.0.0.0", "192.168.1.6", "::", "", "example.com"):
        assert not main_mod.is_loopback(host), host


def test_lan_host_is_refused_in_window_mode() -> None:
    """The WebView2 shell loads 127.0.0.1, so a LAN bind there would be silent."""
    args = main_mod.parse_args(["--host", "0.0.0.0"])

    error = main_mod.lan_host_error(args)

    assert error, "window mode must refuse a non-loopback --host"
    assert "0.0.0.0" in error
    assert "--no-window" in error and "--browser" in error


def test_lan_host_is_allowed_for_headless_entry_points() -> None:
    for flag in ("--no-window", "--browser"):
        args = main_mod.parse_args(["--host", "0.0.0.0", flag])
        assert main_mod.lan_host_error(args) == "", flag


def test_lan_host_is_allowed_for_smoke_test() -> None:
    args = main_mod.parse_args(["--host", "0.0.0.0", "--smoke-test"])
    assert main_mod.lan_host_error(args) == ""


def test_loopback_host_is_allowed_in_window_mode() -> None:
    for host in ("127.0.0.1", "localhost"):
        args = main_mod.parse_args(["--host", host])
        assert main_mod.lan_host_error(args) == "", host


def test_default_host_stays_loopback() -> None:
    """The 127.0.0.1-only invariant must survive without any flag."""
    args = main_mod.parse_args([])
    assert main_mod.is_loopback(args.host)


def test_tela_bind_env_var_is_checked_too(monkeypatch) -> None:
    """``TELA_BIND`` feeds the same default, so it cannot slip past the gate.

    Double-clicking the packaged exe passes no argv, so the env var is the
    only way to reach a LAN bind in window mode - and it must be refused.
    """
    monkeypatch.setenv("TELA_BIND", "0.0.0.0")

    args = main_mod.parse_args([])

    assert args.host == "0.0.0.0"
    assert main_mod.lan_host_error(args), "TELA_BIND must not bypass the gate"


def test_main_exits_before_binding_when_lan_bind_is_refused(monkeypatch) -> None:
    """Refusal must happen before a port is picked or a server is started."""
    started: list[str] = []
    shown: list[str] = []

    monkeypatch.setattr(main_mod, "_set_app_id", lambda: None)
    monkeypatch.setattr(main_mod.paths, "ensure_runtime_dirs", lambda: None)
    monkeypatch.setattr(main_mod.logging_setup, "configure", lambda *a, **k: None)
    monkeypatch.setattr(main_mod, "pick_port", lambda preferred=0: started.append("pick_port") or 1234)
    monkeypatch.setattr(main_mod, "_start_server", lambda *a, **k: started.append("_start_server"))
    monkeypatch.setattr(main_mod, "_message_box", lambda text, title="": shown.append(text))

    code = main_mod.main(["--host", "0.0.0.0"])

    assert code == 2
    assert started == [], "nothing may be bound when the combination is refused"
    assert shown and "0.0.0.0" in shown[0]
