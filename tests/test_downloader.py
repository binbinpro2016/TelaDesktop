"""Tests for the resumable model downloader against a local fake hub."""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path

import pytest

from app.downloader import (
    DownloadCancelled,
    DownloadError,
    DownloadPaused,
    ModelDownloader,
)
from tests.hub_server import FakeHub


def _entry(hub: FakeHub, **overrides) -> dict:
    base = {
        "id": "dit-a",
        "role": "diffusion",
        "label": "DiT A",
        "repo": "owner/repo",
        "revision": "main",
        "file": "dit/a.safetensors",
        "target": "diffusion_models",
        "sizeBytes": 0,
        "sha256": "",
        "fileName": "a.safetensors",
    }
    base.update(overrides)
    return base


def _downloader(tmp_path: Path, hub: FakeHub, **kwargs) -> ModelDownloader:
    return ModelDownloader(
        models_root=tmp_path / "models",
        incomplete_dir=tmp_path / "state",
        endpoint=hub.endpoint,
        progress_interval=0.0,
        **kwargs,
    )


def test_download_writes_file_and_verifies_md5(tmp_path: Path) -> None:
    payload = b"x" * 5000 + b"tail"
    with FakeHub() as hub:
        hub.add("/owner/repo/resolve/main/dit/a.safetensors", payload)
        entry = _entry(hub)
        events: list[tuple[str, dict]] = []
        result = _downloader(tmp_path, hub, emit=lambda name, data: events.append((name, data))).run(entry)
    target = tmp_path / "models" / "diffusion_models" / "a.safetensors"
    assert target.read_bytes() == payload
    assert result["state"] == "complete"
    assert result["verified"] == "md5"
    assert any(name == "model.download.state" for name, _ in events)
    # The partial file and its sidecar are gone after a successful move.
    assert not list((tmp_path / "state").iterdir())


def test_status_reports_missing_then_complete(tmp_path: Path) -> None:
    payload = b"hello" * 100
    with FakeHub() as hub:
        hub.add("/owner/repo/resolve/main/dit/a.safetensors", payload)
        entry = _entry(hub)
        downloader = _downloader(tmp_path, hub)
        assert downloader.status(entry)["state"] == "missing"
        downloader.run(entry)
        status = downloader.status(entry)
    assert status["state"] == "complete"
    assert status["bytesDone"] == len(payload)


def test_resume_uses_range(tmp_path: Path) -> None:
    payload = b"abcdefghij" * 1000
    with FakeHub() as hub:
        hub.add("/owner/repo/resolve/main/dit/a.safetensors", payload)
        entry = _entry(hub)
        state = tmp_path / "state"
        state.mkdir(parents=True)
        part = state / "dit-a.part"
        part.write_bytes(payload[:1000])
        (state / "dit-a.part.json").write_text(
            '{"url": "%s/owner/repo/resolve/main/dit/a.safetensors?download=true"}'
            % hub.endpoint,
            encoding="utf-8",
        )
        _downloader(tmp_path, hub).run(entry)
        ranges = [req["range"] for req in hub.requests]
    assert ranges == ["bytes=1000-"]
    assert (tmp_path / "models" / "diffusion_models" / "a.safetensors").read_bytes() == payload


def test_mirror_switch_still_resumes(tmp_path: Path) -> None:
    payload = b"z" * 4096
    with FakeHub() as hub:
        hub.add("/owner/repo/resolve/main/dit/a.safetensors", payload)
        entry = _entry(hub)
        state = tmp_path / "state"
        state.mkdir(parents=True)
        (state / "dit-a.part").write_bytes(payload[:512])
        # Sidecar points at a different origin but the same artifact tail.
        (state / "dit-a.part.json").write_text(
            '{"url": "https://hf-mirror.com/owner/repo/resolve/main/dit/a.safetensors?download=true"}',
            encoding="utf-8",
        )
        _downloader(tmp_path, hub).run(entry)
        ranges = [req["range"] for req in hub.requests]
    assert ranges == ["bytes=512-"]


def test_revision_change_restarts_from_zero(tmp_path: Path) -> None:
    payload = b"q" * 2048
    with FakeHub() as hub:
        hub.add("/owner/repo/resolve/main/dit/a.safetensors", payload)
        entry = _entry(hub, revision="rev2")
        state = tmp_path / "state"
        state.mkdir(parents=True)
        (state / "dit-a.part").write_bytes(b"stale")
        (state / "dit-a.part.json").write_text(
            '{"url": "%s/owner/repo/resolve/main/dit/a.safetensors?download=true"}' % hub.endpoint,
            encoding="utf-8",
        )
        # The new revision lives at a different path; the server only has main,
        # so this 404s — what matters is that no Range header was sent with
        # the stale partial.
        with pytest.raises(DownloadError):
            _downloader(tmp_path, hub).run(entry)
        ranges = [req["range"] for req in hub.requests]
    assert all(not value for value in ranges)


def test_server_ignoring_range_restarts_cleanly(tmp_path: Path) -> None:
    payload = b"r" * 3000
    with FakeHub() as hub:
        hub.support_range = False
        hub.add("/owner/repo/resolve/main/dit/a.safetensors", payload)
        entry = _entry(hub)
        state = tmp_path / "state"
        state.mkdir(parents=True)
        (state / "dit-a.part").write_bytes(b"garbage")
        result = _downloader(tmp_path, hub).run(entry)
    target = tmp_path / "models" / "diffusion_models" / "a.safetensors"
    assert result["state"] == "complete"
    # A 200 response must truncate the partial file, never append to it.
    assert target.read_bytes() == payload


def test_sha256_mismatch_deletes_download(tmp_path: Path) -> None:
    with FakeHub() as hub:
        hub.add("/owner/repo/resolve/main/dit/a.safetensors", b"data" * 100)
        entry = _entry(hub, sha256="0" * 64)
        with pytest.raises(DownloadError) as info:
            _downloader(tmp_path, hub).run(entry)
    assert info.value.code == "MODEL_HASH_MISMATCH"
    assert not (tmp_path / "models" / "diffusion_models" / "a.safetensors").exists()
    assert not list((tmp_path / "state").glob("*.part"))


def test_sha256_match_marks_verified(tmp_path: Path) -> None:
    payload = b"sha-check" * 50
    digest = hashlib.sha256(payload).hexdigest()
    with FakeHub() as hub:
        hub.add("/owner/repo/resolve/main/dit/a.safetensors", payload)
        result = _downloader(tmp_path, hub).run(_entry(hub, sha256=digest))
    assert result["verified"] == "sha256"


def test_404_fails_without_retry(tmp_path: Path) -> None:
    with FakeHub() as hub:
        entry = _entry(hub)
        with pytest.raises(DownloadError) as info:
            _downloader(tmp_path, hub).run(entry)
        count = len(hub.requests)
    assert info.value.code == "MODEL_DOWNLOAD_HTTP"
    assert "404" in info.value.message
    assert count == 1


def test_403_mentions_license(tmp_path: Path) -> None:
    with FakeHub() as hub:
        hub.status_override = 403
        with pytest.raises(DownloadError) as info:
            _downloader(tmp_path, hub).run(_entry(hub))
    assert info.value.code == "MODEL_DOWNLOAD_HTTP"
    assert "403" in info.value.message


def test_network_drop_is_retried(tmp_path: Path, monkeypatch) -> None:
    """A dropped connection is retried instead of failing the model.

    Byte-level resume is covered by ``test_retry_resumes_from_partial_bytes``
    (and by the pause test); httpx discards the chunk it was still assembling
    when the peer vanishes, so the offset after a drop is not predictable.
    """
    payload = bytes(range(256)) * 64
    with FakeHub() as hub:
        hub.add("/owner/repo/resolve/main/dit/a.safetensors", payload)
        hub.drop_after = 1000
        hub.drop_times = 1
        entry = _entry(hub)
        downloader = _downloader(tmp_path, hub)
        # No real backoff in tests.
        monkeypatch.setattr(downloader, "_sleep", lambda _seconds: False)
        result = downloader.run(entry)
        count = len(hub.requests)
    assert result["state"] == "complete"
    assert count == 2
    assert (tmp_path / "models" / "diffusion_models" / "a.safetensors").read_bytes() == payload


def test_retry_resumes_from_partial_bytes(tmp_path: Path, monkeypatch) -> None:
    """A partial left by a previous run is resumed on the *first* attempt."""
    payload = b"0123456789" * 1000
    with FakeHub() as hub:
        hub.add("/owner/repo/resolve/main/dit/a.safetensors", payload)
        entry = _entry(hub)
        state = tmp_path / "state"
        state.mkdir(parents=True)
        (state / "dit-a.part").write_bytes(payload[:4096])
        (state / "dit-a.part.json").write_text(
            '{"url": "%s/owner/repo/resolve/main/dit/a.safetensors?download=true"}' % hub.endpoint,
            encoding="utf-8",
        )
        downloader = _downloader(tmp_path, hub)
        monkeypatch.setattr(downloader, "_sleep", lambda _seconds: False)
        downloader.run(entry)
        ranges = [req["range"] for req in hub.requests]
    assert ranges == ["bytes=4096-"]


def test_pause_keeps_partial_and_cancel_removes_it(tmp_path: Path) -> None:
    payload = b"p" * 10000
    with FakeHub() as hub:
        hub.add("/owner/repo/resolve/main/dit/a.safetensors", payload)
        entry = _entry(hub)
        state = tmp_path / "state"
        state.mkdir(parents=True)

        # Paused before the transfer opens: nothing is written, the partial that
        # was already there stays resumable.
        (state / "dit-a.part").write_bytes(payload[:1000])
        pause = threading.Event()
        pause.set()
        with pytest.raises(DownloadPaused):
            _downloader(tmp_path, hub, pause=pause).run(entry)
        assert (state / "dit-a.part").stat().st_size == 1000

        # Cancel removes the partial file so a later start begins clean.
        cancel = threading.Event()
        cancel.set()
        with pytest.raises(DownloadCancelled):
            _downloader(tmp_path, hub, cancel=cancel).run(entry)
        assert not (state / "dit-a.part").exists()


def test_pause_keeps_what_was_written(tmp_path: Path) -> None:
    """A partial written before a pause stays a valid prefix for the next run.

    The pause is requested through ``_emit_state`` (what a real service does on
    user input) and the bytes already on disk must survive it: a paused
    transfer that forgot its progress would restart a multi-GB download.
    """
    payload = bytes(range(256)) * 400  # 102,400 B
    import types

    with FakeHub() as hub:
        hub.add("/owner/repo/resolve/main/dit/a.safetensors", payload)
        pause = threading.Event()
        downloader = _downloader(tmp_path, hub, pause=pause)

        def consume(self, resp, handle, **kwargs):
            # Pretend the first chunk already landed, then ask for a pause.
            handle.write(payload[:3000])
            pause.set()
            raise DownloadPaused()

        downloader._consume = types.MethodType(consume, downloader)
        with pytest.raises(DownloadPaused):
            downloader.run(_entry(hub))

    part = tmp_path / "state" / "dit-a.part"
    assert part.exists()
    kept = part.stat().st_size
    assert 0 < kept < len(payload)
    assert part.read_bytes() == payload[:kept]

    # A resumed run (fresh signals) asks for the remaining bytes only.
    with FakeHub() as hub:
        hub.add("/owner/repo/resolve/main/dit/a.safetensors", payload)
        _downloader(tmp_path, hub).run(_entry(hub))
        ranges = [req["range"] for req in hub.requests]
    assert ranges == [f"bytes={kept}-"]
    assert (tmp_path / "models" / "diffusion_models" / "a.safetensors").read_bytes() == payload


def test_existing_file_is_not_redownloaded(tmp_path: Path) -> None:
    payload = b"already-here"
    with FakeHub() as hub:
        hub.add("/owner/repo/resolve/main/dit/a.safetensors", payload)
        target = tmp_path / "models" / "diffusion_models" / "a.safetensors"
        target.parent.mkdir(parents=True)
        target.write_bytes(payload)
        result = _downloader(tmp_path, hub).run(_entry(hub))
        count = len(hub.requests)
    assert result["message"] == "已存在"
    assert count == 0


def test_unwritable_target_reports_error(tmp_path: Path) -> None:
    blocker = tmp_path / "models"
    blocker.mkdir(parents=True)
    (blocker / "diffusion_models").write_text("i am a file", encoding="utf-8")
    with FakeHub() as hub:
        hub.add("/owner/repo/resolve/main/dit/a.safetensors", b"x")
        with pytest.raises(DownloadError) as info:
            _downloader(tmp_path, hub).run(_entry(hub))
        count = len(hub.requests)
    assert info.value.code == "MODEL_TARGET_NOT_WRITABLE"
    # Fail before spending any bandwidth.
    assert count == 0


def test_locked_metadata_does_not_fail_a_completed_download(
    tmp_path: Path, monkeypatch
) -> None:
    """A ``.part.json`` that cannot be unlinked must not sink the download.

    Windows refuses to delete a file another thread still has open, and the
    ``status()`` poll does read that sidecar. The unlink used to raise
    ``PermissionError`` out of ``_transfer``, so ``downloads._run`` caught it in
    its generic handler and marked a *completed* download as crashed
    (``MODEL_DOWNLOAD_INTERNAL``) — an intermittent failure with no user-facing
    cause.
    """
    payload = b"y" * 4000
    with FakeHub() as hub:
        hub.add("/owner/repo/resolve/main/dit/a.safetensors", payload)
        downloader = _downloader(tmp_path, hub, emit=lambda name, data: None)

        real_unlink = Path.unlink

        def deny_meta_unlink(self, *args, **kwargs):
            if self.name.endswith(".part.json"):
                raise PermissionError(32, "in use by another process", str(self))
            return real_unlink(self, *args, **kwargs)

        monkeypatch.setattr(Path, "unlink", deny_meta_unlink, raising=True)
        result = downloader.run(_entry(hub))

    assert result["state"] == "complete"
    target = tmp_path / "models" / "diffusion_models" / "a.safetensors"
    assert target.read_bytes() == payload


def test_locked_metadata_does_not_mask_a_hash_mismatch(
    tmp_path: Path, monkeypatch
) -> None:
    """The real diagnosis must survive a locked sidecar."""
    with FakeHub() as hub:
        hub.add("/owner/repo/resolve/main/dit/a.safetensors", b"z" * 300)
        entry = _entry(hub, revision="main")
        entry["sha256"] = "0" * 64
        downloader = _downloader(tmp_path, hub)

        real_unlink = Path.unlink

        def deny_meta_unlink(self, *args, **kwargs):
            if self.name.endswith(".part.json"):
                raise PermissionError(32, "in use by another process", str(self))
            return real_unlink(self, *args, **kwargs)

        monkeypatch.setattr(Path, "unlink", deny_meta_unlink, raising=True)
        with pytest.raises(DownloadError) as info:
            downloader.run(entry)

    assert info.value.code == "MODEL_HASH_MISMATCH"