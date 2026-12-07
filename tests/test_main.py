"""Windowed-startup safeguards."""

from __future__ import annotations

import sys

from app import main as main_mod


def test_ensure_std_streams_replaces_missing_streams(monkeypatch) -> None:
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)

    main_mod._ensure_std_streams()

    assert sys.stdout is not None
    assert sys.stderr is not None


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
