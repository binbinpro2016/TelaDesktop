"""Map a failed render into an actionable Chinese diagnosis.

The engine reports failures as free text on stdout/stderr, so this module keeps
an ordered list of (code, message, hint, matchers) and returns the first match.
``detail`` always keeps the tail of the raw log so the user can expand it.
"""

from __future__ import annotations

from typing import Any

DETAIL_LIMIT = 4000

# Exit codes that mean "someone stopped us", not "we broke".
CANCELLED_CODES = {130, 143, 3221225786, -1073741510}

Rule = tuple[str, str, str, tuple[str, ...]]


def _rule(
    code: str,
    message: str,
    hint: str,
    patterns: tuple[str, ...],
) -> Rule:
    return code, message, hint, patterns


RULES: tuple[Rule, ...] = (
    _rule(
        "JOB_OOM",
        "显存不足，渲染被中断",
        "降低分辨率或帧数，启用窗口（window-frames / overlap），或把 vram-budget 调到更低的档位。",
        ("out of memory", "cuda oom", "outofmemory", "cublas_status_alloc_failed"),
    ),
    _rule(
        "JOB_DISK_FULL",
        "磁盘空间不足",
        "清理输出盘或换一个输出目录；长视频单次可能写入数十 GB。",
        ("no space left", "errno 28", "disk full", "not enough space", "磁盘空间不足"),
    ),
    _rule(
        "JOB_PERMISSION",
        "文件或目录权限被拒绝",
        "换一个有写权限的输出目录，或把杀毒软件 / 文件夹保护的拦截排除。",
        ("permission denied", "permissionerror", "access is denied", "winerror 5", "拒绝访问"),
    ),
    # The engine resolves VAE / text encoder by a hard-coded filename inside
    # ``<models>/vae`` and ``<models>/text_encoders``, so a model root that only
    # borrows another tool's tree (ComfyUI, A1111, ...) fails here even though
    # the files visibly exist under a different name or quantisation. Keep this
    # ahead of JOB_MODEL_MISSING so the hint can say that.
    _rule(
        "JOB_VAE_MISSING",
        "缺少引擎要求的视频 VAE",
        "引擎只认模型根 vae 目录下它期望的那一档 VAE 文件；"
        "把对应文件放进 <模型根>/vae，或把模型根换到已含该文件的目录。"
        "复用 ComfyUI 目录时通常缺这一档量化版本。",
        ("vae decoder not found", "vae encoder not found", "video vae not found", "audio vae not found"),
    ),
    _rule(
        "JOB_TEXT_ENCODER_MISSING",
        "缺少引擎要求的文本编码器",
        "把引擎期望的文本编码器放进 <模型根>/text_encoders，或把模型根换到已含该文件的目录。",
        ("text encoder not found", "tokenizer not found", "text_encoder not found"),
    ),
    _rule(
        "JOB_MODEL_MISSING",
        "找不到所需模型文件",
        "在「设置 → 路径」确认模型根，并确认文件名与 checkpoint / LoRA / VAE 选择一致。"
        "裸文件名只会在模型根对应的角色目录下解析，不会递归子目录。",
        (
            "checkpoint not found",
            "lora not found",
            "refmod not found",
            "model not found",
            "missing model",
            "cannot find model",
            "no such file",
            "找不到模型",
        ),
    ),
    _rule(
        "JOB_GPU_UNSUPPORTED",
        "当前 GPU 架构不受支持",
        "tela 只支持 sm_86 / sm_89 / sm_120 / sm_121（RTX 30/40/50）。Turing、A100、H100 会被直接拒绝。",
        ("compute capability", "not supported", "unsupported gpu", "sm_arch"),
    ),
    _rule(
        "JOB_DRIVER_OLD",
        "驱动版本过旧",
        "升级 NVIDIA 驱动到支持 CUDA 12.8 及以上的版本后重试。",
        ("driver version is insufficient", "cuda driver version", "driver too old", "驱动版本"),
    ),
    _rule(
        "JOB_FFMPEG_MISSING",
        "找不到 ffmpeg / ffprobe",
        "把 ffmpeg.exe / ffprobe.exe 放进系统 PATH（或在启动应用前把所在目录加到 PATH），然后重启应用。",
        ("ffmpeg not found", "ffprobe not found", "ffmpeg: not found", "找不到 ffmpeg"),
    ),
    _rule(
        "JOB_WEIGHTS_CORRUPT",
        "模型权重损坏或格式不匹配",
        "重新下载该 .safetensors；如果是自己量化的产物，确认量化格式与架构匹配。",
        # Never match the bare word ``safetensors``: every "…not found: x.safetensors"
        # path ends with it, which turned every missing-file failure into a bogus
        # corruption report. Only match corruption-shaped phrases.
        (
            "invalid header",
            "safetensors: ",
            "safetensors error",
            "unexpected end of file",
            "checksum mismatch",
            "权重损坏",
        ),
    ),
    _rule(
        "JOB_BAD_ARGUMENT",
        "命令行参数被引擎拒绝",
        "用「命令预览」对照一次上游 flag；上游升级后部分参数名可能已变更。",
        ("unexpected argument", "unrecognized arguments", "unknown argument", "invalid value", "error: argument"),
    ),
)


def _tail(text: str) -> str:
    raw = str(text or "")
    if len(raw) <= DETAIL_LIMIT:
        return raw
    return raw[-DETAIL_LIMIT:]


def diagnose(exit_code: int | None, log_tail: str) -> dict[str, Any]:
    """Return ``{code, message, detail, hint}`` for one finished process."""
    code_int = -1 if exit_code is None else int(exit_code)
    detail = _tail(log_tail)

    if code_int in CANCELLED_CODES:
        return {
            "code": "JOB_CANCELLED",
            "message": "任务已取消",
            "detail": detail,
            "hint": "",
        }

    lowered = str(log_tail or "").lower()
    for code, message, hint, patterns in RULES:
        if any(pattern in lowered for pattern in patterns):
            return {"code": code, "message": message, "detail": detail, "hint": hint}

    return {
        "code": "JOB_FAILED",
        "message": f"渲染失败（退出码 {code_int}）",
        "detail": detail,
        "hint": "展开原始日志查看最后几行；常见原因是显存、模型路径或参数不匹配。",
    }


def engine_missing() -> dict[str, Any]:
    return {
        "code": "JOB_ENGINE_MISSING",
        "message": "没有可用的 tela 引擎",
        "detail": "",
        "hint": "在「设置 → 引擎」安装或链接一个可用版本后再运行。",
    }


def engine_unavailable(detail: str = "") -> dict[str, Any]:
    return {
        "code": "JOB_ENGINE_UNAVAILABLE",
        "message": "无法启动 tela 引擎",
        "detail": _tail(detail),
        "hint": "检查引擎文件是否完整，或在「设置 → 引擎」重新校验。",
    }
