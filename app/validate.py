"""Authoritative hard-constraint validation for render specs."""

from __future__ import annotations

import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .command import build_args
from .models import ENGINE_FIXED_ASSETS, ROLE_DIRS, find_model, missing_models
from .spec import MODE_META, make_issue, normalize_size_expr, snap_dimension
from .util import version_key

MIN_CUDA = "12.8"
SUPPORTED_SM = {"sm_86", "sm_89", "sm_120", "sm_121"}
BLACKWELL = {"sm_120", "sm_121"}
SIX_SECTIONS = (
    "subject_definitions",
    "summary",
    "retention_analysis",
    "detailed_description",
    "overall_soundscape",
    "non_diegetic_music",
)
# ``build_args`` may emit flags that ``tela --help`` does not advertise. They are
# still valid, so they must not fail rule 27 just because capability detection
# did not see them.
HIDDEN_FLAGS = {
    "--spark",
    "--spark-topk",
    "--spark-warmup",
    "--spark-min-rows",
    "--step-cache",
    "--step-cache-thresh",
    "--encode-cache",
}
SHIFT_RE = re.compile(r"^\d+(?:\.\d+)?/\d+(?:\.\d+)?$")
PICTURE_RE = re.compile(r"<Picture\s+(\d+)>", re.I)
DIALOGUE_RE = re.compile(r"(说话|唱歌|开口|台词|says|sings|dialogue)", re.I)


@dataclass
class ValidationContext:
    hardware: dict[str, Any] | None = None
    models: dict[str, Any] | None = None
    capabilities: dict[str, Any] | None = None
    serve_running: bool = False
    output_dir: Path | None = None
    extra_allowed_flags: set[str] = field(default_factory=set)
    # ``tela doctor``'s own view of the model root. It resolves the exact
    # filenames the engine will open (video VAE, text encoder, image VAE) and
    # honours TELA_MODELS, so it is the only source that can tell a *wrong
    # filename* from a *missing role*. The catalog cannot: it lists whatever is
    # there, and a file named differently still looks like a present role.
    doctor_models: dict[str, Any] | None = None
    # Manifest-driven download plan (M3): which needed models are absent. A
    # missing *required* model offers a one-click download instead of sending the
    # user hunting for a file name.
    downloads: dict[str, Any] | None = None


def _add(
    issues: list[dict[str, Any]],
    code: str,
    rule: int,
    level: str,
    message: str,
    *,
    field: str = "",
    hint: str = "",
    fix: dict[str, Any] | None = None,
) -> dict[str, Any]:
    issue = make_issue(code, rule, level, message, field=field, hint=hint, fix=fix)
    issues.append(issue)
    return issue


def _dedupe(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str]] = set()
    result: list[dict[str, Any]] = []
    for issue in issues:
        key = (issue.get("code", ""), issue.get("field", ""), issue.get("message", ""))
        if key in seen:
            continue
        seen.add(key)
        result.append(issue)
    return result


def summarize(issues: list[dict[str, Any]]) -> dict[str, Any]:
    counts = {"block": 0, "warn": 0, "info": 0}
    for issue in issues:
        level = issue.get("level")
        if level in counts:
            counts[level] += 1
    return {**counts, "ok": counts["block"] == 0, "total": sum(counts.values())}


def validate_spec(
    spec: dict[str, Any], ctx: ValidationContext | None = None
) -> list[dict[str, Any]]:
    ctx = ctx or ValidationContext()
    issues: list[dict[str, Any]] = []
    _rule_gpu(spec, ctx, issues)
    _rule_frames(spec, ctx, issues)
    _rule_dimensions(spec, ctx, issues)
    _rule_output_kind(spec, ctx, issues)
    _rule_firstlast_refs(spec, ctx, issues)
    _rule_mask_canvas(spec, ctx, issues)
    _rule_pins(spec, ctx, issues)
    _rule_negative_cfg(spec, ctx, issues)
    _rule_lora_precision(spec, ctx, issues)
    _rule_lcm_lora(spec, ctx, issues)
    _rule_quant_arch(spec, ctx, issues)
    _rule_vram_budget(spec, ctx, issues)
    _rule_shift(spec, ctx, issues)
    _rule_picture_refs(spec, ctx, issues)
    _rule_prompt_sections(spec, ctx, issues)
    _rule_dialogue(spec, ctx, issues)
    _rule_models(spec, ctx, issues)
    _rule_output_dir(spec, ctx, issues)
    _rule_output_name(spec, ctx, issues)
    _rule_window(spec, ctx, issues)
    _rule_long_video(spec, ctx, issues)
    _rule_window_prompt_beats(spec, ctx, issues)
    _rule_serve(spec, ctx, issues)
    _rule_flags(spec, ctx, issues)
    return _dedupe(issues)


def _cuda_key(value: Any) -> tuple[int, int, int]:
    """Compare ``12.8`` / ``12.8.0`` style ceilings.

    ``version_key`` requires all three components, so the two-component CUDA
    strings returned by hardware detection (``13.5``, ``12.8``) would collapse
    to ``(0, 0, 0)`` and compare as ancient.
    """
    parts = re.findall(r"\d+", str(value or ""))
    if len(parts) < 2:
        return (0, 0, 0)
    while len(parts) < 3:
        parts.append("0")
    return version_key(".".join(parts[:3]))


def _rule_gpu(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    if not ctx.hardware:
        return
    gpu = ctx.hardware.get("gpu") or {}
    sm_arch = str(gpu.get("smArch") or "")
    if not gpu.get("present") or sm_arch not in SUPPORTED_SM:
        # No ``field``: the GPU architecture has no control in the workbench, and
        # pointing it at ``engine.version`` sent "定位字段" to a selector that does
        # not exist in the DOM (there is no engine picker). Only the route helps.
        _add(
            issues,
            "V01_GPU_ARCH",
            1,
            "block",
            "当前 GPU 不在 tela 支持范围",
            hint="仅支持 RTX 30/40/50（sm_86 / sm_89 / sm_120 / sm_121）。",
            fix={"kind": "openSettings", "label": "查看硬件", "route": "#/settings/diagnostics"},
        )
        return
    ceiling = str(ctx.hardware.get("driverCudaCeiling") or "")
    if ceiling and _cuda_key(ceiling) < _cuda_key(MIN_CUDA):
        _add(
            issues,
            "V02_DRIVER_CUDA",
            2,
            "block",
            f"驱动最高支持 CUDA {ceiling}，需要 {MIN_CUDA}+",
            hint="请升级 NVIDIA 驱动。",
            fix={
                "kind": "download",
                "label": "打开驱动下载页",
                "value": "https://www.nvidia.com/Download/index.aspx",
            },
        )


def _rule_frames(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    out = spec.get("output") or {}
    frames = out.get("frames")
    try:
        value = int(frames)
    except (TypeError, ValueError, OverflowError):
        value = 0
    if value != 1 and (value < 5 or (value - 5) % 17 != 0):
        _add(
            issues,
            "V03_FRAMES_GRID",
            3,
            "block",
            f"帧数 {frames} 不在 17k+5 网格上",
            field="output.frames",
            hint="使用 1 或 5, 22, 39, 56, 73, 90, …",
            fix={"kind": "set", "label": "吸附到合法帧数", "value": 73},
        )


def _rule_dimensions(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    out = spec.get("output") or {}
    for key in ("width", "height"):
        try:
            value = int(out.get(key) or 0)
        except (TypeError, ValueError, OverflowError):
            value = 0
        if value and value % 32:
            _add(
                issues,
                "V04_DIM_MULTIPLE",
                4,
                "block",
                f"{key} {value} 不是 32 的倍数",
                field=f"output.{key}",
                hint="宽高必须是 32 的倍数。",
                fix={"kind": "set", "label": "取整到 32 的倍数", "value": snap_dimension(value)},
            )
    size = str(out.get("size") or "")
    match = re.match(r"^(\d+)x(\d+)$", size)
    if match:
        width, height = int(match.group(1)), int(match.group(2))
        if width % 32 or height % 32:
            _add(
                issues,
                "V04_DIM_MULTIPLE",
                4,
                "block",
                f"尺寸 {size} 不是 32 的倍数",
                field="output.size",
                hint="宽高必须是 32 的倍数。",
                fix={
                    "kind": "set",
                    "label": "取整到 32 的倍数",
                    "value": normalize_size_expr(size),
                },
            )


def _rule_output_kind(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    out = spec.get("output") or {}
    name = str(out.get("name") or "").lower()
    try:
        frames = int(out.get("frames") or 1)
    except (TypeError, ValueError, OverflowError):
        frames = 1
    is_image = name.endswith((".png", ".jpg", ".jpeg", ".webp"))
    is_video = name.endswith((".mp4", ".mov", ".mkv", ".webm"))
    if is_image and frames > 1:
        _add(
            issues,
            "V05_OUTPUT_KIND",
            5,
            "warn",
            "输出扩展名是图片，但 frames > 1",
            field="output.name",
            hint="tela 会按图片扩展名自动把 frames 设为 1。",
            fix={"kind": "set", "label": "把 frames 设为 1", "value": 1},
        )
    if is_video and frames == 1:
        _add(
            issues,
            "V05_OUTPUT_KIND",
            5,
            "warn",
            "输出扩展名是视频，但 frames = 1",
            field="output.name",
            hint="单帧视频通常应改用 .png；否则确认这是有意为之。",
            fix={"kind": "set", "label": "改为 .png", "value": name.rsplit(".", 1)[0] + ".png"},
        )


def _rule_firstlast_refs(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    refs = [ref for ref in spec.get("refs") or [] if ref.get("kind") in {"image", "video"}]
    has_keyframe = bool(spec.get("firstFrame") or spec.get("lastFrame"))
    if has_keyframe and refs:
        _add(
            issues,
            "V06_FIRSTLAST_REF_CONFLICT",
            6,
            "block",
            "首帧/尾帧不能与图片或视频参考同时使用",
            field="refs.0",
            hint="音频参考不受影响；请移除首尾帧或移除图片/视频参考。",
        )
    if has_keyframe:
        try:
            frames = int((spec.get("output") or {}).get("frames") or 1)
        except (TypeError, ValueError, OverflowError):
            frames = 1
        if frames < 5:
            _add(
                issues,
                "V07_FIRSTLAST_MIN_FRAMES",
                7,
                "block",
                "使用首帧/尾帧时 frames 至少为 5",
                field="output.frames",
                hint="首尾帧模式不能生成单帧。",
                fix={"kind": "set", "label": "改为 5", "value": 5},
            )


def _rule_mask_canvas(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    inpaint = spec.get("inpaint") or {}
    canvas = str(inpaint.get("canvas") or "").strip()
    mask = str(inpaint.get("mask") or "").strip()
    if mask and not canvas:
        _add(
            issues,
            "V08_MASK_WITHOUT_CANVAS",
            8,
            "block",
            "使用遮罩时必须提供 canvas",
            field="inpaint.canvas",
            hint="遮罩只在局部重绘时生效。",
        )
    if inpaint.get("facefix") and not (canvas and mask):
        _add(
            issues,
            "V09_FACEFIX_REQUIRES_CANVAS_MASK",
            9,
            "block",
            "FaceFix 需要 canvas 与 mask",
            field="inpaint.facefix",
            hint="FaceFix 只作用于局部重绘区域。",
        )
    denoise = inpaint.get("denoise")
    if denoise is not None:
        try:
            value = float(denoise)
        except (TypeError, ValueError, OverflowError):
            value = 1.0
        if value < 1.0 and not canvas:
            _add(
                issues,
                "V10_DENOISE_WITHOUT_CANVAS",
                10,
                "block",
                "denoise < 1.0 只在局部重绘时有效",
                field="inpaint.denoise",
                hint="没有 canvas 时请把 denoise 设为 1.0 或移除。",
                fix={"kind": "set", "label": "恢复 1.0", "value": 1.0},
            )


def _rule_pins(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    pins = str((spec.get("viggle") or {}).get("pins") or "").strip()
    if pins and (spec.get("firstFrame") or spec.get("lastFrame")):
        _add(
            issues,
            "V11_PINS_FIRSTLAST",
            11,
            "block",
            "--pins 不能与首帧/尾帧同时使用",
            field="viggle.pins",
            hint="Viggle Remake 与首尾帧是互斥分支。",
        )


def _rule_negative_cfg(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    sampling = spec.get("sampling") or {}
    try:
        cfg = float(sampling.get("cfg") or 1.0)
    except (TypeError, ValueError, OverflowError):
        cfg = 1.0
    negative = str((spec.get("prompt") or {}).get("negative") or "").strip()
    if cfg <= 1.0 and negative:
        _add(
            issues,
            "V12_NEG_CFG",
            12,
            "warn",
            "cfg ≤ 1.0 时负面提示词不会生效",
            field="prompt.negative",
            hint="要么提高 cfg，要么清空负面提示词。",
            fix={"kind": "clear", "label": "清空负面提示词", "value": ""},
        )


def _rule_lora_precision(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    checkpoint = str((spec.get("model") or {}).get("checkpoint") or "").lower()
    low_precision = any(token in checkpoint for token in ("int4", "nvfp4", "w4a8", "w4a4"))
    if not low_precision:
        return
    for index, lora in enumerate((spec.get("model") or {}).get("loras") or []):
        path = str(lora.get("path") or "").strip()
        if not path or path == "none":
            continue
        if lora.get("mode") != "branch":
            _add(
                issues,
                "V13_LORA_BRANCH",
                13,
                "block",
                f"LoRA {path} 必须使用 branch 模式",
                field=f"model.loras.{index}.mode",
                hint="INT4 / NVFP4 checkpoint 的 LoRA 必须走 branch。",
                fix={"kind": "set", "label": "改为 branch", "value": "branch"},
            )


def _rule_lcm_lora(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    sampling = spec.get("sampling") or {}
    try:
        steps = int(sampling.get("steps") or 0)
    except (TypeError, ValueError, OverflowError):
        steps = 0
    loras = [
        lora
        for lora in (spec.get("model") or {}).get("loras") or []
        if str(lora.get("path") or "") not in {"", "none"}
    ]
    if str(sampling.get("sampler") or "") == "lcm" and steps <= 6 and not loras:
        _add(
            issues,
            "V14_LCM_NO_LORA",
            14,
            "warn",
            "6 步 lcm 且没有挂 LoRA，质量与成功率可能偏低",
            field="sampling.sampler",
            hint="建议改用 25 步 euler，或挂载适配 LoRA。",
            fix={"kind": "set", "label": "改用 euler / 25 步", "value": {"sampler": "euler", "steps": 25}},
        )


def _rule_quant_arch(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    if not ctx.hardware:
        return
    sm_arch = str((ctx.hardware.get("gpu") or {}).get("smArch") or "")
    if not sm_arch:
        return
    quant = spec.get("quant") or {}
    if sm_arch in BLACKWELL:
        dit = str(quant.get("dit") or "").lower()
        if dit == "w4a4" or str(quant.get("vae-video-dec") or "").lower() == "int4":
            _add(
                issues,
                "V15_BLACKWELL_QUANT",
                15,
                "block",
                "Blackwell 不支持 w4a4 或 vae-video-dec=int4",
                field="quant.dit",
                hint="Blackwell 请使用 nvfp4 / nvfp4a8；int4 解码仅 sm_86/89 支持。",
                fix={"kind": "set", "label": "改用 nvfp4", "value": "nvfp4"},
            )
        return
    values = [str(value).lower() for value in quant.values()]
    if any(value.startswith("nvfp4") for value in values) or str(quant.get("attn") or "").lower() == "fp4":
        _add(
            issues,
            "V16_NVFP4_NON_BLACKWELL",
            16,
            "block",
            f"{sm_arch} 不支持 NVFP4 / attn=fp4",
            field="quant.dit",
            hint="NVFP4 仅 sm_120 / sm_121 可用；请改用 INT4 / INT8。",
            fix={"kind": "set", "label": "改用 w4a8", "value": "w4a8"},
        )


def _rule_vram_budget(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    budget = str((spec.get("memory") or {}).get("vramBudget") or "").lower()
    if budget not in {"6gb", "8gb"}:
        return
    checkpoint = str((spec.get("model") or {}).get("checkpoint") or "").lower()
    dit = str((spec.get("quant") or {}).get("dit") or "").lower()
    if dit in {"w4a8", "w4a4"} or any(token in checkpoint for token in ("int4", "w4a8", "w4a4")):
        return
    _add(
        issues,
        "V17_LOW_VRAM_INT4",
        17,
        "warn",
        f"{budget} 预算建议使用 INT4 w4a8 checkpoint",
        field="quant.dit",
        hint="当前 checkpoint 可能超出预算，容易 OOM。",
        fix={"kind": "set", "label": "改用 w4a8", "value": "w4a8"},
    )


def _rule_shift(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    shift = str((spec.get("sampling") or {}).get("shift") or "").strip()
    if shift and not SHIFT_RE.match(shift):
        _add(
            issues,
            "V18_SHIFT_FORMAT",
            18,
            "block",
            f"shift {shift} 不是 V/A 格式",
            field="sampling.shift",
            hint="示例：12/3、6/3、3/3。",
            fix={"kind": "set", "label": "改为 12/3", "value": "12/3"},
        )


def _rule_picture_refs(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    refs = [ref for ref in spec.get("refs") or [] if ref.get("kind") in {"image", "video"}]
    text = str((spec.get("prompt") or {}).get("text") or "")
    for match in PICTURE_RE.finditer(text):
        index = int(match.group(1))
        if index < 1 or index > len(refs):
            _add(
                issues,
                "V19_PICTURE_RANGE",
                19,
                "block",
                f"提示词引用了 <Picture {index}>，但只有 {len(refs)} 个图片/视频槽",
                field="prompt.text",
                hint="删除越界引用，或补充素材槽。",
            )


def _rule_prompt_sections(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    if not str(spec.get("mode") or "").startswith("ref2va"):
        return
    text = str((spec.get("prompt") or {}).get("text") or "")
    present = sum(1 for section in SIX_SECTIONS if section in text)
    if len(text) < 200 or present < 3:
        _add(
            issues,
            "V20_PROMPT_SECTIONS",
            20,
            "warn",
            "Ref2VA 提示词过短或缺少六段结构",
            field="prompt.text",
            hint="短提示词容易被 guide 视频覆盖；建议使用六段式模板。",
            fix={"kind": "set", "label": "插入六段骨架", "value": "\n".join(f"{name}: " for name in SIX_SECTIONS)},
        )


def _rule_dialogue(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    text = str((spec.get("prompt") or {}).get("text") or "")
    audio_mode = str((spec.get("audio") or {}).get("mode") or "none")
    if audio_mode in {"forced", "generate"} and DIALOGUE_RE.search(text) and "<d>" not in text:
        _add(
            issues,
            "V21_DIALOGUE_TAGS",
            21,
            "warn",
            "提示词包含说话/唱歌描述，但没有 <d>[语言] … </d> 台词标签",
            field="prompt.text",
            hint="没有台词标签时音频可能生成乱码。",
        )


def _rule_models(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    mode = str(spec.get("mode") or "")
    meta = MODE_META.get(mode)
    # Unknown modes stay conservative; refmod/quantize have no render checkpoint.
    requires = set(meta["requires"]) if meta else {"checkpoint"}
    listed: list[dict[str, Any]] = []
    for item in missing_models(spec, ctx.models):
        if item["field"] == "model.checkpoint" and "checkpoint" not in requires:
            continue
        if item.get("reason") == "relative":
            # The file exists in some scanned root, but the value is a bare or
            # root-relative name the engine cannot reach (no recursion, no
            # cross-root lookup). Re-picking writes an absolute path instead.
            listed.append(
                _add(
                    issues,
                    "V22_MODEL_UNRESOLVABLE",
                    22,
                    "block",
                    f"引擎无法定位模型：{item['label'] or item['value']}",
                    field=item["field"],
                    hint="这个文件不在模型根的角色目录顶层，引擎不会递归查找。请在下拉框里重新选择一次（会写入绝对路径）。",
                    fix={
                        "kind": "openSettings",
                        "label": "打开模型路径设置",
                        "route": "#/settings/paths",
                    },
                )
            )
            continue
        listed.append(
            _add(
                issues,
                "V22_MODEL_MISSING",
                22,
                "block",
                f"缺少模型文件：{item['label'] or item['value']}",
                field=item["field"],
                hint=f"角色：{item['role']}",
                fix={
                    "kind": "openSettings",
                    "label": "打开模型路径设置",
                    "route": "#/settings/paths",
                },
            )
        )
    # Turn the blocking list into a download offer when the manifest knows the
    # file: one click covers every missing required model of this spec.
    plan = ctx.downloads or {}
    missing_required = list(plan.get("missingRequired") or [])
    if missing_required and listed:
        names = "、".join(str(item.get("label") or item.get("id")) for item in missing_required[:3])
        more = f" 等 {len(missing_required)} 个文件" if len(missing_required) > 3 else ""
        for issue in listed:
            if issue.get("code") != "V22_MODEL_MISSING":
                continue
            issue["hint"] = f"{issue.get('hint') or ''} · 可在下载中心安装：{names}{more}"
            issue["fix"] = {
                "kind": "download",
                "label": "去下载",
                "route": "#/assets/downloads",
            }
    if "checkpoint" in requires:
        _rule_primary_root_roles(ctx, issues)
        _rule_checkpoint_loadable(spec, ctx, issues)


def _rule_checkpoint_loadable(
    spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]
) -> None:
    """Block a DiT the engine cannot open at all.

    Borrowing checkpoints from a ComfyUI tree is supported only when the file is
    a tela-format model. ComfyUI-native exports of the same family keep a
    different tensor layout (``time_embedder`` + ``comfy_quant`` instead of
    ``adaln_t_table``), and the job dies immediately with
    "no tensor model.diffusion_model.adaln_t_table". Catch it before queueing
    instead of after the user waits for weight loading.
    """
    catalog = ctx.models
    if not catalog:
        return
    model = spec.get("model") or {}
    checkpoint = str(model.get("checkpoint") or "").strip()
    if not checkpoint:
        return
    item = find_model(catalog, checkpoint, "diffusion")
    if not item or item.get("engineLoadable") is not False:
        return
    _add(
        issues,
        "V22_CHECKPOINT_UNLOADABLE",
        22,
        "block",
        f"该 checkpoint 不是 tela 可加载的格式：{item['name']}",
        field="model.checkpoint",
        hint=(
            "引擎对 DiT 有硬性格式要求：要有 `adaln_t_table`，量化也得是 tela 的 "
            "int8 convrot 方案。ComfyUI 原生导出常缺其中一项（例如用 `time_embedder` "
            "或 per-row 量化），加载权重时就会失败。换用 tela 格式的 checkpoint，"
            "或先用 `tela quantize` 转换。"
        ),
        fix={
            "kind": "openSettings",
            "label": "打开模型路径设置",
            "route": "#/settings/paths",
        },
    )


def _same_path(left: str, right: str) -> bool:
    if not left or not right:
        return False
    try:
        return Path(left).resolve() == Path(right).resolve()
    except OSError:
        return left.rstrip("\\/").lower() == right.rstrip("\\/").lower()


def _rule_primary_root_roles(ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    """Role assets the engine looks up by fixed name must live in the model root.

    The engine resolves the video VAE, text encoder and image VAE by hardcoded
    filename under ``<TELA_MODELS>/<role dir>`` — no recursion, no absolute-path
    flag. Only ``--checkpoint`` / ``--lora`` accept a path. Two distinct traps:

    * a merged root (ComfyUI) that has the file, which the engine will never
      read; the catalog knows this because the entry is not ``isPrimary``;
    * a primary root whose ``vae/`` exists but holds a differently named file;
      the catalog cannot see that, so ``doctor_models`` is consulted.
    """
    catalog = ctx.models
    if not catalog:
        return
    roles = catalog.get("roles") or {}
    roots = catalog.get("roots") or []
    primary = str(catalog.get("root") or "")
    doctor = ctx.doctor_models or {}
    # Doctor may resolve a different directory than the injected TELA_MODELS
    # (documented M2-I behaviour). Only trust it when it describes our root.
    doctor_known = bool(doctor.get("dir")) and _same_path(str(doctor.get("dir") or ""), primary)

    for role, label, doctor_keys in (
        ("text_encoder", "文本编码器", ("textEncoder",)),
        # Rendering needs the *decoder*; the encoder alone is not enough (a
        # ComfyUI-shaped root can have video_vae_enc yet fail to decode).
        ("vae", "VAE", ("videoVaeDec",)),
    ):
        items = list(roles.get(role) or [])
        has_primary = any(item.get("isPrimary") for item in items)

        if len(roots) > 1 and items and not has_primary:
            elsewhere = sorted(
                {str(item.get("root") or "") for item in items if item.get("root")}
            )
            _add(
                issues,
                "V22_MODEL_ROOT_SCOPE",
                22,
                "block",
                f"模型根里没有{label}：引擎只从模型根读取，不会使用 {'、'.join(elsewhere)} 中的同名文件",
                field="model.checkpoint",
                hint=(
                    f"引擎按固定文件名从 {primary}\\"
                    f"{'text_encoders' if role == 'text_encoder' else 'vae'} 读取，"
                    "不递归子目录、也不跨根。把该文件复制或硬链接到模型根，"
                    "或把模型根直接指向含它的目录。"
                ),
                fix={
                    "kind": "openSettings",
                    "label": "打开模型路径设置",
                    "route": "#/settings/paths",
                },
            )
            continue

        # Doctor resolves the actual filename. When it says the role is missing
        # while the catalog lists files for it, the engine will not find them —
        # either because they sit in a subdirectory (the engine never recurses)
        # or because the name differs from the one it hardcodes. Distinguish the
        # two, and say what to move/rename: the hint must match the role, or a
        # text-encoder failure ends up advising a video-VAE filename.
        # Require *all* the keys to be false so a single-flag mapping change
        # cannot turn this into a false block.
        if doctor_known and has_primary and not any(doctor.get(k) for k in doctor_keys):
            dirs = ROLE_DIRS.get(role) or ()
            target = f"{primary}\\{dirs[0] if dirs else role}"

            # ``engineResolvable`` is set by the scan: primary root, file sitting
            # directly in the role directory. That is the only shape the engine
            # opens, so anything false is unreachable for this role.
            unreachable = sorted(
                (item for item in items if not item.get("engineResolvable")),
                key=lambda item: item["relPath"],
            )
            reachable = [item for item in items if item.get("engineResolvable")]

            if reachable:
                # Files sit exactly where the engine looks, but the engine opens
                # a *specific* filename. Compare against the names it hardcodes
                # instead of trusting doctor, which can be stale or disagree
                # about env-driven roots.
                expected = ENGINE_FIXED_ASSETS.get(role, ())
                if not expected or any(item["name"] in expected for item in reachable):
                    continue
                names = "、".join(f"`{item['name']}`" for item in reachable[:3])
                need = "、".join(f"`{name}`" for name in expected)
                _add(
                    issues,
                    "V22_MODEL_NAME_MISMATCH",
                    22,
                    "block",
                    f"引擎找不到它要的{label}：模型根里虽然有文件，但文件名不匹配",
                    field="model.checkpoint",
                    hint=(
                        f"`{target}` 下有 {names}，但引擎只按固定文件名打开，需要 {need}。"
                        "重命名或补上该文件即可；引擎不做模糊匹配。"
                    ),
                    fix={
                        "kind": "openSettings",
                        "label": "打开模型路径设置",
                        "route": "#/settings/paths",
                    },
                )
                continue

            if unreachable:
                # Every candidate is out of reach: say where, but do not single
                # one out (the wrong move leaves the user failing again).
                if len(unreachable) == 1:
                    where = unreachable[0]["relPath"]
                    hint = (
                        f"`{where}` 不在引擎的查找路径上（仅认 `{target}` 顶层）。"
                        f"把该文件移到 `{target}` 下再试。"
                    )
                else:
                    sample = "、".join(f"`{item['relPath']}`" for item in unreachable[:3])
                    more = f" 等 {len(unreachable)} 个" if len(unreachable) > 3 else ""
                    hint = (
                        f"该角色的文件都不在引擎的查找路径上（如 {sample}{more}）。"
                        f"引擎只认 `{target}` 顶层、按固定文件名查找，不递归子目录、也不跨根。"
                        f"把引擎需要的那一个放到 `{target}` 下再试。"
                    )
                message = f"引擎找不到它要的{label}：文件位置或文件名不符合引擎的查找规则"
            else:
                message = f"引擎找不到它要的{label}：模型根里没有这类文件"
                expected = ENGINE_FIXED_ASSETS.get(role, ())
                need = f"（它需要 `{expected[0]}`）" if expected else ""
                hint = (
                    f"把引擎需要的{label}放进 `{target}`{need}。"
                    "引擎按固定文件名查找，不递归子目录、也不跨根。"
                )
            _add(
                issues,
                "V22_MODEL_NAME_MISMATCH",
                22,
                "block",
                message,
                field="model.checkpoint",
                hint=hint,
                fix={
                    "kind": "openSettings",
                    "label": "打开模型路径设置",
                    "route": "#/settings/paths",
                },
            )


def _estimate_bytes(spec: dict[str, Any]) -> int:
    out = spec.get("output") or {}
    try:
        frames = int(out.get("frames") or 1)
    except (TypeError, ValueError, OverflowError):
        frames = 1
    if frames == 1:
        return 20 * 1024**2
    return int(max(10 * 1024**2, frames / 24.0 * 2 * 1024**2))


def _writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=str(path), prefix=".tela-probe-", delete=True):
            return True
    except (OSError, ValueError):
        return False


def _rule_output_dir(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    raw = str((spec.get("output") or {}).get("dir") or "").strip()
    if raw:
        try:
            target: Path | None = Path(raw).expanduser()
        except (OSError, ValueError, RuntimeError):
            _add(
                issues,
                "V23_OUTPUT_DIR",
                23,
                "block",
                "输出目录路径无效",
                field="output.dir",
                hint="换一个当前用户可写的目录。",
                fix={"kind": "openSettings", "label": "更换输出目录", "route": "#/settings/paths"},
            )
            return
    else:
        target = ctx.output_dir
    if target is None:
        return
    if not _writable(target):
        _add(
            issues,
            "V23_OUTPUT_DIR",
            23,
            "block",
            "输出目录不可写",
            field="output.dir",
            hint="换一个当前用户可写的目录。",
            fix={"kind": "openSettings", "label": "更换输出目录", "route": "#/settings/paths"},
        )
        return
    try:
        usage = shutil.disk_usage(target)
    except (OSError, ValueError):
        return
    estimate = _estimate_bytes(spec)
    if usage.free < estimate:
        _add(
            issues,
            "V23_OUTPUT_DIR",
            23,
            "block",
            f"磁盘剩余空间不足（需要约 {estimate // (1024**2)} MB）",
            field="output.dir",
            hint="清理磁盘或更换输出目录。",
        )
    elif usage.free < 2 * 1024**3:
        _add(
            issues,
            "V23_OUTPUT_DIR",
            23,
            "warn",
            "磁盘剩余空间低于 2 GB",
            field="output.dir",
            hint="长视频可能写满磁盘。",
        )


def _rule_window(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    memory = spec.get("memory") or {}
    try:
        frames = int(memory.get("windowFrames") or 0)
        overlap = int(memory.get("windowOverlap") or 0)
    except (TypeError, ValueError, OverflowError):
        return
    if frames > 0 and overlap >= frames:
        _add(
            issues,
            "V24_WINDOW_OVERLAP",
            24,
            "block",
            "window-overlap 必须小于 window-frames",
            field="memory.windowOverlap",
            hint=f"当前 window-frames={frames}，overlap={overlap}。",
            fix={"kind": "set", "label": "改为 1/3 窗口", "value": max(0, frames // 3)},
        )


def _rule_long_video(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    out = spec.get("output") or {}
    memory = spec.get("memory") or {}
    try:
        frames = int(out.get("frames") or 1)
        window = int(memory.get("windowFrames") or 0)
    except (TypeError, ValueError, OverflowError):
        return
    budget = str(memory.get("vramBudget") or "auto")
    if frames > 209 and window == 0 and budget in {"", "auto"}:
        _add(
            issues,
            "V25_LONG_VIDEO_VRAM",
            25,
            "warn",
            f"{frames} 帧长视频未开窗，显存风险较高",
            field="memory.windowFrames",
            hint="建议设置 window-frames / overlap，或选择 6–12 GB 预算。",
            fix={"kind": "set", "label": "启用 warmup:4:5 窗口", "value": 141},
        )


def _window_count(frames: int, window: int, overlap: int) -> int:
    """How many context windows tela will render for these settings.

    Mirrors the engine's plan: windows advance by ``window - overlap`` frames and
    the last one ends past the clip, so ``1 + ceil((frames - window) / step)``.
    """
    if window <= 0 or frames <= window:
        return 1
    step = max(1, window - overlap)
    return 1 + -((window - frames) // step)


def _prompt_beats(text: str) -> list[str]:
    """Split a prompt into per-window beats the way the engine does.

    ``||`` (or ``|``) only separates when whitespace surrounds it; otherwise tela
    keeps the whole prompt as one beat and tells the user to add spaces.
    """
    if not text.strip():
        return []
    parts = re.split(r"\s+\|\|?\s+", text)
    return [part for part in parts if part.strip()]


def window_plan(spec: dict[str, Any]) -> dict[str, Any] | None:
    """Windowed-render geometry for ``spec``, or None when windowing is off.

    The workbench shows this verbatim (window count, per-window time span, how
    many beats are already written), so the numbers cannot drift from what the
    engine will actually plan.
    """
    memory = spec.get("memory") or {}
    out = spec.get("output") or {}
    try:
        frames = int(out.get("frames") or 1)
        window = int(memory.get("windowFrames") or 0)
        overlap = int(memory.get("windowOverlap") or 0)
    except (TypeError, ValueError, OverflowError):
        return None
    if window <= 0:
        return None
    overlap = max(0, min(overlap, window - 1))
    windows = _window_count(frames, window, overlap)
    text = str((spec.get("prompt") or {}).get("text") or "")
    return {
        "windows": windows,
        "windowFrames": window,
        "overlap": overlap,
        "stepFrames": max(1, window - overlap),
        "frames": max(1, frames),
        "beats": len(_prompt_beats(text)),
    }


def _rule_window_prompt_beats(
    spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]
) -> None:
    """Every context window needs its own prompt beat.

    With one beat and N windows the engine feeds the *entire* prompt to each
    window, so every window re-renders the whole beat list - a 25 s multi-shot
    script comes back as the same sequence ~N times ("重复画面"), while when
    there are fewer beats than windows the last beat is reused for the rest.
    tela stays silent about the single-beat case, so the workbench has to say it.
    """
    plan = window_plan(spec)
    if plan is None:
        return
    windows = plan["windows"]
    if windows < 2:
        return
    if str(spec.get("mode") or "") == "storyboard":
        # 故事板 already gets one beat per shot from --shots.
        return
    beats = plan["beats"]
    if beats == windows:
        return
    if beats <= 1:
        message = f"分窗渲染 {windows} 个窗口，但提示词只有 {beats or 0} 段，每个窗口都会重绘整段"
        hint = (
            "同一段提示词在窗口间重复执行，成片容易出现重复画面。"
            f"用 ' || ' 把提示词拆成 {windows} 段（每窗一段），或把 window-frames 调大以减少窗口数。"
        )
    elif beats < windows:
        message = f"分窗渲染 {windows} 个窗口，但只有 {beats} 段提示词，最后一段会重复用于剩余窗口"
        hint = f"再补 {windows - beats} 段（用 ' || ' 分隔），让每个窗口各有自己的提示词。"
    else:
        message = f"提示词拆成了 {beats} 段，但只有 {windows} 个窗口，多出的 {beats - windows} 段会被忽略"
        hint = "把 ' || ' 段数降到窗口数，或调小 window-frames 让窗口数变多。"
    # No ``set`` fix: the only repair is rewriting the prompt, and a one-click
    # value would replace the user's script with a placeholder.
    _add(
        issues,
        "V28_WINDOW_PROMPT_BEATS",
        28,
        "warn",
        message,
        field="prompt.text",
        hint=hint,
    )


def _rule_output_name(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    from .command import default_output_path

    out = spec.get("output") or {}
    template = str(out.get("nameTemplate") or "").strip()
    explicit = str(out.get("name") or "").strip()
    if not template and not explicit:
        return
    if not str(out.get("dir") or "").strip():
        return
    if default_output_path(spec) is not None:
        return
    source = explicit or template
    _add(
        issues,
        "V29_OUTPUT_NAME_INVALID",
        29,
        "block",
        f"文件名模板渲染结果不可用：{source}",
        field="output.nameTemplate",
        hint="模板可用 {mode} / {seed} / {steps} / {frames} / {size} / {sampler}；不能含路径分隔符、.. 或 Windows 保留设备名。",
    )


def _rule_serve(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    if not ctx.serve_running:
        return
    _add(
        issues,
        "V26_SERVE_RUNNING",
        26,
        "warn",
        "tela serve 正在运行，本地渲染会争抢显存",
        hint="建议先停止 serve，或改为调用 serve API。",
        fix={"kind": "switchMode", "label": "查看服务", "route": "#/soon/serve"},
    )


def _rule_flags(spec: dict[str, Any], ctx: ValidationContext, issues: list[dict[str, Any]]) -> None:
    if not ctx.capabilities:
        return
    flags = set(ctx.capabilities.get("flags") or [])
    if not flags:
        return
    allowed = flags | {"--checkpoint"} | set(ctx.extra_allowed_flags)
    try:
        args = build_args(
            spec,
            prompt_path="<preview>/prompt.txt",
            negative_path="<preview>/prompt-neg.txt",
        )
    except (TypeError, ValueError, OverflowError):
        # ``build_args`` is meant to be total, but validation must never crash a
        # request because a passthrough section was malformed.
        return
    missing = sorted(
        {
            token
            for token in args
            if token.startswith("--") and token not in allowed and token not in HIDDEN_FLAGS
        }
    )
    for flag in missing:
        _add(
            issues,
            "V27_FLAG_UNSUPPORTED",
            27,
            "block",
            f"当前引擎不支持参数 {flag}",
            hint="升级 tela，或在参数面板移除该选项。",
        )
