from __future__ import annotations

from app.estimate import estimate_job, format_seconds


def _spec(frames: int = 73, width: int = 1280, height: int = 704, steps: int = 25, prefer: str = "w4a8") -> dict:
    return {
        "output": {"frames": frames, "width": width, "height": height, "seed": 1},
        "sampling": {"steps": steps},
        "quant": {"dit": prefer},
    }


def test_estimate_scales_with_frames() -> None:
    short = estimate_job(_spec(frames=73))
    long = estimate_job(_spec(frames=158))
    assert short["vramPeakMb"] > 0 and short["seconds"] > 0
    assert long["seconds"] > short["seconds"]
    assert long["vramPeakMb"] >= short["vramPeakMb"]


def test_estimate_scales_with_steps_and_pixels() -> None:
    base = estimate_job(_spec())
    slower = estimate_job(_spec(steps=50))
    bigger = estimate_job(_spec(width=1920, height=1080))
    assert slower["seconds"] > base["seconds"]
    assert bigger["seconds"] > base["seconds"]
    assert bigger["vramPeakMb"] > base["vramPeakMb"]


def test_estimate_precision_changes_weights() -> None:
    low = estimate_job(_spec(prefer="w4a4"))
    high = estimate_job(_spec(prefer="bf16"))
    assert high["vramPeakMb"] > low["vramPeakMb"]


def test_estimate_flags_overflow_against_limit() -> None:
    tiny = estimate_job(_spec(), vram_limit_mb=4096)
    assert tiny["level"] in {"tight", "block"}
    assert any("显存" in note for note in tiny["notes"])

    huge = estimate_job(_spec(), vram_limit_mb=98304)
    assert huge["level"] == "ok"


def test_estimate_always_mentions_it_is_an_estimate() -> None:
    result = estimate_job(_spec())
    assert any("估算" in note for note in result["notes"])
    assert result["basis"]["frames"] == 73


def test_estimate_survives_garbage() -> None:
    result = estimate_job({"output": {"frames": "x", "width": None}, "sampling": {}, "quant": {}})
    assert result["vramPeakMb"] > 0
    assert result["seconds"] > 0


def test_unsupported_gpu_downgrades_the_level() -> None:
    """A 2070 SUPER has the VRAM but not the architecture (issue #1, P2).

    Grading on memory alone reported ``ok`` on an sm_75 card, which reads as
    "almost enough" instead of "cannot run at all".
    """
    roomy = estimate_job(_spec(), vram_limit_mb=8192)
    assert roomy["level"] == "ok"

    blocked = estimate_job(_spec(), vram_limit_mb=8192, gpu_supported=False)
    assert blocked["level"] == "block"
    assert any("架构" in note for note in blocked["notes"])
    # The numbers are still reported: they stay useful for comparison.
    assert blocked["vramPeakMb"] == roomy["vramPeakMb"]
    assert blocked["seconds"] == roomy["seconds"]


def test_supported_gpu_keeps_the_memory_grade() -> None:
    """``gpu_supported=True``/``None`` must not change the existing behaviour."""
    for supported in (True, None):
        result = estimate_job(_spec(), vram_limit_mb=4096, gpu_supported=supported)
        assert result["level"] in {"tight", "block"}
        assert not any("架构" in note for note in result["notes"])


def test_format_seconds() -> None:
    assert format_seconds(9) == "9s"
    assert format_seconds(204) == "3m24s"
    assert format_seconds(3700) == "1h01m"
