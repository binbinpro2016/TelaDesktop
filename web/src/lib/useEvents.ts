import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "../stores/toasts";
import { useLiveStore } from "../stores/live";

interface EngineEventPayload {
  state?: string;
  phase?: string | null;
  message?: string;
  pct?: number | null;
  version?: string | null;
  operation?: string | null;
  active?: { version?: string } | null;
  error?: { code?: string; message?: string; detail?: string } | null;
}

interface JobEventPayload {
  jobId?: string;
  status?: string;
  pct?: number | null;
  step?: number | null;
  total?: number | null;
  phase?: string | null;
  error?: { code?: string; message?: string; detail?: string; hint?: string } | null;
  durationS?: number | null;
}

export function useServerEvents(): void {
  const queryClient = useQueryClient();
  const setConnected = useLiveStore((state) => state.setConnected);
  const applyInstallEvent = useLiveStore((state) => state.applyInstallEvent);
  const applyJobEvent = useLiveStore((state) => state.applyJobEvent);

  useEffect(() => {
    const source = new EventSource("/api/events");
    source.onopen = () => setConnected(true);
    source.onerror = () => setConnected(false);

    const onState = (event: MessageEvent) => {
      try {
        const payload = JSON.parse(event.data) as EngineEventPayload;
        applyInstallEvent(payload as Record<string, unknown>);
      } catch {
        /* ignore malformed event */
      }
    };

    const onStarted = () => {
      applyInstallEvent({ state: "running", phase: "prepare", message: "准备中…", pct: null });
    };

    const onFinished = (event: MessageEvent) => {
      try {
        const payload = JSON.parse(event.data) as EngineEventPayload;
        applyInstallEvent({
          state: "succeeded",
          phase: "done",
          pct: 100,
          message: "引擎已更新",
          version: payload.active?.version ?? payload.version ?? null,
        });
        const version = payload.active?.version;
        toast.success("引擎更新完成", version ? `当前版本 ${version}` : undefined);
      } catch {
        toast.success("引擎更新完成");
      }
      void queryClient.invalidateQueries({ queryKey: ["engine"] });
      void queryClient.invalidateQueries({ queryKey: ["bootstrap"] });
      void queryClient.invalidateQueries({ queryKey: ["doctor"] });
    };

    const onFailed = (event: MessageEvent) => {
      let message = "请查看日志后重试";
      try {
        const payload = JSON.parse(event.data) as EngineEventPayload;
        message = payload.error?.message || payload.message || message;
      } catch {
        /* ignore */
      }
      applyInstallEvent({ state: "failed", message, error: { code: "ENGINE_FAILED", message, detail: "" } });
      toast.error("引擎更新失败", message);
      void queryClient.invalidateQueries({ queryKey: ["engine"] });
    };

    const onCancelled = () => {
      applyInstallEvent({ state: "cancelled", message: "已取消引擎更新", busy: false });
      toast.warn("已取消引擎更新");
      void queryClient.invalidateQueries({ queryKey: ["engine"] });
    };

    // -- job events ------------------------------------------------------
    const jobHandler = (name: string) => (event: MessageEvent) => {
      let payload: JobEventPayload = {};
      try {
        payload = JSON.parse(event.data) as JobEventPayload;
      } catch {
        /* ignore malformed event */
      }
      applyJobEvent(name, payload as Record<string, unknown>);
      // Terminal states are worth an in-app notification; logs/progress are not.
      const jobTitle =
        String((payload as Record<string, unknown>).title || "") ||
        String(((payload as Record<string, unknown>).job as Record<string, unknown> | undefined)?.title || "");
      if (name === "job.finished") {
        toast.success("生成完成", jobTitle || undefined);
      } else if (name === "job.failed") {
        const diagnosis = (payload as Record<string, unknown>).diagnosis as Record<string, unknown> | undefined;
        toast.error("生成失败", String(diagnosis?.message || jobTitle || "打开队列查看日志"));
      } else if (name === "job.cancelled") {
        toast.warn("任务已取消", jobTitle || undefined);
      }
      if (payload.jobId) {
        void queryClient.invalidateQueries({ queryKey: ["job", payload.jobId] });
        void queryClient.invalidateQueries({ queryKey: ["job-logs", payload.jobId] });
      }
      if (name !== "job.log" && name !== "job.progress") {
        void queryClient.invalidateQueries({ queryKey: ["jobs"] });
      }
    };

    const jobEvents = ["job.created", "job.started", "job.log", "job.progress", "job.finished", "job.failed", "job.cancelled"];
    const listeners = jobEvents.map((name) => [name, jobHandler(name)] as const);

    source.addEventListener("engine.state", onState as EventListener);
    source.addEventListener("engine.install.started", onStarted as EventListener);
    source.addEventListener("engine.install.finished", onFinished as EventListener);
    source.addEventListener("engine.install.failed", onFailed as EventListener);
    source.addEventListener("engine.install.cancelled", onCancelled as EventListener);
    for (const [name, handler] of listeners) {
      source.addEventListener(name, handler as EventListener);
    }

    return () => {
      source.removeEventListener("engine.state", onState as EventListener);
      source.removeEventListener("engine.install.started", onStarted as EventListener);
      source.removeEventListener("engine.install.finished", onFinished as EventListener);
      source.removeEventListener("engine.install.failed", onFailed as EventListener);
      source.removeEventListener("engine.install.cancelled", onCancelled as EventListener);
      for (const [name, handler] of listeners) {
        source.removeEventListener(name, handler as EventListener);
      }
      source.close();
      setConnected(false);
    };
  }, [applyInstallEvent, applyJobEvent, queryClient, setConnected]);
}
