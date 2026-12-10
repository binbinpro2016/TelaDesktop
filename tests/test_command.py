from __future__ import annotations

from app.command import (
    build_args,
    format_command_line,
    format_lora,
    format_mask,
    format_refmod,
    preview_command,
)
from app.spec import prepare_spec


def test_ref2va_golden_argv() -> None:
    spec, _ = prepare_spec(
        {
            "mode": "ref2va-swap",
            "model": {
                "checkpoint": "minimax_h3_ref2va_int4.safetensors",
                "loras": [{"path": "swap.safetensors", "strength": 0.9, "mode": "branch"}],
            },
            "refs": [
                {"kind": "image", "path": "D:/assets/dama.png", "sizeExpr": "0.92mp"},
                {"kind": "video", "path": "D:/assets/crush.mp4", "sizeExpr": "0.28mp"},
                {"kind": "audio", "path": "D:/assets/crush.wav"},
            ],
            "prompt": {"text": "subject_definitions: x"},
            "sampling": {"sampler": "lcm", "steps": 6, "cfg": 1.0, "shift": "12/3"},
            "output": {
                "dir": "D:/out",
                "name": "dama_crush_s42.mp4",
                "size": "0.92mp",
                "frames": 73,
                "seed": 42,
            },
            "audio": {"mode": "forced"},
            "quant": {"dit": "w4a8"},
        }
    )
    args = build_args(
        spec,
        prompt_path="D:/jobs/1/assets/prompt.txt",
        output_path="D:/out/dama_crush_s42.mp4",
    )
    assert args == [
        "render",
        "--checkpoint",
        "minimax_h3_ref2va_int4.safetensors",
        "--lora",
        "swap.safetensors:0.9:branch",
        "--ref",
        "D:/assets/dama.png:0.92mp",
        "--ref",
        "D:/assets/crush.mp4:0.28mp",
        "--ref",
        "D:/assets/crush.wav",
        "--prompt",
        "@D:/jobs/1/assets/prompt.txt",
        "--sampler",
        "lcm",
        "--steps",
        "6",
        "--cfg",
        "1",
        "--shift",
        "12/3",
        "--quant",
        "dit=w4a8",
        "--audio",
        "forced",
        "--size",
        "0.92mp",
        "--frames",
        "73",
        "--seed",
        "42",
        "--crf",
        "16",
        "--pix-fmt",
        "yuv420p",
        "--name",
        "dama_crush_s42.mp4",
        "-o",
        "D:/out/dama_crush_s42.mp4",
    ]


def test_image_mode_uses_single_frame() -> None:
    spec, _ = prepare_spec(
        {
            "mode": "image-16mp",
            "model": {"checkpoint": "image_int4.safetensors"},
            "prompt": {"text": "a cat"},
            "output": {"dir": "D:/out", "name": "cat.png"},
        }
    )
    args = build_args(spec, prompt_path="p.txt", output_path="D:/out/cat.png")
    assert args[args.index("--frames") + 1] == "1"
    assert args[-2:] == ["-o", "D:/out/cat.png"]


def test_format_lora_default_strength_is_omitted() -> None:
    assert format_lora({"path": "a.safetensors", "strength": 1.0}) == "a.safetensors"


def test_format_lora_mode_forces_strength() -> None:
    assert format_lora({"path": "a.safetensors", "mode": "fold"}) == "a.safetensors:1:fold"


def test_format_lora_none() -> None:
    assert format_lora({"path": "none"}) == "none"


def test_format_mask_order_is_fixed() -> None:
    assert (
        format_mask({"mask": "m.png", "invert": True, "grow": 8, "feather": 12})
        == "m.png:invert:grow=8:feather=12"
    )


def test_format_mask_omits_invalid_modifiers() -> None:
    assert format_mask({"mask": "m.png", "grow": "abc", "feather": "x"}) == "m.png"


def test_format_mask_keeps_valid_modifier_next_to_invalid() -> None:
    assert format_mask({"mask": "m.png", "grow": 8, "feather": "x"}) == "m.png:grow=8"


def test_malformed_mask_survives_end_to_end() -> None:
    spec, _ = prepare_spec(
        {
            "mode": "inpaint",
            "inpaint": {"canvas": "c.png", "mask": "m.png", "grow": "abc"},
        }
    )
    args = build_args(spec, prompt_path="p")
    assert args[args.index("--mask") + 1] == "m.png"


def test_format_refmod_invalid_copies_falls_back() -> None:
    assert format_refmod({"ref": "a.png", "strength": 0.8, "copies": "abc"}) == "a.png:0.8"


def test_format_lora_invalid_strength_is_omitted() -> None:
    assert format_lora({"path": "a.safetensors", "strength": "abc"}) == "a.safetensors"


def test_format_lora_invalid_strength_with_mode_uses_default() -> None:
    assert (
        format_lora({"path": "a.safetensors", "strength": "abc", "mode": "branch"})
        == "a.safetensors:1:branch"
    )


def test_preview_uses_job_placeholder() -> None:
    spec, _ = prepare_spec(
        {
            "mode": "ref2va-swap",
            "model": {"checkpoint": "x.safetensors"},
            "prompt": {"text": "hi"},
        }
    )
    preview = preview_command(spec, engine_exe="tela.exe")
    assert preview["argv"][0] == "tela.exe"
    assert "@<jobDir>/assets/prompt.txt" in preview["argv"]
    assert "--prompt" in preview["ps1"]


def test_command_line_quotes_spaces() -> None:
    assert format_command_line(["tela.exe", "--name", "a b.mp4"]) == 'tela.exe --name "a b.mp4"'


def test_default_output_path_uses_name_template(tmp_path) -> None:
    from app.command import default_output_path

    spec = {
        "mode": "i2v",
        "output": {
            "dir": str(tmp_path),
            "seed": 42,
            "frames": 73,
            "nameTemplate": "{mode}_{seed}_s{steps}",
        },
        "sampling": {"steps": 25},
    }
    assert default_output_path(spec) == str(tmp_path / "i2v_42_s25.mp4")


def test_default_output_path_explicit_name_wins_over_template(tmp_path) -> None:
    from app.command import default_output_path

    spec = {
        "mode": "i2v",
        "output": {"dir": str(tmp_path), "seed": 1, "name": "custom", "nameTemplate": "{seed}"},
    }
    # Name wins over the template. The suffix follows the brief's own rule
    # (``frames`` defaults to 1 => ``.png``); the brief's "custom.mp4" assumed
    # video while supplying no frames.
    assert default_output_path(spec) == str(tmp_path / "custom.png")


def test_default_output_path_explicit_name_wins_for_video(tmp_path) -> None:
    from app.command import default_output_path

    spec = {
        "mode": "i2v",
        "output": {
            "dir": str(tmp_path),
            "seed": 1,
            "frames": 73,
            "name": "custom",
            "nameTemplate": "{seed}",
        },
    }
    assert default_output_path(spec) == str(tmp_path / "custom.mp4")


def test_default_output_path_returns_none_for_unsafe_template(tmp_path) -> None:
    from app.command import default_output_path

    spec = {"mode": "i2v", "output": {"dir": str(tmp_path), "nameTemplate": "../escape"}}
    assert default_output_path(spec) is None


def test_size_token_uses_resolved_dimensions(tmp_path) -> None:
    # prepare_spec drops output.size once width/height are known, so {size} has
    # to fall back to WxH or the file name keeps an empty segment.
    from app.command import default_output_path

    spec = {
        "mode": "i2v",
        "output": {"dir": str(tmp_path), "seed": 3, "frames": 73, "width": 544, "height": 960, "nameTemplate": "{mode}_{size}_{seed}"},
    }
    assert default_output_path(spec) == str(tmp_path / "i2v_544x960_3.mp4")
