from __future__ import annotations

import json
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import server as server_module
from app.config import SettingsStore
from app.engine import EngineManager
from app.events import EventBus
from app.server import AppContext, create_app
from app.services import EngineService
from tests.conftest import make_engine_zip

TOKEN = "test-token"


def fake_hardware() -> dict:
    return {
        "gpu": {
            "present": True,
            "name": "NVIDIA GeForce RTX 5090",
            "driver": "621.47",
            "memoryMb": 32607,
            "computeCap": 12.0,
            "smArch": "sm_120",
            "deviceCount": 1,
            "source": "test",
            "notes": [],
        },
        "driverCudaCeiling": "13.5",
        "host": {"totalMb": 65536, "availableMb": 50000, "loadPercent": 12.0},
        "readiness": {
            "supported": True,
            "level": "ok",
            "title": "就绪",
            "detail": "硬件满足 tela 要求",
            "reasons": [],
        },
        "platform": {"os": "Windows 11", "python": "3.14"},
    }


def unsupported_hardware() -> dict:
    """The issue #1 machine: RTX 2070 SUPER, sm_75, plenty of VRAM."""
    data = fake_hardware()
    data["gpu"].update(
        {
            "name": "NVIDIA GeForce RTX 2070 SUPER",
            "memoryMb": 8192,
            "computeCap": 7.5,
            "smArch": "sm_75",
        }
    )
    data["driverCudaCeiling"] = "13.1"
    data["readiness"] = {
        "supported": False,
        "level": "block",
        "title": "当前硬件不在 tela 支持范围",
        "detail": "计算能力 7.5 不在支持范围（sm_86 / sm_89 / sm_120 / sm_121）。",
        "reasons": ["计算能力 7.5 不在支持范围（sm_86 / sm_89 / sm_120 / sm_121）"],
    }
    return data


@pytest.fixture()
def app_env(tmp_path: Path, monkeypatch, fake_probe):
    monkeypatch.setenv("TELA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(server_module, "collect_hardware", fake_hardware)

    settings = SettingsStore(tmp_path / "config" / "settings.json")
    engine = EngineManager(root=tmp_path / "engines" / "tela")
    bus = EventBus()
    service = EngineService(engine, bus)
    ctx = AppContext(
        settings=settings,
        engine=engine,
        bus=bus,
        service=service,
        token=TOKEN,
        port=8791,
        jobs_root=tmp_path / "data" / "jobs",
        library_root=tmp_path / "data" / "library",
    )
    app = create_app(ctx)
    with TestClient(app) as client:
        yield client, ctx, tmp_path


@pytest.fixture()
def blocked_env(tmp_path: Path, monkeypatch, fake_probe):
    """Same app on the issue #1 machine: sm_75 with enough VRAM."""
    monkeypatch.setenv("TELA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(server_module, "collect_hardware", unsupported_hardware)

    settings = SettingsStore(tmp_path / "config" / "settings.json")
    engine = EngineManager(root=tmp_path / "engines" / "tela")
    bus = EventBus()
    service = EngineService(engine, bus)
    ctx = AppContext(
        settings=settings,
        engine=engine,
        bus=bus,
        service=service,
        token=TOKEN,
        port=8793,
        jobs_root=tmp_path / "data" / "jobs",
        library_root=tmp_path / "data" / "library",
    )
    with TestClient(create_app(ctx)) as client:
        yield client, ctx, tmp_path


def test_requires_session_cookie(app_env) -> None:
    client, _ctx, _tmp = app_env
    assert client.get("/api/bootstrap").status_code == 403
    # Loading the SPA issues the HttpOnly session cookie.
    assert client.get("/").status_code == 200
    assert client.get("/api/bootstrap").status_code == 200


def test_bootstrap_shape(app_env) -> None:
    client, ctx, _tmp = app_env
    client.get("/")
    payload = client.get("/api/bootstrap").json()

    assert payload["app"]["name"] == "Tela Desktop"
    assert payload["app"]["port"] == 8791
    assert payload["hardware"]["gpu"]["smArch"] == "sm_120"
    assert payload["engine"]["active"] is None
    assert payload["engine"]["installable"] is True
    assert payload["firstRun"] is True
    # M1-C turns the runner on; the library and model centre are still M1-D/M3.
    assert payload["features"]["generation"] is True
    assert payload["features"]["library"] is True
    assert payload["features"]["models"] is True
    assert payload["settings"]["resolved"]["dataRoot"].endswith("data")


def test_settings_patch_deep_merges(app_env) -> None:
    client, _ctx, tmp_path = app_env
    client.get("/")
    models = tmp_path / "models"

    response = client.put(
        "/api/settings",
        json={"patch": {"ui": {"onboarded": True}, "paths": {"models": str(models)}}},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["settings"]["ui"]["onboarded"] is True
    assert body["settings"]["ui"]["language"] == "zh-CN"
    assert body["settings"]["engine"]["keepZip"] is False
    assert body["settings"]["library"]["sidecar"] is True
    assert body["resolved"]["models"] == str(models)

    bootstrap = client.get("/api/bootstrap").json()
    assert bootstrap["firstRun"] is False


def test_saving_paths_invalidates_the_cached_doctor(app_env) -> None:
    """Doctor answers about one model root; changing the root must drop it.

    Otherwise rule 22 keeps reporting a filename mismatch for a file that the
    new root contains, which is exactly what the bug report showed.
    """
    client, ctx, tmp_path = app_env
    client.get("/")

    ctx.doctor._data = {
        "available": True,
        "models": {"dir": str(tmp_path / "old"), "textEncoder": False},
    }
    client.put("/api/settings", json={"patch": {"paths": {"models": str(tmp_path / "new")}}})
    assert ctx.doctor.cached() is None


def test_models_rescan_invalidates_the_cached_doctor(app_env) -> None:
    """「重新扫描」 is what a user presses after adding a missing model file."""
    client, ctx, tmp_path = app_env
    client.get("/")

    ctx.doctor._data = {
        "available": True,
        "models": {"dir": str(tmp_path / "models"), "textEncoder": False},
    }
    assert client.post("/api/models/scan").status_code == 200
    assert ctx.doctor.cached() is None


def test_expired_doctor_is_not_used_to_block_a_job(app_env) -> None:
    """Enqueueing cannot refresh doctor, so an expired verdict cannot block."""
    client, ctx, _tmp = app_env
    client.get("/")

    ctx.doctor._data = {"available": True, "models": {"dir": "x", "textEncoder": False}}
    ctx.doctor._at = 0.0  # older than any ttl
    assert ctx._doctor_models(refresh=False) is None

    # A fresh verdict is still used.
    ctx.doctor._at = time.time()
    assert ctx._doctor_models(refresh=False) is not None


def test_overview_models_block_follows_the_catalog(app_env) -> None:
    """The overview builds its "模型文件" line from doctor's ``models`` block.

    Doctor can describe a different (or stale) directory, so that block must be
    overlaid with the catalog verdict — otherwise the checklist says "尚未找到
    DiT / 文本编码器" while the体检 row above it says the roles are ready.
    """
    client, ctx, tmp_path = app_env
    client.get("/")

    root = tmp_path / "models"
    (root / "diffusion_models").mkdir(parents=True)
    (root / "diffusion_models" / "dit.safetensors").write_bytes(b"x" * 16)
    (root / "text_encoders").mkdir()
    (root / "text_encoders" / "te.safetensors").write_bytes(b"x" * 16)
    client.put("/api/settings", json={"patch": {"paths": {"models": str(root)}}})

    # Doctor disagrees: it reports an empty root.
    ctx.doctor._data = {
        "available": True,
        "ok": False,
        "checks": [],
        "issues": [{"code": "MODELS_MISSING", "severity": "error", "message": "缺少模型"}],
        "models": {
            "dir": str(root),
            "checkpoints": [],
            "textEncoder": False,
            "videoVaeEnc": True,
            "videoVaeDec": False,
        },
    }
    ctx.doctor._at = time.time()

    doc = client.get("/api/system/doctor").json()
    assert doc["models"]["ready"] is True
    assert doc["models"]["textEncoder"] is True
    assert doc["models"]["checkpoints"], "overview counts DiT from this list"
    assert doc["models"]["source"] == "catalog"

    boot = client.get("/api/bootstrap").json()
    assert boot["doctor"]["models"]["ready"] is True
    # A stale "models missing" complaint must not survive into the overview.
    codes = [issue.get("code") for issue in boot["doctor"]["issues"]]
    assert "MODELS_MISSING" not in codes


def test_stale_doctor_row_is_rechecked_instead_of_shown(app_env) -> None:
    """A cached "文本编码器缺失" must not surface once the files are there.

    The "tela doctor · 模型" row is inserted to explain a disagreement. If the
    disagreement is only stale cache, refresh doctor before rendering it —
    otherwise the体检 shows a contradicting verdict for a root that is ready.
    """
    client, ctx, tmp_path = app_env
    client.get("/")

    root = tmp_path / "models"
    (root / "diffusion_models").mkdir(parents=True)
    (root / "diffusion_models" / "dit.safetensors").write_bytes(b"x" * 16)
    (root / "text_encoders").mkdir()
    (root / "text_encoders" / "te.safetensors").write_bytes(b"x" * 16)
    client.put("/api/settings", json={"patch": {"paths": {"models": str(root)}}})

    # Stale cache from before the files existed.
    ctx.doctor._data = {
        "available": True,
        "ok": False,
        "checks": [],
        "issues": [],
        "models": {
            "dir": str(root),
            "checkpoints": [{"name": "dit.safetensors"}],
            "textEncoder": False,
            "videoVaeEnc": True,
            "videoVaeDec": False,
        },
    }
    ctx.doctor._at = time.time()

    doc = client.get("/api/system/doctor").json()
    rows = [c for c in doc.get("checks") or [] if c.get("id") == "doctor_models"]
    assert rows == [], "stale disagreement must be re-checked, not reported"
    assert doc["models"]["ready"] is True


def test_engine_install_endpoint_runs_pipeline(app_env) -> None:
    client, ctx, tmp_path = app_env
    client.get("/")
    zip_path = make_engine_zip(tmp_path / "tela-1.0.0.zip", "1.0.0")

    response = client.post("/api/engine/install", json={"zipPath": str(zip_path)})
    assert response.status_code == 200
    assert response.json()["install"]["state"] == "running"

    deadline = time.time() + 10
    while time.time() < deadline:
        state = client.get("/api/engine").json()
        if state["install"]["state"] != "running":
            break
        time.sleep(0.05)

    assert state["install"]["state"] == "succeeded", state["install"]
    assert state["engine"]["active"]["version"] == "1.0.0"
    assert state["engine"]["active"]["exists"] is True


def test_engine_install_rejects_symlink_zip(app_env) -> None:
    client, _ctx, tmp_path = app_env
    client.get("/")
    bad = tmp_path / "evil.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("../escape.txt", "nope")

    response = client.post("/api/engine/install", json={"zipPath": str(bad)})
    assert response.status_code == 200

    deadline = time.time() + 10
    while time.time() < deadline:
        state = client.get("/api/engine").json()["install"]
        if state["state"] != "running":
            break
        time.sleep(0.05)

    assert state["state"] == "failed"
    assert state["error"]["code"] == "ENGINE_EXTRACT_FAILED"
    assert not (tmp_path / "escape.txt").exists()


def test_engine_install_refused_on_unsupported_gpu(blocked_env) -> None:
    """Issue #1 (P1): an sm_75 card must not be sent a ~600 MB download.

    Nothing is started, so the install state stays ``idle`` and no zip is
    fetched — the refusal happens before the pipeline picks a source.
    """
    client, _ctx, tmp_path = blocked_env
    client.get("/")

    response = client.post("/api/engine/install", json={"version": "1.0.0"})
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "ENGINE_GPU_UNSUPPORTED"
    assert "支持范围" in error["message"]
    assert "sm_75" in error["detail"] or "7.5" in error["detail"]

    # Importing a local zip is refused too: the machine cannot render either way.
    zip_path = make_engine_zip(tmp_path / "tela-1.0.0.zip", "1.0.0")
    zipped = client.post("/api/engine/install", json={"zipPath": str(zip_path)})
    assert zipped.status_code == 400
    assert zipped.json()["error"]["code"] == "ENGINE_GPU_UNSUPPORTED"

    assert client.get("/api/engine").json()["install"]["state"] == "idle"
    versions = tmp_path / "engines" / "tela" / "versions"
    assert not versions.exists() or list(versions.iterdir()) == []


def test_validate_does_not_report_ok_on_unsupported_gpu(blocked_env) -> None:
    """Issue #1 (P2): the estimate chip must not read green on a dead GPU."""
    client, _ctx, _tmp = blocked_env
    client.get("/")

    body = client.post("/api/validate", json={"spec": {"mode": "t2v"}}).json()
    estimate = body["estimate"]
    assert estimate["level"] == "block"
    assert any("架构" in note for note in estimate["notes"])
    # The numbers survive, so the UI can still show "≈ 4.5 GB".
    assert estimate["vramPeakMb"] > 0

    # The block also comes from the rule layer, not just the chip.
    assert any(issue["code"] == "V01_GPU_ARCH" for issue in body["issues"])


def test_verify_accepts_empty_payload(app_env) -> None:
    client, ctx, tmp_path = app_env
    client.get("/")
    manager = ctx.engine
    manager.install_zip(make_engine_zip(tmp_path / "tela-1.0.0.zip", "1.0.0"))

    response = client.post("/api/engine/verify", json={})
    assert response.status_code == 200
    assert response.json()["verify"]["ok"] is True
    assert response.json()["verify"]["version"] == "1.0.0"


def test_engine_change_blocked_while_job_runs(app_env) -> None:
    """Switching the engine mid-render would kill the run; refuse with 409."""
    client, ctx, tmp_path = app_env
    client.get("/")
    ctx.engine.install_zip(make_engine_zip(tmp_path / "tela-1.0.1.zip", "1.0.1"))

    job = ctx.jobs.create({"mode": "i2v"}, title="busy", argv=[], display="")
    ctx.jobs.mark_started(job["id"], pid=None, engine_version="1.0.0")

    for path_, payload in (
        ("/api/engine/verify", {}),
        ("/api/engine/activate", {"version": "1.0.1"}),
        ("/api/engine/rollback", None),
        ("/api/engine/install", {"version": "1.0.1"}),
    ):
        response = client.post(path_, json=payload) if payload is not None else client.post(path_)
        assert response.status_code == 409, path_
        error = response.json()["error"]
        assert error["code"] == "ENGINE_BUSY"
        assert "正在运行" in error["message"]

    remove = client.delete("/api/engine/versions/1.0.0")
    assert remove.status_code == 409
    assert remove.json()["error"]["code"] == "ENGINE_BUSY"

    # Once the job is no longer running the same call goes through.
    ctx.jobs.finish(job["id"], "cancelled")
    assert client.post("/api/engine/verify", json={}).status_code == 200


def test_error_envelope_for_missing_engine(app_env) -> None:
    client, _ctx, _tmp = app_env
    client.get("/")
    response = client.post("/api/engine/verify", json={})
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "ENGINE_NOT_FOUND"
    assert error["message"]


def test_external_engine_blocks_install(tmp_path: Path, monkeypatch, fake_probe) -> None:
    monkeypatch.setenv("TELA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(server_module, "collect_hardware", fake_hardware)
    external = tmp_path / "external"
    external.mkdir()
    (external / "tela.exe").write_text("0.4.27")

    settings = SettingsStore(tmp_path / "config" / "settings.json")
    engine = EngineManager(root=tmp_path / "engines", external_dir=external)
    bus = EventBus()
    ctx = AppContext(
        settings=settings,
        engine=engine,
        bus=bus,
        service=EngineService(engine, bus),
        token=TOKEN,
        port=8792,
        external_engine=True,
        jobs_root=tmp_path / "data" / "jobs",
        library_root=tmp_path / "data" / "library",
    )
    with TestClient(create_app(ctx)) as client:
        client.get("/")
        response = client.post("/api/engine/install", json={"version": "1.0.0"})
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "ENGINE_LINKED"
        assert client.get("/api/bootstrap").json()["features"]["engineManagement"] is False


def test_diagnostics_zip(app_env) -> None:
    client, _ctx, _tmp = app_env
    client.get("/")
    response = client.post("/api/system/diagnostics", json={"includeSettings": True, "includeLogs": False})
    assert response.status_code == 200
    target = Path(response.json()["path"])
    assert target.is_file()
    with zipfile.ZipFile(target) as zf:
        names = set(zf.namelist())
        assert {"meta.json", "settings.redacted.json", "doctor.json", "README.txt"} <= names


def test_logs_tail_empty(app_env) -> None:
    client, _ctx, _tmp = app_env
    client.get("/")
    response = client.get("/api/logs/tail?lines=50")
    assert response.status_code == 200
    assert response.json()["lines"] == []


def test_spa_is_served(app_env) -> None:
    client, _ctx, _tmp = app_env
    response = client.get("/")
    assert response.status_code == 200
    assert '<div id="root">' in response.text
    assert "Content-Security-Policy" in response.headers


def test_download_proxy_round_trips_and_reaches_the_engine_env(app_env) -> None:
    """The proxy field had no UI; the backend still has to honour what it saves.

    ``config.env_for_engine`` injects ``HTTP_PROXY`` / ``HTTPS_PROXY`` for the
    tela child process and ``downloads._proxy()`` hands it to the downloader, so
    the settings round trip is the contract the new settings card relies on.
    """
    client, ctx, _tmp = app_env
    client.get("/")

    assert "HTTP_PROXY" not in ctx.settings.env_for_engine()

    response = client.put("/api/settings", json={"patch": {"download": {"proxy": "http://127.0.0.1:7890"}}})
    assert response.status_code == 200
    body = response.json()
    assert body["settings"]["download"]["proxy"] == "http://127.0.0.1:7890"
    assert body["settings"]["download"]["mirror"] == "huggingface"
    assert body["env"]["HTTP_PROXY"] == "http://127.0.0.1:7890"
    assert body["env"]["HTTPS_PROXY"] == "http://127.0.0.1:7890"

    # Clearing it must remove the variables again, not leave empty strings.
    cleared = client.put("/api/settings", json={"patch": {"download": {"proxy": ""}}}).json()
    assert "HTTP_PROXY" not in cleared["env"]
    assert "HTTPS_PROXY" not in cleared["env"]

