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


def test_missing_file_is_not_reported_as_corrupt() -> None:
    # Regression: every "…not found: x.safetensors" path ends with the literal
    # "safetensors", which used to match the corruption rule and produced a
    # bogus 权重损坏 report for plain missing-file failures.
    result = diagnose(
        1,
        "tela: video VAE decoder not found: "
        "E:\\Workspace\\ComfyUI\\models\\vae\\minimax_h3_video_vae_int8_convrot.safetensors",
    )
    assert result["code"] == "JOB_VAE_MISSING"
    assert "损坏" not in result["message"]


def test_missing_vae_decoder_is_reported_as_missing() -> None:
    result = diagnose(
        1, "tela: video VAE decoder not found: C:\\m\\vae\\minimax_h3_video_vae_int8_convrot.safetensors"
    )
    assert result["code"] == "JOB_VAE_MISSING"
    assert result["hint"]


def test_missing_text_encoder_is_reported_as_missing() -> None:
    result = diagnose(
        1, "tela: text encoder not found: C:\\m\\text_encoders\\qwen3vl_32b_minimax_h3_int8_convrot.safetensors"
    )
    assert result["code"] == "JOB_TEXT_ENCODER_MISSING"


def test_missing_lora_is_reported_as_missing() -> None:
    result = diagnose(1, "tela: LoRA not found: C:\\m\\loras\\missing_lora.safetensors")
    assert result["code"] == "JOB_MODEL_MISSING"
    assert "损坏" not in result["message"]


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
