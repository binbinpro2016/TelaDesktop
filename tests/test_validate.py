from __future__ import annotations

from pathlib import Path

from app.spec import prepare_spec
from app.validate import ValidationContext, summarize, validate_spec


def _spec(raw: dict) -> dict:
    spec, _issues = prepare_spec(raw)
    return spec


def _codes(issues: list[dict]) -> set[str]:
    return {issue["code"] for issue in issues}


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
