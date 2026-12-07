"""Shared fixtures for the Tela Desktop backend tests.

The tests never touch a real tela build or the GPU: ``run_capture`` is
replaced with a tiny fake that reads a ``version`` marker from the fake
``tela.exe`` file, and every writable path lives under ``tmp_path``.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from app import engine as engine_module
from app.engine import EngineManager


FAKE_ABI = 2


def make_engine_zip(
    target: Path,
    version: str,
    *,
    nested: bool = True,
    payload: str = "x" * 256,
) -> Path:
    """Build a release-shaped zip containing a fake ``tela.exe``."""
    prefix = "tela-windows-x86_64/" if nested else ""
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(prefix + "tela.exe", version)
        zf.writestr(prefix + "share/model.gguf", payload)
        zf.writestr(prefix + "README.txt", "fake tela build")
    return target


@pytest.fixture()
def fake_probe(monkeypatch):
    """Patch engine probing so fake exe files report their own version."""

    def fake_run_capture(argv, *, timeout=30.0, env=None, cwd=None):  # noqa: ARG001
        exe = Path(argv[0])
        if len(argv) > 1 and argv[1] == "doctor":
            import json

            return 0, json.dumps(
                {
                    "ok": True,
                    "gpu": {
                        "ok": True,
                        "name": "NVIDIA GeForce RTX 5090",
                        "cc": 120,
                        "support": "supported",
                        "vram_total_mb": 32607,
                        "vram_free_mb": 30000,
                        "driver_version": 12080,
                        "runtime_version": 13050,
                        "max_resident_blocks": {"default": 12},
                    },
                    "models": {
                        "dir": "C:/models",
                        "checkpoints": ["h3.safetensors"],
                        "text_encoder": True,
                        "video_vae_enc": True,
                        "video_vae_dec": True,
                        "image_vae": "flux-vae.safetensors",
                        "audio_vae": True,
                    },
                    "media": {
                        "ffmpeg": True,
                        "ffprobe": True,
                        "version": "ffmpeg version 7.1 Copyright (c) 2000-2024",
                    },
                    "host": {"ram_total_mb": 65536, "ram_avail_mb": 50000},
                    "cache": {"dir": "C:/cache", "writable": True},
                }
            )
        try:
            marker = exe.read_text(encoding="utf-8").strip()
        except OSError:
            return 127, f"executable not found: {exe}"
        if marker == "broken":
            return 1, "boom: fake engine cannot start"
        return 0, f"tela {marker}\nabi {FAKE_ABI}\n"

    monkeypatch.setattr(engine_module, "run_capture", fake_run_capture)
    return fake_run_capture


@pytest.fixture()
def manager(tmp_path: Path, fake_probe) -> EngineManager:
    return EngineManager(root=tmp_path / "engines" / "tela")
