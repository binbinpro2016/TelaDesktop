"""Filesystem layout for Tela Desktop.

Frozen layout (per-user install)::

    %LOCALAPPDATA%\\TelaStudio\\        <- APP_ID, kept stable across the rename
        TelaDesktop.exe
        _internal\\            PyInstaller onedir payload
        engines\\tela\\...     managed engine versions
        config\\ jobs\\ library\\ logs\\

Source layout uses ``<repo>/.devdata`` for the same tree, overridable with
``TELA_DATA_DIR``.

``APP_NAME``/``APP_TITLE`` are the product name shown to users. ``APP_ID`` is the
install identity and deliberately still ``TelaStudio``: keeping the install
directory stable upgrades an existing per-user install in place instead of
orphaning its config, drafts and job history.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "TelaDesktop"
APP_TITLE = "Tela Desktop"
APP_ID = "TelaStudio"
APP_EXE = "TelaDesktop.exe"
LEGACY_EXE = "TelaStudio.exe"

ENGINE_ID = "tela"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    """Directory that contains the executable (install root when frozen)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def install_root() -> Path:
    override = os.environ.get("TELA_INSTALL_ROOT")
    if override:
        return Path(override).expanduser().resolve()
    return app_dir()


def data_root() -> Path:
    """Writable per-user data root.

    Frozen builds install per-user, so the install root doubles as the data
    root. Source runs keep data inside the repo for easy inspection.
    """
    override = os.environ.get("TELA_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    if is_frozen():
        return install_root()
    return install_root() / ".devdata"


def engine_root() -> Path:
    return data_root() / "engines" / ENGINE_ID


def engine_versions_dir() -> Path:
    return engine_root() / "versions"


def engine_state_path() -> Path:
    return engine_root() / "state.json"


def engine_downloads_dir() -> Path:
    return engine_root() / ".downloads"


def engine_staging_dir() -> Path:
    return engine_root() / ".staging"


def engine_trash_dir() -> Path:
    return engine_root() / ".trash"


def config_dir() -> Path:
    return data_root() / "config"


def settings_path() -> Path:
    return config_dir() / "settings.json"


def secrets_path() -> Path:
    return config_dir() / "secrets.dat"


def capabilities_dir() -> Path:
    return config_dir() / "capabilities"


def instance_path() -> Path:
    return config_dir() / "instance.json"


def logs_dir() -> Path:
    return data_root() / "logs"


def jobs_dir() -> Path:
    return data_root() / "jobs"


def downloads_dir() -> Path:
    """Model download scratch: ``.part`` files and per-model download state.

    Kept outside the model roots on purpose — a half-written file inside
    ``diffusion_models`` would be picked up by the next scan as a model.
    """
    return data_root() / "downloads"


def models_manifest_path() -> Path:
    """Bundled model manifest (``resources/models/manifest.json``)."""
    bundled = resource_root() / "resources" / "models" / "manifest.json"
    if bundled.is_file():
        return bundled
    return app_dir() / "resources" / "models" / "manifest.json"


def library_dir() -> Path:
    """作品库索引与缩略图缓存。"""
    return data_root() / "library"


def jobs_index_path() -> Path:
    return data_root() / "jobs" / "index.sqlite3"


def webview_data_dir() -> Path:
    return data_root() / "webview"


def resource_root() -> Path:
    """Read-only bundled resources (PyInstaller ``_MEIPASS`` when frozen)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return app_dir()


def web_dist() -> Path:
    bundled = resource_root() / "web" / "dist"
    if bundled.is_dir():
        return bundled
    return app_dir() / "web" / "dist"


def home_models_dir() -> Path:
    return Path.home() / ".tela" / "models"


def home_cache_dir() -> Path:
    return Path.home() / ".cache" / "h3"


def home_output_dir() -> Path:
    return Path.home() / "tela-output"


def comfyui_candidates() -> list[Path]:
    home = Path.home()
    return [
        home / "ComfyUI" / "models",
        home / "Documents" / "ComfyUI" / "models",
    ]


def ensure_runtime_dirs() -> None:
    for p in (
        data_root(),
        config_dir(),
        capabilities_dir(),
        logs_dir(),
        engine_root(),
        engine_versions_dir(),
        engine_downloads_dir(),
        engine_staging_dir(),
        engine_trash_dir(),
        jobs_dir(),
        downloads_dir(),
    ):
        p.mkdir(parents=True, exist_ok=True)


def display_path(path: Path | str) -> str:
    return str(path)
