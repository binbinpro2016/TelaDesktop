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
