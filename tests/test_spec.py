from __future__ import annotations

import pytest

from app.spec import (
    MODE_IDS,
    MODE_META,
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


def test_mode_meta_covers_every_mode() -> None:
    assert set(MODE_IDS) <= set(MODE_META)


def test_default_spec_image_4_8mp_uses_mid_resolution() -> None:
    spec = default_spec("image-4-8mp")
    width, height = (int(part) for part in spec["output"]["size"].split("x"))
    megapixels = width * height / 1_000_000
    assert 4 <= megapixels <= 8
    assert width % 32 == 0
    assert height % 32 == 0


# C1: malformed but JSON-valid input must never raise.


def test_prepare_survives_non_collection_refs() -> None:
    spec, _issues = prepare_spec({"mode": "ref2va-swap", "refs": 5})
    assert spec["refs"] == []


def test_prepare_survives_non_collection_loras() -> None:
    spec, _issues = prepare_spec({"mode": "ref2va-swap", "model": {"loras": 5}})
    assert spec["model"]["loras"] == []


def test_prepare_survives_non_collection_refmods() -> None:
    spec, _issues = prepare_spec({"mode": "ref2va-swap", "refmods": 5})
    assert spec["refmods"] == []


def test_prepare_survives_non_list_storyboard_shots() -> None:
    spec, _issues = prepare_spec({"mode": "storyboard", "storyboard": {"shots": 5}})
    assert spec["storyboard"]["shots"] == []


def test_prepare_survives_infinite_frames() -> None:
    spec, _issues = prepare_spec({"mode": "i2v", "output": {"frames": float("inf")}})
    assert spec["output"]["frames"] == 73


def test_prepare_survives_infinite_width() -> None:
    spec, _issues = prepare_spec({"mode": "i2v", "output": {"width": float("inf")}})
    assert "width" not in spec["output"]
    assert spec["output"]["size"] == "0.92mp"


def test_prepare_survives_infinite_seed() -> None:
    spec, _issues = prepare_spec({"mode": "i2v", "output": {"seed": float("inf")}})
    assert spec["output"]["seed"] == -1


def test_prepare_survives_absurd_frames() -> None:
    spec, _issues = prepare_spec({"mode": "i2v", "output": {"frames": 10**5000}})
    assert 1 <= spec["output"]["frames"] <= 100_000


# I1: a single string/dict lora is one lora, other scalars are ignored.


def test_prepare_accepts_single_lora_string() -> None:
    spec, _issues = prepare_spec(
        {"mode": "ref2va-swap", "model": {"loras": "swap.safetensors"}}
    )
    assert spec["model"]["loras"] == [{"path": "swap.safetensors"}]


def test_prepare_accepts_single_lora_dict() -> None:
    spec, _issues = prepare_spec(
        {
            "mode": "ref2va-swap",
            "model": {"loras": {"path": "swap.safetensors", "strength": 0.5}},
        }
    )
    assert spec["model"]["loras"] == [{"path": "swap.safetensors", "strength": 0.5}]


def test_prepare_ignores_none_and_number_loras() -> None:
    for value in (None, 5):
        spec, _issues = prepare_spec({"mode": "ref2va-swap", "model": {"loras": value}})
        assert spec["model"]["loras"] == []


def test_prepare_wraps_single_ref_scalar() -> None:
    spec, _issues = prepare_spec({"mode": "ref2va-swap", "refs": "D:/assets/a.png"})
    assert [(ref["kind"], ref["id"]) for ref in spec["refs"]] == [("image", "r1")]


# I2: a partial width/height pair keeps the size expression.


def test_prepare_partial_width_keeps_size() -> None:
    spec, issues = prepare_spec({"mode": "i2v", "output": {"width": 1001}})
    assert "width" not in spec["output"]
    assert "height" not in spec["output"]
    assert spec["output"]["size"] == "0.92mp"
    matches = [issue for issue in issues if issue["code"] == "V04_DIM_MULTIPLE"]
    assert matches
    assert matches[0]["level"] in {"info", "warn"}


def test_prepare_partial_height_keeps_size() -> None:
    spec, issues = prepare_spec({"mode": "i2v", "output": {"height": 777}})
    assert "width" not in spec["output"]
    assert "height" not in spec["output"]
    assert spec["output"]["size"] == "0.92mp"
    assert "V04_DIM_MULTIPLE" in [issue["code"] for issue in issues]


# I3: invalid values fall back to the mode defaults.


def test_prepare_invalid_sampling_uses_mode_defaults() -> None:
    spec, _issues = prepare_spec(
        {"mode": "i2v", "sampling": {"steps": "abc", "sampler": None}}
    )
    assert spec["sampling"]["steps"] == 25
    assert spec["sampling"]["sampler"] == "euler"


def test_prepare_invalid_image_vae_uses_mode_default() -> None:
    spec, _issues = prepare_spec({"mode": "image-16mp", "model": {"imageVae": None}})
    assert spec["model"]["imageVae"] == "auto"


def test_prepare_invalid_sampling_steps_uses_image_mode_default() -> None:
    spec, _issues = prepare_spec({"mode": "image-16mp", "sampling": {"steps": "abc"}})
    assert spec["sampling"]["steps"] == 25


def test_prepare_non_dict_output_keeps_mode_defaults() -> None:
    spec, _issues = prepare_spec({"mode": "i2v", "output": "bad"})
    assert spec["output"]["size"] == "0.92mp"
    assert spec["output"]["frames"] == 73


def test_prepare_malformed_frames_uses_mode_default() -> None:
    spec, _issues = prepare_spec({"mode": "i2v", "output": {"frames": None}})
    assert spec["output"]["frames"] == 73


def test_prepare_invalid_audio_mode_uses_mode_default() -> None:
    spec, _issues = prepare_spec({"mode": "i2v", "audio": "banana"})
    assert spec["audio"]["mode"] == "generate"


def test_prepare_normalizes_audio_mode_whitespace_and_case() -> None:
    spec, _issues = prepare_spec({"mode": "i2v", "audio": " Forced "})
    assert spec["audio"] == {"mode": "forced", "path": ""}
