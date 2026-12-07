from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from app.models import scan_models
from app.spec import prepare_spec
from app.validate import ValidationContext, summarize, validate_spec


def _spec(raw: dict) -> dict:
    spec, _issues = prepare_spec(raw)
    return spec


def _codes(issues: list[dict]) -> set[str]:
    return {issue["code"] for issue in issues}


def _issue(issues: list[dict], code: str) -> dict:
    return next(issue for issue in issues if issue["code"] == code)


def test_first_and_last_frame_conflict_with_refs() -> None:
    spec = _spec(
        {
            "mode": "fl2va-keyframes",
            "firstFrame": "a.png",
            "refs": [{"kind": "image", "path": "b.png"}],
        }
    )
    issues = validate_spec(spec)
    assert "V06_FIRSTLAST_REF_CONFLICT" in _codes(issues)
    assert any(issue["level"] == "block" for issue in issues)


def test_first_frame_requires_five_frames() -> None:
    spec = _spec({"mode": "i2v", "firstFrame": "a.png", "output": {"frames": 1}})
    assert "V07_FIRSTLAST_MIN_FRAMES" in _codes(validate_spec(spec))


def test_negative_prompt_warns_when_cfg_is_one() -> None:
    spec = _spec(
        {
            "mode": "ref2va-swap",
            "sampling": {"cfg": 1.0},
            "prompt": {"text": "hi", "negative": "blur"},
        }
    )
    issues = validate_spec(spec)
    issue = next(item for item in issues if item["code"] == "V12_NEG_CFG")
    assert issue["level"] == "warn"
    assert issue["fix"]["kind"] == "clear"


def test_int4_lora_without_branch_blocks() -> None:
    spec = _spec(
        {
            "mode": "ref2va-swap",
            "model": {
                "checkpoint": "h3_int4.safetensors",
                "loras": [{"path": "swap.safetensors"}],
            },
        }
    )
    spec["model"]["loras"][0].pop("mode", None)
    assert "V13_LORA_BRANCH" in _codes(validate_spec(spec))


def test_lcm_without_lora_warns() -> None:
    spec = _spec(
        {
            "mode": "ref2va-swap",
            "sampling": {"sampler": "lcm", "steps": 6},
            "model": {"checkpoint": "x.safetensors"},
        }
    )
    assert "V14_LCM_NO_LORA" in _codes(validate_spec(spec))


def test_blackwell_rejects_w4a4() -> None:
    hardware = {"gpu": {"present": True, "smArch": "sm_120"}, "driverCudaCeiling": "13.5"}
    spec = _spec({"mode": "ref2va-swap", "quant": {"dit": "w4a4"}})
    issues = validate_spec(spec, ValidationContext(hardware=hardware))
    assert "V15_BLACKWELL_QUANT" in _codes(issues)


def test_non_blackwell_rejects_nvfp4() -> None:
    hardware = {"gpu": {"present": True, "smArch": "sm_89"}, "driverCudaCeiling": "13.5"}
    spec = _spec({"mode": "ref2va-swap", "quant": {"dit": "nvfp4"}})
    assert "V16_NVFP4_NON_BLACKWELL" in _codes(validate_spec(spec, ValidationContext(hardware=hardware)))


def test_shift_format_is_validated() -> None:
    spec = _spec({"mode": "ref2va-swap", "sampling": {"shift": "12-3"}})
    assert "V18_SHIFT_FORMAT" in _codes(validate_spec(spec))


def test_picture_reference_out_of_range_blocks() -> None:
    spec = _spec(
        {
            "mode": "ref2va-swap",
            "refs": [{"kind": "image", "path": "a.png"}],
            "prompt": {"text": "<Picture 2> walks in"},
        }
    )
    assert "V19_PICTURE_RANGE" in _codes(validate_spec(spec))


def test_ref2va_short_prompt_warns() -> None:
    spec = _spec({"mode": "ref2va-swap", "prompt": {"text": "a woman"}})
    assert "V20_PROMPT_SECTIONS" in _codes(validate_spec(spec))


def test_dialogue_without_tags_warns() -> None:
    spec = _spec(
        {
            "mode": "ref2va-swap",
            "audio": {"mode": "generate"},
            "prompt": {"text": "她开口说道 hello"},
        }
    )
    assert "V21_DIALOGUE_TAGS" in _codes(validate_spec(spec))


def test_window_overlap_blocks() -> None:
    spec = _spec(
        {
            "mode": "long-video",
            "memory": {"windowFrames": 141, "windowOverlap": 141},
        }
    )
    assert "V24_WINDOW_OVERLAP" in _codes(validate_spec(spec))


def test_long_video_without_window_warns() -> None:
    spec = _spec(
        {
            "mode": "long-video",
            "output": {"frames": 243},
            "memory": {"vramBudget": "auto"},
        }
    )
    assert "V25_LONG_VIDEO_VRAM" in _codes(validate_spec(spec))


def test_output_dir_is_created_and_writable(tmp_path: Path) -> None:
    spec = _spec(
        {
            "mode": "image-16mp",
            "output": {"dir": str(tmp_path / "out"), "name": "a.png"},
        }
    )
    issues = validate_spec(spec, ValidationContext(output_dir=tmp_path / "out"))
    assert "V23_OUTPUT_DIR" not in _codes(issues)
    assert (tmp_path / "out").is_dir()


def test_unknown_flag_blocks_when_capabilities_are_known() -> None:
    spec = _spec(
        {
            "mode": "ref2va-swap",
            "model": {"checkpoint": "x.safetensors"},
            "sampling": {"shift": "12/3"},
        }
    )
    capabilities = {"flags": ["--prompt", "--shift", "--frames"]}
    issues = validate_spec(spec, ValidationContext(capabilities=capabilities))
    assert "V27_FLAG_UNSUPPORTED" in _codes(issues)


def test_summarize_counts_levels() -> None:
    summary = summarize(
        [
            {"level": "block"},
            {"level": "warn"},
            {"level": "warn"},
            {"level": "info"},
        ]
    )
    assert summary == {"block": 1, "warn": 2, "info": 1, "ok": False, "total": 4}


@pytest.mark.parametrize(
    "hardware",
    [
        {"gpu": {"present": False}},
        {"gpu": {"present": True, "smArch": "sm_75"}},
    ],
)
def test_unsupported_gpu_arch_blocks(hardware: dict) -> None:
    issue = _issue(
        validate_spec(_spec({"mode": "t2v"}), ValidationContext(hardware=hardware)),
        "V01_GPU_ARCH",
    )
    assert issue["level"] == "block"
    assert issue["field"] == "engine.version"


def test_driver_cuda_below_12_8_blocks() -> None:
    hardware = {"gpu": {"present": True, "smArch": "sm_89"}, "driverCudaCeiling": "12.6"}
    issue = _issue(
        validate_spec(_spec({"mode": "t2v"}), ValidationContext(hardware=hardware)),
        "V02_DRIVER_CUDA",
    )
    assert issue["level"] == "block"
    assert "12.6" in issue["message"]


@pytest.mark.parametrize("ceiling", ["12.8", "13.5"])
def test_supported_driver_cuda_ceilings_do_not_block(ceiling: str) -> None:
    hardware = {"gpu": {"present": True, "smArch": "sm_89"}, "driverCudaCeiling": ceiling}
    codes = _codes(validate_spec(_spec({"mode": "t2v"}), ValidationContext(hardware=hardware)))
    assert "V01_GPU_ARCH" not in codes
    assert "V02_DRIVER_CUDA" not in codes


def test_unprepared_off_grid_frames_blocks() -> None:
    issue = _issue(
        validate_spec({"mode": "t2v", "output": {"frames": 80}}),
        "V03_FRAMES_GRID",
    )
    assert issue["level"] == "block"
    assert issue["field"] == "output.frames"
    assert issue["fix"]["value"] == 73


def test_prepared_off_grid_frames_is_info_only() -> None:
    spec, prepare_issues = prepare_spec({"mode": "t2v", "output": {"frames": 80}})
    assert any(
        issue["code"] == "V03_FRAMES_GRID" and issue["level"] == "info"
        for issue in prepare_issues
    )
    assert spec["output"]["frames"] == 73
    assert "V03_FRAMES_GRID" not in _codes(validate_spec(spec))


def test_unprepared_dimensions_block_with_tie_up_fix() -> None:
    spec = _spec({"mode": "ref2va-swap"})
    spec["output"]["width"] = 1296
    spec["output"]["height"] = 1000
    issues = validate_spec(spec)
    width_issue = next(
        issue
        for issue in issues
        if issue["code"] == "V04_DIM_MULTIPLE" and issue["field"] == "output.width"
    )
    height_issue = next(
        issue
        for issue in issues
        if issue["code"] == "V04_DIM_MULTIPLE" and issue["field"] == "output.height"
    )
    assert width_issue["level"] == "block"
    assert width_issue["fix"]["value"] == 1312
    assert height_issue["fix"]["value"] == 992


@pytest.mark.parametrize(
    "raw",
    [
        {"mode": "t2v", "output": {"name": "a.png", "frames": 73}},
        {"mode": "i2v", "output": {"name": "a.mp4", "frames": 1}},
    ],
)
def test_output_kind_mismatch_warns(raw: dict) -> None:
    issue = _issue(validate_spec(_spec(raw)), "V05_OUTPUT_KIND")
    assert issue["level"] == "warn"
    assert issue["field"] == "output.name"


def test_mask_without_canvas_blocks() -> None:
    issue = _issue(
        validate_spec(_spec({"mode": "inpaint", "inpaint": {"mask": "mask.png"}})),
        "V08_MASK_WITHOUT_CANVAS",
    )
    assert issue["level"] == "block"
    assert issue["field"] == "inpaint.canvas"


def test_facefix_without_canvas_or_mask_blocks() -> None:
    issue = _issue(
        validate_spec(_spec({"mode": "inpaint", "inpaint": {"facefix": True}})),
        "V09_FACEFIX_REQUIRES_CANVAS_MASK",
    )
    assert issue["level"] == "block"
    assert issue["field"] == "inpaint.facefix"


def test_denoise_without_canvas_blocks() -> None:
    issue = _issue(
        validate_spec(_spec({"mode": "inpaint", "inpaint": {"denoise": 0.5}})),
        "V10_DENOISE_WITHOUT_CANVAS",
    )
    assert issue["level"] == "block"
    assert issue["field"] == "inpaint.denoise"
    assert issue["fix"]["value"] == 1.0


def test_pins_with_keyframes_blocks() -> None:
    issue = _issue(
        validate_spec(
            _spec(
                {
                    "mode": "viggle-remake",
                    "firstFrame": "a.png",
                    "viggle": {"pins": "1"},
                }
            )
        ),
        "V11_PINS_FIRSTLAST",
    )
    assert issue["level"] == "block"
    assert issue["field"] == "viggle.pins"


def test_low_vram_budget_without_int4_warns() -> None:
    spec = _spec(
        {
            "mode": "ref2va-swap",
            "quant": {"dit": "bf16"},
            "memory": {"vramBudget": "6gb"},
        }
    )
    issue = _issue(validate_spec(spec), "V17_LOW_VRAM_INT4")
    assert issue["level"] == "warn"
    assert issue["field"] == "quant.dit"


def test_low_vram_budget_with_w4a8_is_quiet() -> None:
    spec = _spec(
        {
            "mode": "ref2va-swap",
            "quant": {"dit": "w4a8"},
            "memory": {"vramBudget": "8gb"},
        }
    )
    assert "V17_LOW_VRAM_INT4" not in _codes(validate_spec(spec))


def test_missing_models_block_with_field(tmp_path: Path) -> None:
    spec = _spec(
        {
            "mode": "ref2va-swap",
            "model": {"checkpoint": "missing.safetensors"},
        }
    )
    issue = _issue(
        validate_spec(spec, ValidationContext(models=scan_models(tmp_path))),
        "V22_MODEL_MISSING",
    )
    assert issue["level"] == "block"
    assert issue["field"] == "model.checkpoint"


def test_unknown_model_catalog_skips_v22() -> None:
    spec = _spec(
        {
            "mode": "ref2va-swap",
            "model": {"checkpoint": "missing.safetensors"},
        }
    )
    assert "V22_MODEL_MISSING" not in _codes(validate_spec(spec))


@pytest.mark.parametrize("mode", ["refmod", "quantize"])
def test_non_render_modes_do_not_require_checkpoint(mode: str, tmp_path: Path) -> None:
    spec = _spec({"mode": mode})
    issues = validate_spec(spec, ValidationContext(models=scan_models(tmp_path)))
    assert "V22_MODEL_MISSING" not in _codes(issues)


def test_serve_running_warns() -> None:
    issue = _issue(
        validate_spec(_spec({"mode": "t2v"}), ValidationContext(serve_running=True)),
        "V26_SERVE_RUNNING",
    )
    assert issue["level"] == "warn"
    assert issue["field"] == "engine.version"


def test_unwritable_output_dir_blocks(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    spec = _spec(
        {
            "mode": "image-16mp",
            "output": {"dir": str(blocker / "out"), "name": "a.png"},
        }
    )
    issue = _issue(validate_spec(spec), "V23_OUTPUT_DIR")
    assert issue["level"] == "block"


def test_low_disk_space_warns(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    usage = shutil.disk_usage(tmp_path)._replace(free=1024**3)
    monkeypatch.setattr("app.validate.shutil.disk_usage", lambda _path: usage)
    spec = _spec(
        {
            "mode": "image-16mp",
            "output": {"dir": str(tmp_path / "out"), "name": "a.png"},
        }
    )
    issue = _issue(validate_spec(spec), "V23_OUTPUT_DIR")
    assert issue["level"] == "warn"
