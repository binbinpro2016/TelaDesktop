"""Parse tela's progress lines.

The upstream tool does not promise a machine-readable progress stream, so this
module is deliberately conservative: it only reports a percentage when it can
read an explicit ``step n/m``, ``frame n/m`` or ``NN %`` token. Anything else
returns ``None`` so the UI shows elapsed time instead of a fake bar.
"""

from __future__ import annotations

import re
from typing import Any

_STEP_RE = re.compile(r"\bstep\s+(\d+)\s*/\s*(\d+)", re.I)
_FRAME_RE = re.compile(r"\bframe\s+(\d+)\s*/\s*(\d+)", re.I)
_PERCENT_RE = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*%")

_ERROR_HINTS = (
    "error",
    "traceback",
    "exception",
    "failed",
    "failure",
    "fatal",
    " oom",
    "out of memory",
    "abort",
)
_WARN_HINTS = ("warn", "warning", "deprecated")
_DEBUG_HINTS = ("debug", "trace:", "verbose")

# Stage lines observed from real tela 0.4.27 output. They carry no percentage;
# they only let the queue label what the job is doing during the long stretch
# before the first ``step n/m`` line.
_STAGE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("loading", re.compile(r"\bloading\b|self-contained|weights\b|resident \(", re.I)),
    ("encoding", re.compile(r"^text_encoder\b|\bstages\b.*prompt_ms|\bencode\b.*\bms\b|text_weights\b", re.I)),
    ("decoding", re.compile(r"\bdecode video_vae\b|\bdecode_ms\b", re.I)),
    ("saving", re.compile(r"^saved\b|\b→ .*\.(mp4|png|webm)\b", re.I)),
)


def stage_of(line: str) -> str | None:
    """Best-effort phase for a line without a step/percentage token."""
    text = str(line or "")
    if not text.strip():
        return None
    for phase, pattern in _STAGE_PATTERNS:
        if pattern.search(text):
            return phase
    return None


def _pct(step: int, total: int) -> float:
    if total <= 0:
        return 100.0
    value = step / total * 100.0
    return round(min(100.0, max(0.0, value)), 1)


def parse_progress(line: str) -> dict[str, Any] | None:
    """Return ``{step, total, pct, phase}`` or ``None`` when not a progress line."""
    text = str(line or "")
    if not text.strip():
        return None

    match = _STEP_RE.search(text)
    if match:
        total = int(match.group(2))
        if total <= 0:
            return None
        step = int(match.group(1))
        return {"step": step, "total": total, "pct": _pct(step, total), "phase": "sampling"}

    match = _FRAME_RE.search(text)
    if match:
        total = int(match.group(2))
        if total <= 0:
            return None
        step = int(match.group(1))
        return {"step": step, "total": total, "pct": _pct(step, total), "phase": "rendering"}

    match = _PERCENT_RE.search(text)
    if match:
        try:
            value = float(match.group(1))
        except ValueError:
            return None
        if value < 0 or value > 1000:
            return None
        return {
            "step": None,
            "total": None,
            "pct": round(min(100.0, value), 1),
            "phase": "rendering",
        }

    return None


def classify_line(line: str) -> str:
    """Best-effort level for one log line: error / warn / debug / info."""
    text = str(line or "").lower()
    if not text.strip():
        return "info"
    if any(hint in text for hint in _ERROR_HINTS):
        return "error"
    if any(hint in text for hint in _WARN_HINTS):
        return "warn"
    if any(hint in text for hint in _DEBUG_HINTS):
        return "debug"
    return "info"
