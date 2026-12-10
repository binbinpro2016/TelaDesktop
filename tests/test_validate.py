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
    # 长视频 now ships windowing defaults, so "no window" has to be asked for
    # explicitly (windowFrames 0). The rule still has to fire in that case.
    spec = _spec(
        {
            "mode": "long-video",
            "output": {"frames": 243},
            "memory": {"vramBudget": "auto", "windowFrames": 0, "windowOverlap": 0, "windowBlend": ""},
        }
    )
    assert "V25_LONG_VIDEO_VRAM" in _codes(validate_spec(spec))


def test_long_video_defaults_do_not_trip_the_window_warning() -> None:
    """The 30 s default is windowed out of the box, so it validates clean."""
    spec = prepare_spec({"mode": "long-video"})[0]
    assert spec["output"]["frames"] == 736
    assert "V25_LONG_VIDEO_VRAM" not in _codes(validate_spec(spec))


def _long_video(prompt: str, frames: int = 600) -> dict:
    return _spec(
        {
            "mode": "long-video",
            "output": {"frames": frames},
            "memory": {"windowFrames": 141, "windowOverlap": 39, "windowBlend": "warmup:4:5"},
            "prompt": {"text": prompt},
        }
    )


def test_window_prompt_beats_must_match_window_count() -> None:
    """One beat across N windows makes every window re-render the whole prompt.

    That is the reported "大量重复画面" failure: tela feeds the entire prompt to
    each window and stays silent about it, so the workbench has to warn.
    """
    beats = ["beat %d" % index for index in range(1, 7)]
    six = _long_video(" || ".join(beats))
    assert "V28_WINDOW_PROMPT_BEATS" not in _codes(validate_spec(six))

    single = _long_video("a girl sits at a desk and the camera pushes in")
    issue = _issue(validate_spec(single), "V28_WINDOW_PROMPT_BEATS")
    assert issue["level"] == "warn"
    assert "6 个窗口" in issue["message"]
    assert "重复" in issue["hint"]
    assert issue["field"] == "prompt.text"

    partial = _long_video(" || ".join(beats[:3]))
    assert "最后一段会重复" in _issue(validate_spec(partial), "V28_WINDOW_PROMPT_BEATS")["message"]

    extra = _long_video(" || ".join(beats + ["beat 7", "beat 8"]))
    assert "会被忽略" in _issue(validate_spec(extra), "V28_WINDOW_PROMPT_BEATS")["message"]


def test_window_prompt_beats_ignores_single_window_and_unseparated_text() -> None:
    # 141 frames fit one window: no beat split needed, no warning.
    single_window = _long_video("one beat", frames=141)
    assert "V28_WINDOW_PROMPT_BEATS" not in _codes(validate_spec(single_window))

    # tela only splits on a separator surrounded by whitespace; "a||b" stays one
    # beat, so the warning must still fire.
    tight = _long_video("a||b||c||d||e||f")
    assert "V28_WINDOW_PROMPT_BEATS" in _codes(validate_spec(tight))

    # Windowing off: nothing to compare against.
    off = _spec(
        {
            "mode": "long-video",
            "output": {"frames": 600},
            "memory": {"windowFrames": 0, "windowOverlap": 0},
            "prompt": {"text": "one beat"},
        }
    )
    assert "V28_WINDOW_PROMPT_BEATS" not in _codes(validate_spec(off))


def test_window_count_matches_the_engine_plan() -> None:
    """Pinned against tela 0.5.18's own `context_window ... windows=N` output."""
    from app.validate import _window_count

    assert _window_count(600, 141, 39) == 6
    assert _window_count(311, 141, 39) == 3
    assert _window_count(209, 141, 39) == 2
    assert _window_count(141, 141, 39) == 1
    assert _window_count(100, 141, 39) == 1
    assert _window_count(600, 0, 39) == 1


def test_window_plan_describes_what_the_editor_needs() -> None:
    """The per-window prompt editor is driven entirely by this payload."""
    from app.validate import window_plan

    spec = _long_video("a || b || c")
    plan = window_plan(spec)
    assert plan == {
        "windows": 6,
        "windowFrames": 141,
        "overlap": 39,
        "stepFrames": 102,
        "frames": 600,
        "beats": 3,
    }

    # Overlap is clamped below the window so the step can never be <= 0.
    odd = _spec(
        {
            "mode": "long-video",
            "output": {"frames": 600},
            "memory": {"windowFrames": 141, "windowOverlap": 500},
        }
    )
    assert window_plan(odd)["overlap"] == 140
    assert window_plan(odd)["stepFrames"] == 1

    # No windowing => no plan.
    assert window_plan(prepare_spec({"mode": "t2v"})[0]) is None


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
    # An unknown flag can come from any control, so there is nothing to point at.
    assert all(issue.get("field") != "engine.version" for issue in issues)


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
    # No ``field``: there is no GPU control in the workbench, and pointing at
    # ``engine.version`` sent "定位字段" to a nonexistent selector.
    assert "field" not in issue
    assert issue["fix"]["route"] == "#/settings/diagnostics"


def test_driver_cuda_below_12_8_blocks() -> None:
    hardware = {"gpu": {"present": True, "smArch": "sm_89"}, "driverCudaCeiling": "12.6"}
    issue = _issue(
        validate_spec(_spec({"mode": "t2v"}), ValidationContext(hardware=hardware)),
        "V02_DRIVER_CUDA",
    )
    assert issue["level"] == "block"
    assert "12.6" in issue["message"]
    # Same ghost selector as V01: the driver has no workbench control either.
    assert "field" not in issue
    assert issue["fix"]["value"].startswith("https://www.nvidia.com/")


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


def _two_roots(tmp_path: Path, *, primary_vae: bool = False) -> list:
    primary = tmp_path / "primary"
    borrowed = tmp_path / "borrowed"
    (primary / "diffusion_models").mkdir(parents=True)
    (primary / "diffusion_models" / "dit.safetensors").write_bytes(b"x" * 16)
    (primary / "text_encoders").mkdir()
    (primary / "text_encoders" / "te.safetensors").write_bytes(b"x" * 16)
    if primary_vae:
        (primary / "vae").mkdir()
        (primary / "vae" / "v.safetensors").write_bytes(b"x" * 16)
    (borrowed / "vae").mkdir(parents=True)
    (borrowed / "vae" / "v.safetensors").write_bytes(b"x" * 16)
    return [primary, borrowed]


def test_vae_only_in_secondary_root_blocks(tmp_path: Path) -> None:
    spec = _spec({"mode": "t2v", "model": {"checkpoint": "dit.safetensors"}})
    issues = validate_spec(spec, ValidationContext(models=scan_models(_two_roots(tmp_path))))
    issue = _issue(issues, "V22_MODEL_ROOT_SCOPE")
    assert issue["level"] == "block"
    assert "VAE" in issue["message"]


def test_vae_in_primary_root_passes(tmp_path: Path) -> None:
    spec = _spec({"mode": "t2v", "model": {"checkpoint": "dit.safetensors"}})
    catalog = scan_models(_two_roots(tmp_path, primary_vae=True))
    assert "V22_MODEL_ROOT_SCOPE" not in _codes(validate_spec(spec, ValidationContext(models=catalog)))


def test_single_root_never_reports_root_scope(tmp_path: Path) -> None:
    root = tmp_path / "only"
    (root / "diffusion_models").mkdir(parents=True)
    (root / "diffusion_models" / "dit.safetensors").write_bytes(b"x" * 16)
    spec = _spec({"mode": "t2v", "model": {"checkpoint": "dit.safetensors"}})
    catalog = scan_models(root)
    assert "V22_MODEL_ROOT_SCOPE" not in _codes(validate_spec(spec, ValidationContext(models=catalog)))


def test_nested_checkpoint_blocks_as_unresolvable(tmp_path: Path) -> None:
    root = tmp_path / "root"
    (root / "diffusion_models" / "minimax").mkdir(parents=True)
    (root / "diffusion_models" / "minimax" / "dit.safetensors").write_bytes(b"x" * 16)
    spec = _spec({"mode": "t2v", "model": {"checkpoint": "dit.safetensors"}})
    issue = _issue(
        validate_spec(spec, ValidationContext(models=scan_models(root))),
        "V22_MODEL_UNRESOLVABLE",
    )
    assert issue["level"] == "block"
    assert issue["field"] == "model.checkpoint"


def _doctor(tmp_path: Path, root: Path, **overrides) -> dict:
    """Mirror ``EngineManager.doctor()["models"]`` (camelCase, post-mapping)."""
    data = {
        "dir": str(root),
        "checkpoints": [{"name": "dit.safetensors"}],
        "textEncoder": True,
        "videoVaeEnc": True,
        "videoVaeDec": True,
        "imageVae": "",
        "audioVae": True,
    }
    data.update(overrides)
    return data


def test_wrong_vae_filename_is_reported_as_name_mismatch(tmp_path: Path) -> None:
    """A root whose vae/ holds a differently named file must not pass.

    This is the reported failure mode: the catalog sees a VAE, the engine opens
    a hardcoded filename and dies ~20 s into weight loading.
    """
    root = tmp_path / "root"
    (root / "diffusion_models").mkdir(parents=True)
    (root / "diffusion_models" / "dit.safetensors").write_bytes(b"x" * 16)
    (root / "vae").mkdir()
    (root / "vae" / "minimax_h3_video_vae_fp16.safetensors").write_bytes(b"x" * 16)
    spec = _spec({"mode": "t2v", "model": {"checkpoint": "dit.safetensors"}})
    catalog = scan_models(root)
    issue = _issue(
        validate_spec(
            spec,
            ValidationContext(
                models=catalog,
                doctor_models=_doctor(tmp_path, root, videoVaeDec=False),
            ),
        ),
        "V22_MODEL_NAME_MISMATCH",
    )
    assert issue["level"] == "block"
    assert issue["field"] == "model.checkpoint"
    # The hint must name the video VAE, not some other role's file.
    assert "minimax_h3_video_vae_int8_convrot.safetensors" in issue["hint"]


def test_correct_files_never_block_even_when_doctor_disagrees(tmp_path: Path) -> None:
    """Reported bug: adding a ComfyUI root made rule 22 block a complete setup.

    ``tela doctor`` can disagree (stale cache, or an env-driven root it resolves
    differently), but when the engine's exact filenames are present in the right
    place the render works — verified against the real engine — so validation
    must not block. Both roles are checked because the report hit both.
    """
    root = tmp_path / "root"
    (root / "diffusion_models").mkdir(parents=True)
    (root / "diffusion_models" / "dit.safetensors").write_bytes(b"x" * 16)
    (root / "text_encoders").mkdir()
    (root / "text_encoders" / "qwen3vl_32b_minimax_h3_int8_convrot.safetensors").write_bytes(b"x" * 16)
    (root / "vae").mkdir()
    (root / "vae" / "minimax_h3_video_vae_int8_convrot.safetensors").write_bytes(b"x" * 16)
    spec = _spec({"mode": "t2v", "model": {"checkpoint": "dit.safetensors"}})
    codes = _codes(
        validate_spec(
            spec,
            ValidationContext(
                models=scan_models(root),
                # Doctor wrongly says both roles are missing.
                doctor_models=_doctor(tmp_path, root, textEncoder=False, videoVaeDec=False),
            ),
        )
    )
    assert "V22_MODEL_NAME_MISMATCH" not in codes
    assert "V22_MODEL_ROOT_SCOPE" not in codes


def test_text_encoder_in_subdirectory_is_not_reported_as_vae_problem(tmp_path: Path) -> None:
    """The engine never recurses, but the catalog does (rglob).

    Reported symptom: with both roots configured, the text encoder sat one
    level down while doctor said it was missing — and the hint told the user to
    fix a *video VAE* filename, which is a different role entirely.
    """
    root = tmp_path / "root"
    (root / "diffusion_models").mkdir(parents=True)
    (root / "diffusion_models" / "dit.safetensors").write_bytes(b"x" * 16)
    (root / "text_encoders" / "sub").mkdir(parents=True)
    (root / "text_encoders" / "sub" / "te.safetensors").write_bytes(b"x" * 16)
    (root / "vae").mkdir()
    (root / "vae" / "v.safetensors").write_bytes(b"x" * 16)
    spec = _spec({"mode": "t2v", "model": {"checkpoint": "dit.safetensors"}})
    issue = _issue(
        validate_spec(
            spec,
            ValidationContext(
                models=scan_models(root),
                doctor_models=_doctor(tmp_path, root, textEncoder=False),
            ),
        ),
        "V22_MODEL_NAME_MISMATCH",
    )
    assert "文本编码器" in issue["message"]
    assert "查找规则" in issue["message"]
    # The hint must point at the role's own directory, never a VAE filename.
    assert "text_encoders" in issue["hint"]
    assert "minimax_h3_video_vae_int8_convrot.safetensors" not in issue["hint"]


def test_matching_vae_filename_passes(tmp_path: Path) -> None:
    root = tmp_path / "root"
    (root / "diffusion_models").mkdir(parents=True)
    (root / "diffusion_models" / "dit.safetensors").write_bytes(b"x" * 16)
    (root / "vae").mkdir()
    (root / "vae" / "minimax_h3_video_vae_int8_convrot.safetensors").write_bytes(b"x" * 16)
    spec = _spec({"mode": "t2v", "model": {"checkpoint": "dit.safetensors"}})
    codes = _codes(
        validate_spec(
            spec,
            ValidationContext(
                models=scan_models(root),
                doctor_models=_doctor(tmp_path, root),
            ),
        )
    )
    assert "V22_MODEL_NAME_MISMATCH" not in codes


def test_doctor_describing_another_root_is_ignored(tmp_path: Path) -> None:
    """M2-I: doctor may resolve a different tree; never let it block our root."""
    root = tmp_path / "root"
    (root / "diffusion_models").mkdir(parents=True)
    (root / "diffusion_models" / "dit.safetensors").write_bytes(b"x" * 16)
    (root / "vae").mkdir()
    (root / "vae" / "some_vae.safetensors").write_bytes(b"x" * 16)
    spec = _spec({"mode": "t2v", "model": {"checkpoint": "dit.safetensors"}})
    codes = _codes(
        validate_spec(
            spec,
            ValidationContext(
                models=scan_models(root),
                doctor_models=_doctor(tmp_path, tmp_path / "elsewhere", videoVaeDec=False),
            ),
        )
    )
    assert "V22_MODEL_NAME_MISMATCH" not in codes


def test_absent_doctor_skips_name_check(tmp_path: Path) -> None:
    root = tmp_path / "root"
    (root / "diffusion_models").mkdir(parents=True)
    (root / "diffusion_models" / "dit.safetensors").write_bytes(b"x" * 16)
    (root / "vae").mkdir()
    (root / "vae" / "whatever.safetensors").write_bytes(b"x" * 16)
    spec = _spec({"mode": "t2v", "model": {"checkpoint": "dit.safetensors"}})
    codes = _codes(validate_spec(spec, ValidationContext(models=scan_models(root))))
    assert "V22_MODEL_NAME_MISMATCH" not in codes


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
    # The serve warning has no workbench field; the route is the actionable bit.
    assert "field" not in issue
    assert issue["fix"]["route"] == "#/soon/serve"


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


def test_invalid_name_template_blocks(tmp_path: Path) -> None:
    spec = _spec({"mode": "i2v", "output": {"dir": str(tmp_path), "nameTemplate": "../escape"}})
    issues = validate_spec(spec)
    found = [issue for issue in issues if issue["code"] == "V29_OUTPUT_NAME_INVALID"]
    assert found, [issue["code"] for issue in issues]
    assert found[0]["level"] == "block"
    assert found[0]["field"] == "output.nameTemplate"


def test_safe_name_template_is_accepted(tmp_path: Path) -> None:
    spec = _spec(
        {
            "mode": "i2v",
            "output": {"dir": str(tmp_path), "nameTemplate": "{mode}_{seed}_s{steps}"},
        }
    )
    issues = validate_spec(spec)
    assert not [issue for issue in issues if issue["code"] == "V29_OUTPUT_NAME_INVALID"]
