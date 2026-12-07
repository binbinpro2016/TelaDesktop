"""Serial render queue: one process at a time, cancellable, fully logged.

Windows specifics that matter here:

* the child is started with ``CREATE_NO_WINDOW`` so a windowed build never
  flashes a console;
* it is placed in a Job Object, so cancelling kills the whole process tree
  (tela may spawn helpers) instead of just the parent;
* if the Job Object cannot be created we fall back to ``taskkill /T /F``.

Progress is only reported when :mod:`app.jobprobe` can read an explicit step,
frame or percentage token. Otherwise the job shows elapsed time only.
"""

from __future__ import annotations

import ctypes
import calendar
import logging
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .command import build_args, default_output_path, format_command_line
from .diagnose import diagnose, engine_missing, engine_unavailable
from .events import EventBus
from .jobs import JobError, JobStore
from .jobprobe import classify_line, parse_progress
from .spec import prepare_spec
from .validate import ValidationContext, summarize, validate_spec

log = logging.getLogger(__name__)

CREATE_NO_WINDOW = 0x08000000
LOG_FLUSH_INTERVAL = 0.1
LOG_BATCH_MAX = 40
PROGRESS_MIN_INTERVAL = 0.25
CANCEL_GRACE_S = 3.0
TASKKILL_GRACE_S = 2.0
ARTIFACT_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".png", ".jpg", ".jpeg", ".webp", ".wav", ".flac"}


class _JobObject:
    """Thin wrapper over a Windows Job Object; a no-op elsewhere."""

    def __init__(self) -> None:
        self._handle: Any = None
        if sys.platform != "win32":
            return
        try:
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.CreateJobObjectW(None, None)
            if handle:
                self._handle = handle
                self._kernel32 = kernel32
        except Exception:  # pragma: no cover - defensive
            self._handle = None

    @property
    def available(self) -> bool:
        return self._handle is not None

    def assign(self, pid: int) -> bool:
        if not self._handle:
            return False
        try:
            # PROCESS_SET_QUOTA | PROCESS_TERMINATE
            process = self._kernel32.OpenProcess(0x0100 | 0x0001, False, int(pid))
            if not process:
                return False
            try:
                return bool(self._kernel32.AssignProcessToJobObject(self._handle, process))
            finally:
                self._kernel32.CloseHandle(process)
        except Exception:  # pragma: no cover - defensive
            return False

    def terminate(self) -> bool:
        if not self._handle:
            return False
        try:
            return bool(self._kernel32.TerminateJobObject(self._handle, 1))
        except Exception:  # pragma: no cover - defensive
            return False

    def close(self) -> None:
        if not self._handle:
            return
        try:
            self._kernel32.CloseHandle(self._handle)
        except Exception:  # pragma: no cover - defensive
            pass
        finally:
            self._handle = None


def _taskkill(pid: int) -> None:
    if sys.platform != "win32":
        return
    try:
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(pid)],
            creationflags=CREATE_NO_WINDOW,
            capture_output=True,
            timeout=TASKKILL_GRACE_S + 3,
        )
    except (OSError, subprocess.SubprocessError):
        pass


class JobRunner:
    """Runs one render at a time from a FIFO of queued jobs."""

    def __init__(
        self,
        *,
        store: JobStore,
        bus: EventBus,
        engine_provider: Callable[[], dict[str, Any] | None],
        env_provider: Callable[[], dict[str, str]] | None = None,
        output_dir_provider: Callable[[], Path] | None = None,
        validation_context_provider: Callable[[], ValidationContext] | None = None,
    ) -> None:
        self.store = store
        self.bus = bus
        self._engine_provider = engine_provider
        self._env_provider = env_provider or (lambda: {})
        self._output_dir_provider = output_dir_provider or (lambda: Path.cwd())
        self._validation_context_provider = validation_context_provider

        self._queue: queue.Queue[str | None] = queue.Queue()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._process: subprocess.Popen[str] | None = None
        self._job_object: _JobObject | None = None
        self._current: str | None = None
        self._cancel_requested = threading.Event()
        self._stopping = False

    # -- lifecycle -------------------------------------------------------
    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stopping = False
            self._thread = threading.Thread(target=self._worker, name="job-runner", daemon=True)
            self._thread.start()

    def shutdown(self, *, timeout: float = 10.0) -> None:
        self._stopping = True
        job_id = self._current
        if job_id:
            try:
                self.cancel(job_id)
            except JobError:
                pass
        self._queue.put(None)
        thread = self._thread
        if thread:
            thread.join(timeout=timeout)

    # -- public operations -----------------------------------------------
    def submit(self, spec: dict[str, Any], *, title: str = "", extra_args: list[str] | None = None) -> dict[str, Any]:
        prepared, _notices = prepare_spec(spec)
        self._assert_runnable(prepared)

        output_path = default_output_path(prepared)
        prompt_path = "<pending>"
        job_id = self.store.create(
            prepared,
            title=title,
            argv=[],
            display="",
            output_path=output_path,
        )["id"]
        # Recompute the argv with the real job asset paths, then persist it.
        root = self.store.job_dir(job_id)
        prompt_path = str(root / "assets" / "prompt.txt")
        negative_path = str(root / "assets" / "prompt-neg.txt")
        argv = ["tela.exe", *build_args(
            prepared,
            prompt_path=prompt_path,
            negative_path=negative_path,
            output_path=output_path,
        )]
        if extra_args:
            argv.extend(extra_args)
        job = self.store.update_plan(job_id, argv=argv, display=format_command_line(argv))
        self.bus.publish(
            "job.created",
            {"jobId": job_id, "status": "queued", "mode": job["mode"], "createdAt": job["createdAt"]},
        )
        self.start()
        self._queue.put(job_id)
        return job

    def cancel(self, job_id: str) -> dict[str, Any]:
        job = self.store.get(job_id)
        if job["status"] == "queued":
            cancelled = self.store.cancel(job_id)
            self.bus.publish("job.cancelled", {"jobId": job_id, "durationS": cancelled.get("durationS")})
            return cancelled
        if job["status"] != "running":
            raise JobError("任务已结束，无法取消", "JOB_NOT_CANCELLABLE")

        self._cancel_requested.set()
        process = self._process
        job_object = self._job_object
        pid = job.get("pid") or (process.pid if process else None)

        killed = False
        if job_object is not None and job_object.available:
            killed = job_object.terminate()
        if not killed and process is not None:
            try:
                process.terminate()
                killed = True
            except OSError:
                killed = False
        if not killed and pid:
            _taskkill(int(pid))
            killed = True

        if process is not None:
            try:
                process.wait(timeout=CANCEL_GRACE_S)
            except subprocess.TimeoutExpired:
                if pid:
                    _taskkill(int(pid))
                try:
                    process.wait(timeout=TASKKILL_GRACE_S)
                except subprocess.TimeoutExpired:
                    log.warning("job %s did not exit after taskkill", job_id)
        log.info("cancel requested for job %s (killed=%s)", job_id, killed)
        return self.store.get(job_id)

    def retry(self, job_id: str) -> dict[str, Any]:
        original = self.store.get(job_id)
        spec = original.get("spec") or {}
        if not isinstance(spec, dict) or not spec:
            raise JobError("原任务没有可复用的 Spec", "JOB_SPEC_MISSING")
        return self.submit(spec, title=original.get("title") or "")

    def active_job_id(self) -> str | None:
        return self._current

    # -- internals --------------------------------------------------------
    def _assert_runnable(self, spec: dict[str, Any]) -> None:
        if self._validation_context_provider is None:
            return
        try:
            context = self._validation_context_provider()
        except Exception as exc:
            # Fail closed: if we cannot build the validation context we must not
            # pretend the spec is runnable. Silently skipping the gate once hid a
            # mis-wired provider and let a blocked spec through.
            log.warning("validation context unavailable, refusing to enqueue: %s", exc)
            raise JobError(
                "无法完成运行前校验",
                "JOB_VALIDATION_UNAVAILABLE",
                str(exc),
            ) from exc
        issues = validate_spec(spec, context)
        summary = summarize(issues)
        if summary["block"]:
            blockers = [issue for issue in issues if issue.get("level") == "block"]
            detail = "；".join(f"{item['code']}: {item['message']}" for item in blockers[:3])
            raise JobError("校验未通过，无法开始生成", "JOB_SPEC_BLOCKED", detail)

    def _worker(self) -> None:
        while True:
            try:
                job_id = self._queue.get(timeout=0.5)
            except queue.Empty:
                if self._stopping:
                    return
                continue
            if job_id is None:
                return
            try:
                self._run_one(job_id)
            except Exception:  # pragma: no cover - defensive
                log.exception("job %s crashed the worker", job_id)
                try:
                    self.store.finish(
                        job_id,
                        "failed",
                        exit_code=None,
                        error={
                            "code": "JOB_INTERNAL",
                            "message": "任务执行过程异常",
                            "detail": "",
                            "hint": "查看应用日志后重试。",
                        },
                    )
                except JobError:
                    pass
            finally:
                self._current = None
                self._process = None
                if self._job_object is not None:
                    self._job_object.close()
                    self._job_object = None

    def _run_one(self, job_id: str) -> None:
        self._cancel_requested = threading.Event()
        self._current = job_id

        engine = self._engine_provider()
        if not engine or not engine.get("exePath"):
            self._fail(job_id, engine_missing())
            return

        job = self.store.get(job_id)
        # The stored argv starts with the *display* engine name ("tela.exe"), so
        # drop the first token and run it through the configured executable. A
        # fake engine in tests swaps in its own interpreter + script prefix.
        stored_argv = list(job.get("argv") or [])
        body = stored_argv[1:] if stored_argv else []
        argv = [str(engine.get("exePath")), *list(engine.get("prefixArgs") or []), *body]
        if engine.get("extraArgs"):
            argv.extend(engine["extraArgs"])

        env = os.environ.copy()
        env.update({str(key): str(value) for key, value in (self._env_provider() or {}).items()})

        creationflags = CREATE_NO_WINDOW if sys.platform == "win32" else 0
        try:
            process = subprocess.Popen(
                argv,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creationflags,
                env=env,
                cwd=str(self.store.job_dir(job_id)),
            )
        except FileNotFoundError:
            self._fail(job_id, engine_missing())
            return
        except OSError as exc:
            self._fail(job_id, engine_unavailable(str(exc)))
            return

        self._process = process
        job_object = _JobObject()
        if job_object.available:
            job_object.assign(process.pid)
            self._job_object = job_object

        self.store.mark_started(job_id, pid=process.pid, engine_version=engine.get("version"))
        self.bus.publish(
            "job.started",
            {
                "jobId": job_id,
                "startedAt": self.store.get(job_id)["startedAt"],
                "engineVersion": engine.get("version"),
                "pid": process.pid,
            },
        )

        tail: list[str] = []
        pending: list[dict[str, Any]] = []
        last_flush = time.time()
        last_pct: float | None = None
        last_progress_at = 0.0

        def flush(force: bool = False) -> None:
            nonlocal pending, last_flush
            if not pending:
                return
            now = time.time()
            if not force and now - last_flush < LOG_FLUSH_INTERVAL:
                return
            for record in pending:
                self.bus.publish("job.log", {"jobId": job_id, **record})
            pending = []
            last_flush = now

        assert process.stdout is not None
        for raw in process.stdout:
            line = raw.rstrip("\r\n")
            if not line:
                continue
            level = classify_line(line)
            seq = self.store.append_log(job_id, "stdout", level, line)
            pending.append({"seq": seq, "stream": "stdout", "level": level, "line": line})
            if len(pending) >= LOG_BATCH_MAX:
                flush(force=True)
            else:
                flush()
            tail.append(line)
            if len(tail) > 200:
                del tail[:100]

            progress = parse_progress(line)
            if progress:
                now = time.time()
                pct = progress.get("pct")
                big_step = pct is None or last_pct is None or abs(pct - last_pct) >= 1.0
                if big_step and now - last_progress_at >= PROGRESS_MIN_INTERVAL:
                    last_progress_at = now
                    last_pct = pct
                    self.store.set_progress(
                        job_id,
                        phase=str(progress.get("phase") or "running"),
                        step=progress.get("step"),
                        total=progress.get("total"),
                        pct=pct,
                    )
                    self.bus.publish(
                        "job.progress",
                        {
                            "jobId": job_id,
                            "phase": progress.get("phase"),
                            "step": progress.get("step"),
                            "total": progress.get("total"),
                            "pct": pct,
                            "activityAt": self.store.get(job_id)["progress"]["activityAt"],
                        },
                    )

        flush(force=True)
        try:
            exit_code = process.wait(timeout=10)
        except subprocess.TimeoutExpired:  # pragma: no cover - defensive
            exit_code = process.wait(timeout=30)

        cancelled = self._cancel_requested.is_set()
        if cancelled:
            finished = self.store.finish(job_id, "cancelled", exit_code=exit_code)
            self.bus.publish("job.cancelled", {"jobId": job_id, "durationS": finished.get("durationS")})
            return

        if exit_code == 0:
            artifacts = self._collect_artifacts(job)
            finished = self.store.finish(job_id, "succeeded", exit_code=exit_code, artifacts=artifacts)
            self.bus.publish(
                "job.finished",
                {
                    "jobId": job_id,
                    "status": "succeeded",
                    "durationS": finished.get("durationS"),
                    "artifacts": artifacts,
                },
            )
            return

        error = diagnose(exit_code, "\n".join(tail))
        finished = self.store.finish(job_id, "failed", exit_code=exit_code, error=error)
        self.bus.publish(
            "job.failed",
            {
                "jobId": job_id,
                "error": error,
                "durationS": finished.get("durationS"),
                "exitCode": exit_code,
            },
        )

    def _fail(self, job_id: str, error: dict[str, Any]) -> None:
        finished = self.store.finish(job_id, "failed", exit_code=None, error=error)
        self.bus.publish(
            "job.failed",
            {"jobId": job_id, "error": error, "durationS": finished.get("durationS"), "exitCode": None},
        )

    def _collect_artifacts(self, job: dict[str, Any]) -> list[dict[str, Any]]:
        """Only pick files the job could plausibly have produced."""
        output_path = str(job.get("outputPath") or "").strip()
        candidates: list[Path] = []
        if output_path:
            exact = Path(output_path)
            if exact.is_file():
                candidates.append(exact)
            else:
                parent = exact.parent
                if parent.is_dir():
                    candidates.extend(_recent_files(parent))
        if not candidates:
            directory = self._output_dir_provider()
            if directory is not None and Path(directory).is_dir():
                candidates.extend(_recent_files(Path(directory)))

        started = _parse_iso(job.get("startedAt")) or _parse_iso(job.get("createdAt")) or 0.0
        seen: set[str] = set()
        artifacts: list[dict[str, Any]] = []
        for path in candidates:
            try:
                resolved = str(path.resolve())
            except OSError:
                continue
            if resolved in seen or path.suffix.lower() not in ARTIFACT_EXTS:
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            # ``startedAt`` is truncated to whole seconds and the filesystem
            # timestamp granularity differs between Volumes, so a sibling file
            # written in the same second can look older. Keep a generous
            # tolerance; the *candidate set* is already scoped to this job's
            # declared output path.
            if started and stat.st_mtime + 10.0 < started:
                continue
            seen.add(resolved)
            artifacts.append(
                {
                    "path": resolved,
                    "sizeBytes": stat.st_size,
                    "kind": "video" if path.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm"} else "image",
                }
            )
        artifacts.sort(key=lambda item: item["sizeBytes"], reverse=True)
        return artifacts[:8]


def _recent_files(directory: Path, limit: int = 40) -> list[Path]:
    try:
        entries = [item for item in directory.iterdir() if item.is_file()]
    except OSError:
        return []
    entries.sort(key=lambda item: item.stat().st_mtime if item.exists() else 0.0, reverse=True)
    return entries[:limit]


def _parse_iso(value: Any) -> float | None:
    """Parse ``...Z`` into a real UTC epoch (``mktime`` would assume local time)."""
    text = str(value or "")
    if not text:
        return None
    try:
        return float(calendar.timegm(time.strptime(text, "%Y-%m-%dT%H:%M:%SZ")))
    except (ValueError, OverflowError):
        return None
