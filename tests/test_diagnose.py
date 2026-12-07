from __future__ import annotations

from app.diagnose import diagnose


def test_oom_is_detected() -> None:
    result = diagnose(1, "CUDA out of memory. Tried to allocate 2.00 GiB")
    assert result["code"] == "JOB_OOM"
    assert "显存" in result["message"]
    assert result["hint"]


def test_missing_model() -> None:
    result = diagnose(2, "checkpoint not found: h3-image-int4.safetensors")
    assert result["code"] == "JOB_MODEL_MISSING"


def test_unsupported_gpu() -> None:
    result = diagnose(3, "GPU compute capability 7.5 is not supported")
    assert result["code"] == "JOB_GPU_UNSUPPORTED"


def test_old_driver() -> None:
    result = diagnose(4, "CUDA driver version is insufficient for CUDA runtime version")
    assert result["code"] == "JOB_DRIVER_OLD"


def test_ffmpeg_missing() -> None:
    result = diagnose(5, "ffmpeg not found in PATH")
    assert result["code"] == "JOB_FFMPEG_MISSING"


def test_corrupt_weights() -> None:
    result = diagnose(6, "safetensors: invalid header length")
    assert result["code"] == "JOB_WEIGHTS_CORRUPT"


def test_bad_argument() -> None:
    result = diagnose(2, "error: unexpected argument '--bogus' found")
    assert result["code"] == "JOB_BAD_ARGUMENT"


def test_permission_denied() -> None:
    result = diagnose(1, "PermissionError: [WinError 5] Access is denied")
    assert result["code"] == "JOB_PERMISSION"


def test_disk_full() -> None:
    result = diagnose(1, "OSError: [Errno 28] No space left on device")
    assert result["code"] == "JOB_DISK_FULL"


def test_unknown_falls_back_with_exit_code() -> None:
    result = diagnose(9, "weird failure")
    assert result["code"] == "JOB_FAILED"
    assert "9" in result["message"]
    assert result["detail"].endswith("weird failure")


def test_cancelled_exit_code() -> None:
    assert diagnose(130, "")["code"] == "JOB_CANCELLED"


def test_cancelled_windows_exit_code() -> None:
    assert diagnose(3221225786, "")["code"] == "JOB_CANCELLED"


def test_empty_log_has_empty_detail() -> None:
    result = diagnose(1, "")
    assert result["detail"] == ""


def test_detail_is_truncated() -> None:
    result = diagnose(9, "x" * 8000)
    assert len(result["detail"]) <= 4000


def test_engine_missing_helper() -> None:
    from app.diagnose import engine_missing

    result = engine_missing()
    assert result["code"] == "JOB_ENGINE_MISSING"
    assert result["hint"]
