"""ASCII stand-ins for the paths tela hands to ``ffprobe`` / ``ffmpeg``.

The engine's own file I/O is wide-char safe — ``--prompt @<中文路径>.txt``,
``--checkpoint`` and plain image decoding all work with Chinese paths (verified
against tela 0.5.18). What is *not* safe is anything the engine forwards to a
child process: reference media is probed with ``ffprobe`` and the render is
encoded by ``ffmpeg``, and those arguments are converted to the ANSI code page
on the way out. Any character outside ASCII is therefore lost::

    tela: media: ffprobe failed (status 1)
    tela: ffmpeg: WriteFile failed (win32 error 109)

``plan()`` closes that gap without touching the engine: media inputs are
hard-linked (same volume, free) or copied into a per-job workspace whose
absolute path is pure ASCII, the render is pointed at an ASCII ``-o`` target,
and ``finalize()`` moves the finished file to the name and directory the user
actually asked for.

ASCII paths never build a workspace, so the common case keeps the exact argv it
always had.
"""

from __future__ import annotations

import copy
import logging
import os
import shutil
import time
from pathlib import Path
from typing import Any, Callable, Iterable

from .media import MEDIA_EXTS

log = logging.getLogger(__name__)

WORKSPACE_DIR = "alias"
# A job can sit in the queue for a long while, so nothing here is pruned by age
# alone — only entries whose job record is gone (or whose job never made it to
# the index) are treated as crash leftovers.
PRUNE_MIN_AGE_S = 3600.0
_MAX_SUFFIX = 12


class AliasError(RuntimeError):
    """A non-ASCII path could not be mapped onto an ASCII stand-in."""


def is_ascii(text: str) -> bool:
    return all(ord(char) < 128 for char in str(text))


def engine_paths(spec: dict[str, Any]) -> list[str]:
    """Every spec path that reaches ffprobe / ffmpeg (or the encoder's output)."""
    paths: list[str] = []
    for ref in spec.get("refs") or []:
        if isinstance(ref, dict):
            paths.append(str(ref.get("path") or ""))
    paths.append(str(spec.get("firstFrame") or ""))
    paths.append(str(spec.get("lastFrame") or ""))
    audio = spec.get("audio") or {}
    if str(audio.get("mode") or "") == "file":
        paths.append(str(audio.get("path") or ""))
    # Canvas and mask are composited by the same encoder path as a render.
    inpaint = spec.get("inpaint") or {}
    paths.append(str(inpaint.get("canvas") or ""))
    paths.append(str(inpaint.get("mask") or ""))
    return [item for item in paths if item]


def needed(spec: dict[str, Any], destination: str | None) -> bool:
    if destination and not is_ascii(destination):
        return True
    return any(not is_ascii(item) for item in engine_paths(spec))


# -- workspace -----------------------------------------------------------
def _writable(directory: Path) -> bool:
    probe = directory / f".probe-{os.getpid()}-{time.time_ns()}"
    try:
        probe.write_bytes(b"")
    except OSError:
        return False
    try:
        probe.unlink()
    except OSError:  # pragma: no cover - the probe file is ours
        pass
    return True


def default_candidates() -> list[Path]:
    """Places that are ASCII even when the user's profile name is not.

    ``%ProgramData%`` matters: a frozen build lives under
    ``%LOCALAPPDATA%\\TelaStudio`` and the model/output defaults under the user
    profile, so on a machine whose profile name is Chinese *every* app-owned
    path is non-ASCII. ``C:\\ProgramData`` is the only ASCII, machine-wide,
    standard-user-writable place left.
    """
    candidates: list[Path] = []
    try:
        from . import paths

        candidates.append(paths.data_root() / WORKSPACE_DIR)
        app_id = paths.APP_ID
    except Exception:  # pragma: no cover - import cycle guard
        app_id = "TelaStudio"
    for name in ("ProgramData", "PROGRAMDATA"):
        value = os.environ.get(name)
        if value:
            candidates.append(Path(value) / app_id / WORKSPACE_DIR)
            break
    for name in ("TEMP", "TMP"):
        value = os.environ.get(name)
        if value:
            candidates.append(Path(value) / f"{app_id}-{WORKSPACE_DIR}")
            break
    return candidates


def scratch_root(candidates: Iterable[Path] | None = None) -> Path | None:
    """First candidate that is both pure ASCII and actually writable."""
    for candidate in candidates if candidates is not None else default_candidates():
        try:
            if not is_ascii(str(candidate)):
                continue
            candidate.mkdir(parents=True, exist_ok=True)
        except OSError:
            continue
        if _writable(candidate):
            return candidate
    return None


class AliasPlan:
    """One job's ASCII workspace plus the spec rewritten to point into it."""

    def __init__(self, workspace: Path, destination: str | None) -> None:
        self.workspace = workspace
        self.spec: dict[str, Any] = {}
        self.output: str | None = None
        self._destination = destination
        self._output_aliased = False
        self._linked: dict[str, str] = {}
        self._count = 0
        self._warned_suffix = False

    # -- paths -----------------------------------------------------------
    def alias(self, source: str) -> str:
        """ASCII path for ``source``; keys off the original so repeats share."""
        if not source or is_ascii(source):
            return source
        known = self._linked.get(source)
        if known:
            return known
        src = Path(os.path.expandvars(os.path.expanduser(source)))
        if not src.is_file():
            raise AliasError(f"素材文件不存在或不可读：{source}")
        suffix = src.suffix
        if not is_ascii(suffix) or len(suffix) > _MAX_SUFFIX:
            if not self._warned_suffix:
                log.info("dropping non-ASCII extension of %s for the alias", source)
                self._warned_suffix = True
            suffix = ""
        self._count += 1
        target = self.workspace / f"in-{self._count}{suffix}"
        try:
            # Same volume: a hard link costs nothing and cannot go stale.
            os.link(src, target)
        except OSError:
            try:
                shutil.copyfile(src, target)
            except OSError as exc:
                raise AliasError(f"无法为 {source} 创建 ASCII 别名：{exc}") from exc
        self._linked[source] = str(target)
        return str(target)

    def alias_output(self, destination: str | None) -> str | None:
        if not destination:
            return None
        if is_ascii(destination):
            return destination
        suffix = Path(destination).suffix
        if not is_ascii(suffix) or len(suffix) > _MAX_SUFFIX:
            suffix = ".mp4"
        self._output_aliased = True
        return str(self.workspace / f"out{suffix}")

    @property
    def record(self) -> dict[str, Any] | None:
        """What the job snapshot needs to finalise and clean up later."""
        if not self._output_aliased and not self._linked:
            return None
        return {
            "root": str(self.workspace),
            "output": self.output if self._output_aliased else None,
            "destination": self._destination if self._output_aliased else None,
            "inputs": len(self._linked),
        }


def _discard(workspace: Path) -> None:
    try:
        shutil.rmtree(workspace, ignore_errors=True)
    except OSError:  # pragma: no cover - ignore_errors already swallows these
        pass


def plan(
    spec: dict[str, Any],
    *,
    job_id: str,
    destination: str | None,
    root: Path | None,
) -> AliasPlan | None:
    """Rewrite every encoder-facing path, or return ``None`` when all are ASCII."""
    if not needed(spec, destination):
        return None
    if root is None:
        raise AliasError(
            "找不到可写的纯 ASCII 临时目录，中文素材路径无法兼容。"
            "请把数据目录或设置里的输出目录改到纯英文路径后重试。"
        )
    workspace = Path(root) / str(job_id)
    try:
        workspace.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise AliasError(f"无法创建临时目录 {workspace}：{exc}") from exc

    alias = AliasPlan(workspace, destination)
    try:
        rewritten = copy.deepcopy(spec)
        for ref in rewritten.get("refs") or []:
            if isinstance(ref, dict) and ref.get("path"):
                ref["path"] = alias.alias(str(ref["path"]))
        for key in ("firstFrame", "lastFrame"):
            if rewritten.get(key):
                rewritten[key] = alias.alias(str(rewritten[key]))
        audio = rewritten.get("audio") or {}
        if str(audio.get("mode") or "") == "file" and audio.get("path"):
            audio["path"] = alias.alias(str(audio["path"]))
        inpaint = rewritten.get("inpaint") or {}
        for key in ("canvas", "mask"):
            if inpaint.get(key):
                inpaint[key] = alias.alias(str(inpaint[key]))
        alias.spec = rewritten
        alias.output = alias.alias_output(destination)
    except AliasError:
        _discard(workspace)
        raise
    except Exception as exc:  # pragma: no cover - defensive
        _discard(workspace)
        raise AliasError(f"无法准备 ASCII 别名：{exc}") from exc
    return alias


# -- lifecycle -----------------------------------------------------------
def _move(source: Path, target: Path) -> None:
    try:
        os.replace(source, target)
    except OSError:
        # Different volumes: ``os.replace`` cannot cross them.
        shutil.copy2(source, target)
        source.unlink()


def finalize(record: dict[str, Any] | None) -> tuple[Path | None, Path | None]:
    """Move the aliased render to the user's destination.

    Returns ``(final, leftover)``: the finished file in its real home, or the
    file still inside the workspace when the move failed (the caller must then
    report it and keep the workspace).
    """
    if not record:
        return None, None
    destination = str(record.get("destination") or "")
    workspace = Path(str(record.get("root") or ""))
    if not destination or not workspace.is_dir():
        return None, None

    expected = Path(str(record.get("output") or ""))
    produced: list[Path] = []
    if expected.is_file():
        produced.append(expected)
    else:
        produced = [
            item
            for item in workspace.iterdir()
            if item.is_file() and item.suffix.lower() in MEDIA_EXTS
        ]
    if not produced:
        return None, None
    produced.sort(key=lambda item: _size(item), reverse=True)

    target = Path(destination)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log.warning("cannot create output directory %s: %s", target.parent, exc)
        return None, produced[0]
    try:
        _move(produced[0], target)
    except OSError as exc:
        log.warning("cannot move %s to %s: %s", produced[0], target, exc)
        return None, produced[0]
    # More than one artefact only happens for engines that write a sequence;
    # keeping the siblings next to the primary is better than deleting them.
    for index, extra in enumerate(produced[1:], start=2):
        try:
            _move(extra, target.with_name(f"{target.stem}-{index}{extra.suffix}"))
        except OSError:  # pragma: no cover - best effort
            log.debug("could not keep extra artefact %s", extra, exc_info=True)
    return target, None


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def cleanup(record: dict[str, Any] | None, job_id: str) -> None:
    if not record:
        return
    workspace = Path(str(record.get("root") or ""))
    # Only ever remove our own ``<scratch>/<job id>`` directory.
    if workspace.name != str(job_id) or not workspace.is_dir():
        return
    _discard(workspace)


def prune(root: Path | None, is_live: Callable[[str], bool]) -> int:
    """Drop workspaces whose job no longer exists (crash leftovers)."""
    if root is None or not root.is_dir():
        return 0
    removed = 0
    now = time.time()
    for item in root.iterdir():
        if not item.is_dir():
            continue
        try:
            age = now - item.stat().st_mtime
        except OSError:
            continue
        if age < PRUNE_MIN_AGE_S:
            continue
        try:
            live = is_live(item.name)
        except Exception:  # pragma: no cover - defensive
            live = True
        if live:
            continue
        _discard(item)
        removed += 1
    return removed
