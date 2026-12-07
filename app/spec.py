"""Canonical render spec: mode metadata, defaults, and normalization."""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

SPEC_VERSION = 1
FRAME_STEP = 17
FRAME_BASE = 5
DIM_STEP = 32

MODE_IDS: tuple[str, ...] = (
    "ref2va-swap",
    "ref2va-multi",
    "i2v",
    "t2v",
    "fl2va-keyframes",
    "image-16mp",
    "image-4-8mp",
    "pih3-fast",
    "viggle-remake",
    "long-video",
    "storyboard",
    "inpaint",
    "refmod",
    "quantize",
)

IMAGE_MODES = frozenset({"image-16mp", "image-4-8mp"})
VIDEO_MODES = frozenset(MODE_IDS) - IMAGE_MODES - {"refmod", "quantize"}

MODE_META: dict[str, dict[str, Any]] = {
    "ref2va-swap": {
        "label": "角色替换 Ref2VA",
        "description": "用参考人物替换 guide 视频中的角色，保留动作与音频。",
        "output": "mp4",
        "p0": True,
        "requires": ["checkpoint", "refs"],
    },
    "ref2va-multi": {
        "label": "多参考合成",
        "description": "人物、道具、场景多图参考合成。",
        "output": "mp4",
        "p0": False,
        "requires": ["checkpoint", "refs"],
    },
    "i2v": {
        "label": "单图动画 I2V",
        "description": "以首帧图驱动生成视频，可自动生成语音。",
        "output": "mp4",
        "p0": True,
        "requires": ["checkpoint", "firstFrame"],
    },
    "t2v": {
        "label": "文生视频 + 语音",
        "description": "六段式提示词直接生成带语音的视频。",
        "output": "mp4",
        "p0": False,
        "requires": ["checkpoint", "prompt"],
    },
    "fl2va-keyframes": {
        "label": "首尾帧 FL2VA",
        "description": "首帧与尾帧约束生成视频。",
        "output": "mp4",
        "p0": False,
        "requires": ["checkpoint", "firstFrame"],
    },
    "image-16mp": {
        "label": "16.82 MP 静图",
        "description": "3552x4736 高分辨率静图生成。",
        "output": "png",
        "p0": True,
        "requires": ["checkpoint", "prompt"],
    },
    "image-4-8mp": {
        "label": "4–8 MP 静图",
        "description": "中等分辨率静图，适合快速迭代。",
        "output": "png",
        "p0": False,
        "requires": ["checkpoint", "prompt"],
    },
    "pih3-fast": {
        "label": "pi-H3 1.5 快速",
        "description": "4/2 步 DWD 快速生成。",
        "output": "mp4",
        "p0": False,
        "requires": ["checkpoint", "prompt"],
    },
    "viggle-remake": {
        "label": "Viggle Remake",
        "description": "源视频 + sheet / RefMod 重制。",
        "output": "mp4",
        "p0": False,
        "requires": ["checkpoint", "refs"],
    },
    "long-video": {
        "label": "长视频",
        "description": "分窗生成并混合，支持多窗口提示词。",
        "output": "mp4",
        "p0": False,
        "requires": ["checkpoint", "prompt"],
    },
    "storyboard": {
        "label": "故事板",
        "description": "多镜头 JSON 一次性渲染。",
        "output": "mp4",
        "p0": False,
        "requires": ["checkpoint", "shots"],
    },
    "inpaint": {
        "label": "局部重绘 / FaceFix",
        "description": "canvas + mask 局部重绘。",
        "output": "mp4",
        "p0": False,
        "requires": ["checkpoint", "canvas", "mask"],
    },
    "refmod": {
        "label": "RefMod 构建",
        "description": "从参考素材生成可复用参考潜变量。",
        "output": "safetensors",
        "p0": False,
        "requires": ["refs"],
    },
    "quantize": {
        "label": "量化",
        "description": "把 checkpoint 量化为 INT4 / NVFP4。",
        "output": "safetensors",
        "p0": False,
        "requires": ["input"],
    },
}

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
_AUDIO_EXTS = {".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg", ".opus"}
_SIZE_RE = re.compile(r"^\s*(\d+)\s*[xX*]\s*(\d+)\s*$")
_LOW_PRECISION = ("int4", "nvfp4", "w4a8", "w4a4")

QUANT_PARTS = (
    "dit",
    "attn",
    "attn-dense",
    "attn-sparse",
    "vae-video-enc",
    "vae-video-dec",
    "text",
)


class SpecError(ValueError):
    """A user-correctable spec problem."""

    def __init__(self, message: str, code: str = "SPEC_INVALID") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


def make_issue(
    code: str,
    rule_id: int,
    level: str,
    message: str,
    *,
    field: str = "",
    hint: str = "",
    fix: dict[str, Any] | None = None,
) -> dict[str, Any]:
    issue: dict[str, Any] = {
        "code": code,
        "ruleId": rule_id,
        "level": level,
        "message": message,
    }
    if field:
        issue["field"] = field
    if hint:
        issue["hint"] = hint
    if fix:
        issue["fix"] = fix
    return issue


def infer_kind(path: str) -> str:
    suffix = Path(str(path)).suffix.lower()
    if suffix in _AUDIO_EXTS:
        return "audio"
    if suffix in _VIDEO_EXTS:
        return "video"
    return "image"


def snap_frames(value: Any) -> int:
    try:
        frames = int(value)
    except (TypeError, ValueError):
        frames = FRAME_BASE
    if frames <= 1:
        return 1
    if frames < FRAME_BASE:
        return FRAME_BASE
    steps = round((frames - FRAME_BASE) / FRAME_STEP)
    return FRAME_STEP * max(0, steps) + FRAME_BASE


def is_valid_frames(value: Any) -> bool:
    try:
        frames = int(value)
    except (TypeError, ValueError):
        return False
    return frames == 1 or (frames >= FRAME_BASE and (frames - FRAME_BASE) % FRAME_STEP == 0)


def snap_dimension(value: Any) -> int:
    try:
        size = int(value)
    except (TypeError, ValueError):
        return DIM_STEP
    # Round half up rather than Python's banker's rounding: 1296 (exactly
    # halfway between 1280 and 1312) must snap to 1312, matching the CLI's
    # "nearest 32 multiple, ties go up" behaviour.
    steps = (size + DIM_STEP // 2) // DIM_STEP
    return max(DIM_STEP, steps * DIM_STEP)


def normalize_size_expr(value: str) -> str:
    match = _SIZE_RE.match(value or "")
    if not match:
        return str(value or "").strip()
    return f"{snap_dimension(match.group(1))}x{snap_dimension(match.group(2))}"


def _merge(base: Any, patch: Any) -> Any:
    if isinstance(base, dict) and isinstance(patch, dict):
        result = copy.deepcopy(base)
        for key, value in patch.items():
            result[key] = _merge(result[key], value) if key in result else copy.deepcopy(value)
        return result
    return copy.deepcopy(patch)


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _is_low_precision(name: str) -> bool:
    lowered = (name or "").lower()
    return any(token in lowered for token in _LOW_PRECISION)


def _base_spec() -> dict[str, Any]:
    return {
        "specVersion": SPEC_VERSION,
        "mode": "ref2va-swap",
        "engine": {"version": ""},
        "model": {
            "checkpoint": "",
            "preset": "",
            "loras": [],
            "dwdAdapter": "",
            "imageVae": "",
        },
        "refs": [],
        "firstFrame": "",
        "lastFrame": "",
        "refmods": [],
        "prompt": {"text": "", "negative": "", "fileMode": True},
        "output": {
            "dir": "",
            "name": "",
            "size": "0.92mp",
            "frames": 73,
            "seed": -1,
            "crf": 16,
            "pixFmt": "yuv420p",
        },
        "sampling": {
            "sampler": "lcm",
            "steps": 6,
            "cfg": 1.0,
            "shift": "12/3",
            "knots": "",
        },
        "quant": {},
        "accel": {},
        "memory": {},
        "audio": {"mode": "none", "path": ""},
        "inpaint": {},
        "storyboard": {"source": "inline", "filePath": "", "shots": []},
        "viggle": {"pins": "", "keyframeUntil": None, "remake": False},
        "advanced": {"extraArgs": []},
    }


def default_spec(mode: str = "ref2va-swap") -> dict[str, Any]:
    if mode not in MODE_IDS:
        raise SpecError(f"未知生成模式：{mode}", "SPEC_MODE_INVALID")
    spec = _base_spec()
    spec["mode"] = mode
    if mode in IMAGE_MODES:
        spec["output"].update({"frames": 1, "size": "3552x4736"})
        spec["sampling"].update({"sampler": "euler", "steps": 25, "cfg": 1.0, "shift": "3/3"})
        spec["audio"] = {"mode": "none", "path": ""}
        spec["model"]["imageVae"] = "auto"
        spec["quant"] = {"dit": "w4a8"}
    elif mode == "ref2va-swap":
        spec["audio"] = {"mode": "forced", "path": ""}
        spec["quant"] = {"dit": "w4a8"}
    elif mode in {"i2v", "t2v"}:
        spec["output"].update({"frames": 73, "size": "0.92mp"})
        spec["sampling"].update({"sampler": "euler", "steps": 25, "cfg": 1.0, "shift": "6/3"})
        spec["audio"] = {"mode": "generate", "path": ""}
        spec["quant"] = {"dit": "w4a8"}
    elif mode == "fl2va-keyframes":
        spec["output"].update({"frames": 124, "size": "0.92mp"})
        spec["sampling"].update({"sampler": "euler", "steps": 25, "cfg": 1.0, "shift": "6/3"})
        spec["audio"] = {"mode": "generate", "path": ""}
        spec["quant"] = {"dit": "w4a8"}
    elif mode == "pih3-fast":
        spec["output"].update({"frames": 73, "size": "0.92mp"})
        spec["sampling"].update({"sampler": "piflow", "steps": 4, "cfg": 1.0, "shift": "12/3"})
        spec["quant"] = {"dit": "w4a8"}
    return spec


def _normalize_loras(value: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for item in value or []:
        if isinstance(item, str):
            item = {"path": item}
        if not isinstance(item, dict):
            continue
        path = str(item.get("path") or "").strip()
        if not path:
            continue
        lora: dict[str, Any] = {"path": path}
        if item.get("strength") is not None:
            lora["strength"] = _as_float(item.get("strength"), 1.0)
        mode = str(item.get("mode") or "").strip()
        if mode in {"fold", "branch", "ref", "none"}:
            lora["mode"] = mode
        result.append(lora)
    return result


def prepare_spec(raw: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Merge defaults, coerce types, snap frames/dimensions, and return notices."""
    if not isinstance(raw, dict):
        raise SpecError("spec 必须是 JSON 对象")
    mode = str(raw.get("mode") or "ref2va-swap").strip()
    spec = _merge(default_spec(mode), raw)
    issues: list[dict[str, Any]] = []
    spec["specVersion"] = SPEC_VERSION
    spec["mode"] = mode

    engine = spec.get("engine") if isinstance(spec.get("engine"), dict) else {}
    spec["engine"] = {"version": str(engine.get("version") or "")}

    model = spec.get("model") if isinstance(spec.get("model"), dict) else {}
    spec["model"] = {
        "checkpoint": str(model.get("checkpoint") or ""),
        "preset": str(model.get("preset") or ""),
        "loras": _normalize_loras(model.get("loras")),
        "dwdAdapter": str(model.get("dwdAdapter") or ""),
        "imageVae": str(model.get("imageVae") or ""),
    }
    if _is_low_precision(spec["model"]["checkpoint"]):
        for lora in spec["model"]["loras"]:
            if lora.get("path") and lora["path"] != "none" and not lora.get("mode"):
                lora["mode"] = "branch"
                issues.append(
                    make_issue(
                        "V13_LORA_BRANCH",
                        13,
                        "info",
                        f"LoRA {lora['path']} 已自动使用 branch 模式",
                        field="model.loras",
                        hint="INT4 / NVFP4 checkpoint 的 LoRA 必须走 branch。",
                        fix={"kind": "set", "label": "保持 branch", "value": "branch"},
                    )
                )

    refs: list[dict[str, Any]] = []
    for index, item in enumerate(spec.get("refs") or []):
        if not isinstance(item, dict):
            continue
        path = str(item.get("path") or "").strip()
        if not path:
            continue
        kind = str(item.get("kind") or "").strip().lower()
        if kind not in {"image", "video", "audio"}:
            kind = infer_kind(path)
        ref: dict[str, Any] = {
            "id": str(item.get("id") or f"r{index + 1}"),
            "kind": kind,
            "path": path,
        }
        size_expr = str(item.get("sizeExpr") or "").strip()
        if size_expr:
            ref["sizeExpr"] = size_expr
        if item.get("pinnedIndex") is not None:
            ref["pinnedIndex"] = _as_int(item.get("pinnedIndex"), 0)
        refs.append(ref)
    spec["refs"] = refs

    refmods: list[dict[str, Any]] = []
    for item in spec.get("refmods") or []:
        if not isinstance(item, dict):
            continue
        ref = str(item.get("ref") or item.get("path") or "").strip()
        if not ref:
            continue
        entry: dict[str, Any] = {"ref": ref}
        if item.get("strength") is not None:
            entry["strength"] = _as_float(item.get("strength"), 1.0)
        if item.get("copies") is not None:
            entry["copies"] = _as_int(item.get("copies"), 1)
        refmods.append(entry)
    spec["refmods"] = refmods

    spec["firstFrame"] = str(spec.get("firstFrame") or "")
    spec["lastFrame"] = str(spec.get("lastFrame") or "")

    prompt = spec.get("prompt")
    if isinstance(prompt, str):
        prompt = {"text": prompt}
    if not isinstance(prompt, dict):
        prompt = {}
    spec["prompt"] = {
        "text": str(prompt.get("text") or ""),
        "negative": str(prompt.get("negative") or ""),
        "fileMode": True,
    }

    out = spec.get("output") if isinstance(spec.get("output"), dict) else {}
    frames = _as_int(out.get("frames"), 1 if mode in IMAGE_MODES else 73)
    fixed_frames = 1 if mode in IMAGE_MODES else snap_frames(frames)
    if fixed_frames != frames:
        issues.append(
            make_issue(
                "V03_FRAMES_GRID",
                3,
                "info",
                f"帧数 {frames} 已吸附到 {fixed_frames}",
                field="output.frames",
                hint="视频帧数必须是 1 或 17k+5（5, 22, 39, 56, 73, …）。",
                fix={"kind": "set", "label": f"使用 {fixed_frames}", "value": fixed_frames},
            )
        )
    out["frames"] = fixed_frames

    size = str(out.get("size") or "").strip()
    normalized_size = normalize_size_expr(size)
    if normalized_size != size:
        issues.append(
            make_issue(
                "V04_DIM_MULTIPLE",
                4,
                "info",
                f"尺寸 {size} 已吸附到 {normalized_size}",
                field="output.size",
                hint="宽高必须是 32 的倍数。",
                fix={"kind": "set", "label": f"使用 {normalized_size}", "value": normalized_size},
            )
        )
    out["size"] = normalized_size

    raw_width = _as_int(out.get("width"), 0)
    raw_height = _as_int(out.get("height"), 0)
    if raw_width > 0 or raw_height > 0:
        width = snap_dimension(raw_width or DIM_STEP)
        height = snap_dimension(raw_height or DIM_STEP)
        if (width, height) != (raw_width, raw_height):
            issues.append(
                make_issue(
                    "V04_DIM_MULTIPLE",
                    4,
                    "info",
                    f"宽高 {raw_width}x{raw_height} 已吸附到 {width}x{height}",
                    field="output.width",
                    hint="宽高必须是 32 的倍数。",
                    fix={"kind": "set", "label": "使用吸附后的宽高", "value": [width, height]},
                )
            )
        out["width"] = width
        out["height"] = height
        out.pop("size", None)
    else:
        out.pop("width", None)
        out.pop("height", None)

    out["dir"] = str(out.get("dir") or "")
    out["name"] = str(out.get("name") or "")
    out["seed"] = _as_int(out.get("seed"), -1)
    out["crf"] = _as_int(out.get("crf"), 16)
    out["pixFmt"] = str(out.get("pixFmt") or "yuv420p")
    spec["output"] = out

    sampling = spec.get("sampling") if isinstance(spec.get("sampling"), dict) else {}
    spec["sampling"] = {
        "sampler": str(sampling.get("sampler") or ""),
        "steps": _as_int(sampling.get("steps"), 0),
        "cfg": _as_float(sampling.get("cfg"), 1.0),
        "shift": str(sampling.get("shift") or ""),
        "knots": str(sampling.get("knots") or ""),
    }

    quant_raw = spec.get("quant") if isinstance(spec.get("quant"), dict) else {}
    spec["quant"] = {
        key: str(value)
        for key, value in quant_raw.items()
        if key in QUANT_PARTS and str(value or "").strip()
    }

    spec["accel"] = spec.get("accel") if isinstance(spec.get("accel"), dict) else {}
    spec["memory"] = spec.get("memory") if isinstance(spec.get("memory"), dict) else {}

    audio = spec.get("audio")
    if isinstance(audio, str):
        audio = {"mode": audio}
    if not isinstance(audio, dict):
        audio = {}
    audio_mode = str(audio.get("mode") or "none").lower()
    if audio_mode not in {"forced", "generate", "none", "file"}:
        audio_mode = "none"
    spec["audio"] = {"mode": audio_mode, "path": str(audio.get("path") or "")}

    spec["inpaint"] = spec.get("inpaint") if isinstance(spec.get("inpaint"), dict) else {}
    storyboard = spec.get("storyboard") if isinstance(spec.get("storyboard"), dict) else {}
    spec["storyboard"] = {
        "source": str(storyboard.get("source") or "inline"),
        "filePath": str(storyboard.get("filePath") or ""),
        "shots": storyboard.get("shots") if isinstance(storyboard.get("shots"), list) else [],
    }
    viggle = spec.get("viggle") if isinstance(spec.get("viggle"), dict) else {}
    spec["viggle"] = {
        "pins": str(viggle.get("pins") or ""),
        "keyframeUntil": viggle.get("keyframeUntil"),
        "remake": bool(viggle.get("remake")),
    }
    advanced = spec.get("advanced") if isinstance(spec.get("advanced"), dict) else {}
    extra = advanced.get("extraArgs")
    spec["advanced"] = {"extraArgs": [str(item) for item in extra] if isinstance(extra, list) else []}

    return spec, issues


def normalize_spec(raw: Any) -> dict[str, Any]:
    spec, _issues = prepare_spec(raw)
    return spec
