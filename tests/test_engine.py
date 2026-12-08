from __future__ import annotations

import os
from pathlib import Path

import pytest

from app import engine as engine_module
from app.engine import EngineError, EngineManager
from app.util import sha256_file
from tests.conftest import make_engine_zip


def test_install_zip_activates_and_reports_version(manager: EngineManager, tmp_path: Path) -> None:
    zip_path = make_engine_zip(tmp_path / "tela-1.0.0.zip", "1.0.0")
    state = manager.install_zip(zip_path)

    assert state["active"]["version"] == "1.0.0"
    assert state["active"]["exists"] is True
    assert state["active"]["abi"] == 2
    assert state["active"]["source"] == "local"
    assert state["backup"] is None
    assert (manager.versions_dir / "1.0.0" / "tela.exe").is_file()
    assert state["reused"] is False


def test_update_keeps_one_backup_and_prunes_older(manager: EngineManager, tmp_path: Path) -> None:
    manager.install_zip(make_engine_zip(tmp_path / "1.0.0.zip", "1.0.0"))
    manager.install_zip(make_engine_zip(tmp_path / "1.1.0.zip", "1.1.0"))

    state = manager.public_state()
    assert state["active"]["version"] == "1.1.0"
    assert state["backup"]["version"] == "1.0.0"
    assert sorted(p.name for p in manager.versions_dir.iterdir()) == ["1.0.0", "1.1.0"]

    manager.install_zip(make_engine_zip(tmp_path / "1.2.0.zip", "1.2.0"))
    state = manager.public_state()
    assert state["active"]["version"] == "1.2.0"
    assert state["backup"]["version"] == "1.1.0"
    assert sorted(p.name for p in manager.versions_dir.iterdir()) == ["1.1.0", "1.2.0"]


def test_rollback_swaps_active_and_backup(manager: EngineManager, tmp_path: Path) -> None:
    manager.install_zip(make_engine_zip(tmp_path / "1.0.0.zip", "1.0.0"))
    manager.install_zip(make_engine_zip(tmp_path / "1.1.0.zip", "1.1.0"))

    state = manager.rollback()
    assert state["active"]["version"] == "1.0.0"
    assert state["backup"]["version"] == "1.1.0"
    assert state["rolledBackFrom"] == "1.1.0"
    assert state["rolledBackTo"] == "1.0.0"

    again = manager.rollback()
    assert again["active"]["version"] == "1.1.0"


def test_rollback_without_backup_raises(manager: EngineManager, tmp_path: Path) -> None:
    manager.install_zip(make_engine_zip(tmp_path / "1.0.0.zip", "1.0.0"))
    with pytest.raises(EngineError) as info:
        manager.rollback()
    assert info.value.code == "ENGINE_NO_BACKUP"


def test_activate_unknown_version_raises(manager: EngineManager) -> None:
    with pytest.raises(EngineError) as info:
        manager.activate("9.9.9")
    assert info.value.code == "ENGINE_NOT_FOUND"


def test_reinstall_same_version_reuses_payload(manager: EngineManager, tmp_path: Path) -> None:
    zip_path = make_engine_zip(tmp_path / "1.0.0.zip", "1.0.0")
    manager.install_zip(zip_path)
    state = manager.install_zip(zip_path)
    assert state["reused"] is True
    assert state["active"]["version"] == "1.0.0"


def test_failed_smoke_keeps_current_version(manager: EngineManager, tmp_path: Path) -> None:
    manager.install_zip(make_engine_zip(tmp_path / "1.0.0.zip", "1.0.0"))
    bad = make_engine_zip(tmp_path / "broken.zip", "broken")

    with pytest.raises(EngineError) as info:
        manager.install_zip(bad)

    assert info.value.code == "ENGINE_SMOKE_FAILED"
    assert manager.active_version() == "1.0.0"
    assert list(manager.staging_dir.iterdir()) == []


def test_zip_without_exe_is_rejected(manager: EngineManager, tmp_path: Path) -> None:
    import zipfile

    zip_path = tmp_path / "empty.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("readme.txt", "nothing here")

    with pytest.raises(EngineError) as info:
        manager.install_zip(zip_path)
    assert info.value.code == "ENGINE_EXE_MISSING"
    assert list(manager.staging_dir.iterdir()) == []


def test_expected_version_mismatch(manager: EngineManager, tmp_path: Path) -> None:
    zip_path = make_engine_zip(tmp_path / "1.0.0.zip", "1.0.0")
    with pytest.raises(EngineError) as info:
        manager.install_zip(zip_path, expected_version="2.0.0")
    assert info.value.code == "ENGINE_VERSION_MISMATCH"


def test_remove_refuses_active_or_backup(manager: EngineManager, tmp_path: Path) -> None:
    manager.install_zip(make_engine_zip(tmp_path / "1.0.0.zip", "1.0.0"))
    manager.install_zip(make_engine_zip(tmp_path / "1.1.0.zip", "1.1.0"))

    with pytest.raises(EngineError) as active_error:
        manager.remove("1.1.0")
    assert active_error.value.code == "ENGINE_IN_USE"

    with pytest.raises(EngineError) as backup_error:
        manager.remove("1.0.0")
    assert backup_error.value.code == "ENGINE_IN_USE"


def test_external_engine_is_read_only(tmp_path: Path, fake_probe) -> None:
    external = tmp_path / "external-tela"
    external.mkdir()
    (external / "tela.exe").write_text("0.4.27")

    manager = EngineManager(root=tmp_path / "engines", external_dir=external)
    state = manager.public_state()
    assert state["external"] is True
    assert state["installable"] is False
    assert state["active"]["version"] == "0.4.27"
    assert state["active"]["source"] == "linked"

    zip_path = make_engine_zip(tmp_path / "1.0.0.zip", "1.0.0")
    with pytest.raises(EngineError) as info:
        manager.install_zip(zip_path)
    assert info.value.code == "ENGINE_LINKED"

    verify = manager.verify()
    assert verify["ok"] is True
    assert verify["expected"] == "0.4.27"


def test_doctor_mapping(manager: EngineManager, tmp_path: Path) -> None:
    manager.install_zip(make_engine_zip(tmp_path / "1.0.0.zip", "1.0.0"))
    doctor = manager.doctor()

    assert doctor["ok"] is True
    assert doctor["engineVersion"] == "1.0.0"
    assert doctor["gpu"]["runtimeVersion"] == "13.5"
    assert doctor["models"]["checkpoints"] == ["h3.safetensors"]
    assert [check["id"] for check in doctor["checks"]] == [
        "gpu",
        "driver",
        "models",
        "media",
        "cache",
    ]
    assert all(check["status"] == "ok" for check in doctor["checks"])
    assert doctor["issues"] == []


def test_check_update_marks_newer_release(manager: EngineManager, tmp_path: Path) -> None:
    manager.install_zip(make_engine_zip(tmp_path / "0.4.27.zip", "0.4.27"))
    manager._fetch_release = lambda version=None: {  # type: ignore[method-assign]
        "tag_name": "v0.4.34",
        "name": "tela 0.4.34",
        "published_at": "2026-11-01T00:00:00Z",
        "body": "notes",
        "html_url": "https://example.invalid/release",
        "prerelease": False,
        "assets": [
            {
                "name": "tela-0.4.34-windows-x86_64.zip",
                "size": 123,
                "digest": "",
                "browser_download_url": "https://example.invalid/tela.zip",
            }
        ],
    }

    check = manager.check_update(force=True)
    assert check["latest"] == "0.4.34"
    assert check["updateAvailable"] is True
    assert check["windowsAsset"]["name"].endswith("windows-x86_64.zip")
    assert manager.public_state()["lastCheck"]["latest"] == "0.4.34"


def test_move_payload_retries_transient_lock(manager: EngineManager, tmp_path: Path, monkeypatch) -> None:
    zip_path = make_engine_zip(tmp_path / "1.0.0.zip", "1.0.0")
    real_replace = os.replace
    calls = {"count": 0}

    def flaky_replace(src, dst):  # noqa: ANN001
        calls["count"] += 1
        if calls["count"] == 1:
            raise PermissionError(13, "file is locked by another process")
        return real_replace(src, dst)

    monkeypatch.setattr(engine_module.os, "replace", flaky_replace)
    monkeypatch.setattr(engine_module.time, "sleep", lambda _seconds: None)

    state = manager.install_zip(zip_path)

    assert calls["count"] >= 2
    assert state["active"]["version"] == "1.0.0"


def test_move_payload_reports_paths_after_repeated_failure(manager: EngineManager, tmp_path: Path, monkeypatch) -> None:
    zip_path = make_engine_zip(tmp_path / "1.0.0.zip", "1.0.0")

    def locked_replace(_src, _dst):  # noqa: ANN001
        raise PermissionError(13, "still locked")

    monkeypatch.setattr(engine_module.os, "replace", locked_replace)
    monkeypatch.setattr(engine_module.time, "sleep", lambda _seconds: None)

    with pytest.raises(EngineError) as info:
        manager.install_zip(zip_path)

    assert info.value.code == "ENGINE_INSTALL_FAILED"
    assert "source=" in info.value.detail
    assert "target=" in info.value.detail
    assert manager.active_version() is None
    assert list(manager.staging_dir.iterdir()) == []


def test_successful_install_removes_cached_package(manager: EngineManager, tmp_path: Path) -> None:
    zip_path = make_engine_zip(tmp_path / "1.0.0.zip", "1.0.0")
    manager.install_zip(zip_path, cleanup_zip=True)
    assert not zip_path.exists()


def test_failed_install_keeps_cached_package(manager: EngineManager, tmp_path: Path) -> None:
    zip_path = make_engine_zip(tmp_path / "1.0.0.zip", "1.0.0")
    with pytest.raises(EngineError) as info:
        manager.install_zip(zip_path, expected_version="2.0.0", cleanup_zip=True)
    assert info.value.code == "ENGINE_VERSION_MISMATCH"
    assert zip_path.exists()


def test_install_release_reuses_cached_zip(manager: EngineManager, monkeypatch) -> None:
    version = "0.4.34"
    asset_name = f"tela-{version}-windows-x86_64.zip"
    cached = manager.downloads_dir / f"{version}-{asset_name}"
    make_engine_zip(cached, version)
    digest = sha256_file(cached)
    size = cached.stat().st_size

    manager._fetch_release = lambda version=None: {  # type: ignore[method-assign]
        "tag_name": f"v{version}" if version else "v0.4.34",
        "name": "tela 0.4.34",
        "published_at": "2026-11-01T00:00:00Z",
        "body": "",
        "html_url": "https://example.invalid/release",
        "prerelease": False,
        "assets": [
            {
                "name": asset_name,
                "size": size,
                "digest": f"sha256:{digest}",
                "browser_download_url": "https://example.invalid/tela.zip",
            }
        ],
    }
    downloads = {"count": 0}

    def fail_download(*_args, **_kwargs):  # noqa: ANN002, ANN003
        downloads["count"] += 1
        raise AssertionError("cached package should not be downloaded again")

    monkeypatch.setattr(manager, "_download_asset", fail_download)

    state = manager.install_release()

    assert downloads["count"] == 0
    assert state["active"]["version"] == version
    assert not cached.exists()


def test_keep_zip_provider_keeps_package_after_install(tmp_path: Path, fake_probe) -> None:
    manager = EngineManager(root=tmp_path / "engines" / "tela", keep_zip_provider=lambda: True)
    version = "0.4.34"
    asset_name = f"tela-{version}-windows-x86_64.zip"
    cached = manager.downloads_dir / f"{version}-{asset_name}"
    make_engine_zip(cached, version)
    digest = sha256_file(cached)
    size = cached.stat().st_size

    manager._fetch_release = lambda version=None: {  # type: ignore[method-assign]
        "tag_name": f"v{version}" if version else "v0.4.34",
        "name": "tela 0.4.34",
        "published_at": "2026-11-01T00:00:00Z",
        "body": "",
        "html_url": "https://example.invalid/release",
        "prerelease": False,
        "assets": [
            {
                "name": asset_name,
                "size": size,
                "digest": f"sha256:{digest}",
                "browser_download_url": "https://example.invalid/tela.zip",
            }
        ],
    }

    state = manager.install_release()

    assert state["active"]["version"] == version
    # The setting is wired into the same decision the env var controls.
    assert cached.exists()


def test_keep_zip_provider_unreadable_defaults_to_discard(tmp_path: Path, fake_probe) -> None:
    def broken() -> bool:
        raise RuntimeError("settings exploded")

    manager = EngineManager(root=tmp_path / "engines" / "tela", keep_zip_provider=broken)
    zip_path = make_engine_zip(tmp_path / "1.0.0.zip", "1.0.0")
    manager.install_zip(zip_path, cleanup_zip=not manager._state_settings_keep_zip())
    assert not zip_path.exists()


