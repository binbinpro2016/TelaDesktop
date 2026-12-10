"""User settings persisted as JSON under the data root."""

from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

from . import paths
from .util import atomic_write_json, read_json

DEFAULT_SETTINGS: dict[str, Any] = {
    "schema": 1,
    "paths": {
        "models": "",
        "comfyui": "",
        "cache": "",
        "output": "",
    },
    "engine": {
        "keepZip": False,
    },
    "download": {
        "mirror": "huggingface",
        "proxy": "",
    },
    "ui": {
        "theme": "dark",
        "language": "zh-CN",
        # Check GitHub for a newer engine once when the app starts.
        "checkOnStart": True,
        # Restore the last visited page on launch. Off keeps `overview`.
        "startPage": "overview",
        # Keep Windows awake only while a render is running. Off by default.
        "preventSleep": False,
        # Show a Windows notification when a job finishes while the window is
        # not focused. The in-app toast covers the focused case.
        "notify": True,
    },
    "library": {
        # Write a `<name>.json` sidecar next to every indexed artefact (E05).
        "sidecar": True,
    },
}


def _deep_merge(base: dict, patch: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (patch or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def detect_comfyui() -> str:
    for candidate in paths.comfyui_candidates():
        if candidate.is_dir():
            return str(candidate)
    return ""


class SettingsStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or paths.settings_path()
        self._data = self._load()

    def _load(self) -> dict:
        raw = read_json(self.path, None)
        if not isinstance(raw, dict):
            raw = {}
        return _deep_merge(DEFAULT_SETTINGS, raw)

    def reload(self) -> dict:
        self._data = self._load()
        return self._data

    @property
    def data(self) -> dict:
        return self._data

    def save(self) -> None:
        atomic_write_json(self.path, self._data)

    def update(self, patch: dict) -> dict:
        self._data = _deep_merge(self._data, patch or {})
        self._data["schema"] = 1
        self.save()
        return self._data

    def section(self, name: str) -> dict:
        """Return one settings section, never None (unknown sections are empty)."""
        value = self._data.get(name)
        return value if isinstance(value, dict) else {}

    # -- resolved paths -------------------------------------------------
    def models_dir(self) -> Path:
        value = str(self._data.get("paths", {}).get("models") or "").strip()
        return Path(value).expanduser() if value else paths.home_models_dir()

    def comfyui_dir(self) -> Path | None:
        value = str(self._data.get("paths", {}).get("comfyui") or "").strip()
        if value.lower() in {"off", "none"}:
            return None
        if value:
            return Path(value).expanduser()
        detected = detect_comfyui()
        return Path(detected) if detected else None

    def comfyui_configured(self) -> Path | None:
        """The ComfyUI root the user pinned, ignoring auto-detection.

        Auto-detection only feeds the settings-page suggestion; merging a
        detected tree into the catalog behind the user's back would make the
        model list depend on whatever happens to live in ``~/ComfyUI``.
        """
        value = str(self._data.get("paths", {}).get("comfyui") or "").strip()
        if not value or value.lower() in {"off", "none"}:
            return None
        return Path(value).expanduser()

    def model_roots(self) -> list[Path]:
        """Roots the model catalog scans, primary (writable) first.

        The engine only resolves ``<TELA_MODELS>/<role dir>/<name>`` for the
        files it looks up by fixed name (video VAE, text encoder, refmods), but
        it accepts an absolute path for ``--checkpoint`` and ``--lora``. So a
        borrowed tree such as ComfyUI's can contribute those two roles without
        pretending the rest of its layout is usable.
        """
        roots = [self.models_dir()]
        comfy = self.comfyui_configured()
        if comfy is not None:
            roots.append(comfy)
        return roots

    def cache_dir(self) -> Path:
        value = str(self._data.get("paths", {}).get("cache") or "").strip()
        return Path(value).expanduser() if value else paths.home_cache_dir()

    def output_dir(self) -> Path:
        value = str(self._data.get("paths", {}).get("output") or "").strip()
        return Path(value).expanduser() if value else paths.home_output_dir()

    def env_for_engine(self) -> dict[str, str]:
        env = {
            "TELA_MODELS": str(self.models_dir()),
            "TELA_CACHE": str(self.cache_dir()),
            "TELA_OUTPUT_DIR": str(self.output_dir()),
            "NO_COLOR": "1",
        }
        comfy = self.comfyui_dir()
        if comfy:
            env["COMFYUI_MODELS"] = str(comfy)
        proxy = str(self._data.get("download", {}).get("proxy") or "").strip()
        if proxy:
            env["HTTP_PROXY"] = proxy
            env["HTTPS_PROXY"] = proxy
        return env

    def public(self) -> dict:
        gpu_comfy = self.comfyui_dir()
        return {
            "settings": self._data,
            "resolved": {
                "models": str(self.models_dir()),
                "comfyui": str(gpu_comfy) if gpu_comfy else "",
                "comfyuiDetected": detect_comfyui(),
                "cache": str(self.cache_dir()),
                "output": str(self.output_dir()),
                "dataRoot": str(paths.data_root()),
                "settingsPath": str(self.path),
                "logsPath": str(paths.logs_dir()),
                "engineRoot": str(paths.engine_root()),
            },
            "env": self.env_for_engine(),
        }

    def engine_env(self) -> dict[str, str]:
        return self.env_for_engine()

    def keep_engine_zip(self) -> bool:
        """Whether a successful engine install should keep its downloaded zip."""
        return bool(self.section("engine").get("keepZip", False))

    def prevent_sleep(self) -> bool:
        """Whether a running render should keep Windows out of system sleep."""
        return bool(self.section("ui").get("preventSleep", False))

    def sidecar_enabled(self) -> bool:
        """Whether indexed artefacts get a ``<name>.json`` sidecar (E05)."""
        return bool(self.section("library").get("sidecar", True))

    def notify_enabled(self) -> bool:
        """Whether finished jobs may raise a Windows notification (D10)."""
        return bool(self.section("ui").get("notify", True))


def ensure_user_dirs(settings: SettingsStore) -> None:
    for directory in (
        settings.models_dir(),
        settings.cache_dir(),
        settings.output_dir(),
    ):
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
    if os.name != "nt":
        return
