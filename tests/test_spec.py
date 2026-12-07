from __future__ import annotations

import pytest

from app.spec import (
    SpecError,
    default_spec,
    normalize_spec,
    prepare_spec,
    snap_dimension,
    snap_frames,
)


def test_snap_frames_keeps_valid_grid() -> None:
    assert snap_frames(1) == 1
    assert snap_frames(5) == 5
    assert snap_frames(73) == 73
    assert snap_frames(124) == 124


def test_snap_frames_moves_to_nearest_grid() -> None:
    assert snap_frames(0) == 1
    assert snap_frames(2) == 5
    assert snap_frames(72) == 73
    assert snap_frames(80) == 73
    assert snap_frames(82) == 90


def test_snap_dimension_rounds_to_32() -> None:
    assert snap_dimension(1280) == 1280
    assert snap_dimension(1281) == 1280
    assert snap_dimension(1296) == 1312
    assert snap_dimension(1) == 32


def test_default_spec_is_independent_copy() -> None:
    first = default_spec("ref2va-swap")
    second = default_spec("ref2va-swap")
    first["refs"].append({"id": "r1", "kind": "image", "path": "a.png"})
    assert second["refs"] == []


def test_unknown_mode_is_rejected() -> None:
    with pytest.raises(SpecError) as excinfo:
        default_spec("nope")
    assert excinfo.value.code == "SPEC_MODE_INVALID"


def test_prepare_infers_kind_and_assigns_ids() -> None:
    spec, _issues = prepare_spec(
        {
            "mode": "ref2va-swap",
            "refs": [
                {"path": "D:/assets/a.png"},
                {"path": "D:/assets/b.mp4"},
                {"path": "D:/assets/c.wav"},
            ],
        }
    )
    assert [ref["kind"] for ref in spec["refs"]] == ["image", "video", "audio"]
    assert [ref["id"] for ref in spec["refs"]] == ["r1", "r2", "r3"]


def test_prepare_snaps_frames_and_reports_info() -> None:
    spec, issues = prepare_spec({"mode": "i2v", "output": {"frames": 72}})
    assert spec["output"]["frames"] == 73
    codes = [issue["code"] for issue in issues]
    assert "V03_FRAMES_GRID" in codes
    assert all(issue["level"] == "info" for issue in issues if issue["code"] == "V03_FRAMES_GRID")


def test_prepare_snaps_explicit_dimensions() -> None:
    spec, issues = prepare_spec(
        {"mode": "i2v", "output": {"width": 1001, "height": 777}}
    )
    assert spec["output"]["width"] == 992
    assert spec["output"]["height"] == 768
    assert "size" not in spec["output"]
    assert "V04_DIM_MULTIPLE" in [issue["code"] for issue in issues]


def test_prepare_auto_branches_int4_lora() -> None:
    spec, issues = prepare_spec(
        {
            "mode": "ref2va-swap",
            "model": {
                "checkpoint": "minimax_h3_ref2va_int4.safetensors",
                "loras": [{"path": "swap.safetensors", "strength": 0.9}],
            },
        }
    )
    assert spec["model"]["loras"][0]["mode"] == "branch"
    assert "V13_LORA_BRANCH" in [issue["code"] for issue in issues]


def test_prepare_normalizes_audio_string() -> None:
    spec, _issues = prepare_spec({"mode": "ref2va-swap", "audio": "forced"})
    assert spec["audio"] == {"mode": "forced", "path": ""}


def test_normalize_spec_matches_prepare() -> None:
    raw = {"mode": "image-16mp", "output": {"frames": 9}}
    assert normalize_spec(raw)["output"]["frames"] == 1
