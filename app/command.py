"""Spec to tela argv. Never builds a shell string."""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from .substitute import DEFAULT_NAME_TEMPLATE, safe_output_name, substitute

QUANT_ORDER = (
    "dit",
    "attn",
    "attn-dense",
    "attn-sparse",
    "vae-video-enc",
    "vae-video-dec",
    "text",
)
_SAFE = re.compile(r"^[A-Za-z0-9_@%+=:,./\\-]+$")


def _add(argv: list[str], flag: str, value: Any) -> None:
    if value is None:
        return
    if isinstance(value, bool):
        text = "on" if value else "off"
    elif isinstance(value, int):
        text = str(value)
    elif isinstance(value, float):
        text = _number(value)
    else:
        text = str(value)
    if not text:
        return
    argv.extend([flag, text])


def _number(value: Any) -> str:
    number = float(value)
    if number.is_integer():
        return str(int(number))
    return f"{number:g}"


def _safe_int(value: Any, default: int | None = None) -> int | None:
    """Best-effort int for untrusted spec values; never raises."""
    if value is None:
        return default
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_float(value: Any) -> float | None:
    """Best-effort finite float for untrusted spec values; never raises."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def format_ref(ref: dict[str, Any]) -> str:
    path = str(ref.get("path") or "")
    size = str(ref.get("sizeExpr") or "").strip()
    return f"{path}:{size}" if size else path


def format_lora(lora: dict[str, Any]) -> str:
    path = str(lora.get("path") or "").strip()
    if not path:
        return ""
    if path == "none":
        return "none"
    mode = str(lora.get("mode") or "").strip()
    strength = lora.get("strength")
    if mode:
        numeric = 1.0 if strength is None else _safe_float(strength)
        return f"{path}:{_number(1.0 if numeric is None else numeric)}:{mode}"
    if strength is not None:
        numeric = _safe_float(strength)
        if numeric is not None and numeric != 1.0:
            return f"{path}:{_number(numeric)}"
    return path


def format_refmod(item: dict[str, Any]) -> str:
    ref = str(item.get("ref") or "")
    strength = item.get("strength")
    copies = item.get("copies")
    if copies is not None:
        safe_copies = _safe_int(copies)
        if safe_copies is not None:
            numeric = 1.0 if strength is None else _safe_float(strength)
            return f"{ref}:{_number(1.0 if numeric is None else numeric)}:{safe_copies}"
    if strength is not None:
        numeric = _safe_float(strength)
        if numeric is not None:
            return f"{ref}:{_number(numeric)}"
    return ref


def format_mask(inpaint: dict[str, Any]) -> str:
    mask = str(inpaint.get("mask") or "").strip()
    if not mask:
        return ""
    modifiers: list[str] = []
    if inpaint.get("invert"):
        modifiers.append("invert")
    if inpaint.get("grow") is not None:
        grow = _safe_int(inpaint.get("grow"))
        if grow is not None:
            modifiers.append(f"grow={grow}")
    if inpaint.get("feather") is not None:
        feather = _safe_int(inpaint.get("feather"))
        if feather is not None:
            modifiers.append(f"feather={feather}")
    return mask + "".join(f":{modifier}" for modifier in modifiers)


def default_output_path(spec: dict[str, Any], *, fallback_dir: str | Path | None = None) -> str | None:
    """Where the finished file should land, or ``None`` when unknowable.

    ``fallback_dir`` stands in for an empty ``output.dir``: the setting behind
    ``TELA_OUTPUT_DIR``. The runner passes it so a job always has a concrete
    destination even when the spec leaves the choice to the engine.
    """
    out = spec.get("output") or {}
    directory = str(out.get("dir") or "").strip()
    if not directory and fallback_dir:
        directory = str(fallback_dir).strip()
    if not directory:
        return None
    suffix = ".png" if int(out.get("frames") or 1) == 1 else ".mp4"
    explicit = str(out.get("name") or "").strip()
    if explicit:
        try:
            return str(Path(directory) / safe_output_name(explicit, suffix))
        except ValueError:
            return None
    sampling = spec.get("sampling") or {}
    # ``prepare_spec`` drops ``output.size`` whenever width/height are known, so
    # {size} must fall back to the resolved dimensions or it renders as "" and
    # leaves a dangling separator in the file name (``i2v_42_.mp4``).
    size = str(out.get("size") or "").strip()
    if not size and out.get("width") and out.get("height"):
        size = f"{out['width']}x{out['height']}"
    values = {
        "mode": str(spec.get("mode") or "render"),
        "seed": out.get("seed", -1),
        "steps": sampling.get("steps", ""),
        "frames": out.get("frames", ""),
        "size": size,
        "sampler": sampling.get("sampler", ""),
    }
    rendered = substitute(str(out.get("nameTemplate") or ""), values, default=DEFAULT_NAME_TEMPLATE)
    try:
        return str(Path(directory) / safe_output_name(rendered, suffix))
    except ValueError:
        return None


def build_args(
    spec: dict[str, Any],
    *,
    prompt_path: str,
    negative_path: str | None = None,
    output_path: str | None = None,
) -> list[str]:
    argv: list[str] = ["render"]
    model = spec.get("model") or {}

    _add(argv, "--checkpoint", model.get("checkpoint"))
    _add(argv, "--preset", model.get("preset"))
    for lora in model.get("loras") or []:
        token = format_lora(lora)
        if token:
            argv.extend(["--lora", token])
    _add(argv, "--dwd-adapter", model.get("dwdAdapter"))
    _add(argv, "--image-vae", model.get("imageVae"))

    for ref in spec.get("refs") or []:
        token = format_ref(ref)
        if token:
            argv.extend(["--ref", token])
    for item in spec.get("refmods") or []:
        argv.extend(["--refmod", format_refmod(item)])
    storyboard = spec.get("storyboard") or {}
    if storyboard.get("filePath"):
        argv.extend(["--shots", f"@{storyboard['filePath']}"])
    _add(argv, "--first-frame", spec.get("firstFrame"))
    _add(argv, "--last-frame", spec.get("lastFrame"))

    inpaint = spec.get("inpaint") or {}
    _add(argv, "--canvas", inpaint.get("canvas"))
    _add(argv, "--mask", format_mask(inpaint))
    _add(argv, "--denoise", inpaint.get("denoise"))
    _add(argv, "--diff-diffusion", inpaint.get("diffDiffusion"))
    if inpaint.get("facefix"):
        argv.append("--facefix")

    viggle = spec.get("viggle") or {}
    _add(argv, "--pins", viggle.get("pins"))
    _add(argv, "--keyframe-until", viggle.get("keyframeUntil"))
    if viggle.get("remake"):
        argv.extend(["--remake", "on"])

    argv.extend(["--prompt", f"@{prompt_path}"])
    negative = str((spec.get("prompt") or {}).get("negative") or "").strip()
    if negative and negative_path:
        argv.extend(["--prompt-neg", f"@{negative_path}"])

    sampling = spec.get("sampling") or {}
    for flag, key in (
        ("--sampler", "sampler"),
        ("--steps", "steps"),
        ("--cfg", "cfg"),
        ("--shift", "shift"),
        ("--knots", "knots"),
    ):
        _add(argv, flag, sampling.get(key))

    quant = spec.get("quant") or {}
    for part in QUANT_ORDER:
        value = quant.get(part)
        if value:
            argv.extend(["--quant", f"{part}={value}"])

    accel = spec.get("accel") or {}
    for flag, key in (
        ("--cuda-graph", "cudaGraph"),
        ("--ref-cache", "refCache"),
        ("--ref-tokens", "refTokens"),
        ("--ref-mask", "refMask"),
        ("--ref-vlm-drop", "refVlmDrop"),
        ("--qkv-chunk", "qkvChunk"),
    ):
        _add(argv, flag, accel.get(key))
    if accel.get("preloadCodecs") is True:
        argv.extend(["--preload-codecs", "on"])
    elif accel.get("preloadCodecs") is False:
        argv.extend(["--preload-codecs", "off"])
    _add(argv, "--encode-cache", accel.get("encodeCache"))

    memory = spec.get("memory") or {}
    for flag, key in (
        ("--vram-budget", "vramBudget"),
        ("--window-frames", "windowFrames"),
        ("--window-overlap", "windowOverlap"),
        ("--window-blend", "windowBlend"),
        ("--window-rope", "windowRope"),
    ):
        _add(argv, flag, memory.get(key))

    audio = spec.get("audio") or {}
    audio_mode = str(audio.get("mode") or "none")
    if audio_mode == "file":
        _add(argv, "--audio", audio.get("path"))
    else:
        _add(argv, "--audio", audio_mode)

    out = spec.get("output") or {}
    width = int(out.get("width") or 0)
    height = int(out.get("height") or 0)
    if width > 0 and height > 0:
        argv.extend(["--width", str(width), "--height", str(height)])
    else:
        _add(argv, "--size", out.get("size"))
    _add(argv, "--frames", out.get("frames"))
    _add(argv, "--seed", out.get("seed"))
    _add(argv, "--crf", out.get("crf"))
    _add(argv, "--pix-fmt", out.get("pixFmt"))
    _add(argv, "--name", out.get("name"))
    if output_path:
        argv.extend(["-o", output_path])

    return argv


def _quote(arg: str) -> str:
    if _SAFE.match(arg) and " " not in arg:
        return arg
    return '"' + arg.replace('"', '\\"') + '"'


def _ps_quote(arg: str) -> str:
    if _SAFE.match(arg) and " " not in arg:
        return arg
    return "'" + arg.replace("'", "''") + "'"


def _bat_quote(arg: str) -> str:
    if _SAFE.match(arg) and " " not in arg:
        return arg
    return '"' + arg.replace('"', '""').replace("%", "%%") + '"'


def format_command_line(argv: list[str]) -> str:
    return " ".join(_quote(arg) for arg in argv)


def format_ps1(argv: list[str]) -> str:
    return "& " + " ".join(_ps_quote(arg) for arg in argv) if argv else ""


def format_bat(argv: list[str]) -> str:
    return " ".join(_bat_quote(arg) for arg in argv)


def preview_command(
    spec: dict[str, Any],
    *,
    engine_exe: str = "tela.exe",
    job_dir: str = "<jobDir>",
) -> dict[str, Any]:
    prompt_path = f"{job_dir}/assets/prompt.txt"
    negative_path = f"{job_dir}/assets/prompt-neg.txt"
    output_path = default_output_path(spec)
    argv = [
        engine_exe,
        *build_args(
            spec,
            prompt_path=prompt_path,
            negative_path=negative_path,
            output_path=output_path,
        ),
    ]
    return {
        "argv": argv,
        "display": format_command_line(argv),
        "ps1": format_ps1(argv),
        "bat": format_bat(argv),
        "promptPath": prompt_path,
        "outputPath": output_path,
    }
