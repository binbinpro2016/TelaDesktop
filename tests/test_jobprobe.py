from __future__ import annotations

from app.jobprobe import classify_line, parse_progress


def test_parses_step_fraction() -> None:
    result = parse_progress("step 12/25  1.8it/s")
    assert result is not None
    assert result["step"] == 12
    assert result["total"] == 25
    assert result["pct"] == 48.0
    assert result["phase"] == "sampling"


def test_parses_frame_fraction() -> None:
    result = parse_progress("[frame 30/73] 0.42s/frame")
    assert result is not None
    assert result["step"] == 30
    assert result["total"] == 73
    assert result["pct"] == 41.1
    assert result["phase"] == "rendering"


def test_parses_percent_line() -> None:
    result = parse_progress("decoding 65%")
    assert result is not None
    assert result["pct"] == 65.0


def test_returns_none_when_unknown() -> None:
    assert parse_progress("loading checkpoint…") is None
    assert parse_progress("") is None


def test_never_exceeds_full() -> None:
    result = parse_progress("step 30/25")
    assert result is not None
    assert result["pct"] == 100.0


def test_zero_total_is_ignored() -> None:
    assert parse_progress("step 1/0") is None


def test_classify_line_levels() -> None:
    assert classify_line("error: CUDA out of memory") == "error"
    assert classify_line("WARN: falling back to fp16") == "warn"
    assert classify_line("step 3/25") == "info"


def test_classify_debug() -> None:
    assert classify_line("debug: tensor shape [1, 3, 512, 512]") == "debug"


def test_classify_traceback_is_error() -> None:
    assert classify_line("Traceback (most recent call last):") == "error"


def test_empty_line_is_info() -> None:
    assert classify_line("") == "info"


# --- samples taken from a real tela 0.4.27 HUD run (2026-12-08) ----------
def test_parses_real_hud_step_line() -> None:
    # The HUD redraws a box-drawn frame with ``step n/m``; ANSI is stripped by
    # the runner before this sees the line.
    result = parse_progress("▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀  step 3/4   ████████████▓▒░    22.8 s / ~34 s")
    assert result is not None
    assert result["step"] == 3
    assert result["total"] == 4
    assert result["pct"] == 75.0
    assert result["phase"] == "sampling"


def test_real_loading_and_timing_lines_are_not_fake_progress() -> None:
    # ``auto`` preview on a pipe prints these but no step counter; they must
    # keep the UI on elapsed-time mode instead of inventing a percentage.
    assert parse_progress("░▒▓█ loading    ▒░······················   7/50 blocks · 6.2 s / ~8 s") is None
    assert parse_progress("stages prompt_ms=9538.3 sample_ms=13827.3 decode_ms=523.3") is None
    assert parse_progress("render · render · 3.0 s at 0.10 MP · 7.9 s per output second") is None
    assert parse_progress("done 4/4   ████████████████████████    23.8 s") is None

