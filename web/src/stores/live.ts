import { create } from "zustand";
import type { InstallState } from "../lib/types";

export interface LiveJobEvent {
  jobId: string;
  status: string;
  pct: number | null;
  step: number | null;
  total: number | null;
  phase: string | null;
  at: number;
}

interface LiveState {
  connected: boolean;
  install: InstallState | null;
  lastEventAt: number | null;
  jobEvents: LiveJobEvent[];
  setConnected: (value: boolean) => void;
  applyInstallEvent: (payload: Record<string, unknown>) => void;
  applyJobEvent: (name: string, payload: Record<string, unknown>) => void;
  setInstall: (state: InstallState | null) => void;
  reset: () => void;
}

const idleInstall: InstallState = {
  state: "idle",
  operation: null,
  phase: null,
  message: "",
  pct: null,
  version: null,
  startedAt: null,
  finishedAt: null,
  error: null,
  warning: false,
  busy: false,
  active: null,
};

export const useLiveStore = create<LiveState>((set) => ({
  connected: false,
  install: null,
  lastEventAt: null,
  jobEvents: [],
  setConnected: (value) => set({ connected: value }),
  setInstall: (state) => set({ install: state }),
  applyJobEvent: (name, payload) =>
    set((state) => {
      const jobId = typeof payload.jobId === "string" ? payload.jobId : "";
      if (!jobId) return { lastEventAt: Date.now() };
      const status =
        typeof payload.status === "string"
          ? payload.status
          : name === "job.finished"
            ? "succeeded"
            : name === "job.failed"
              ? "failed"
              : name === "job.cancelled"
                ? "cancelled"
                : name === "job.started"
                  ? "running"
                  : "queued";
      const entry: LiveJobEvent = {
        jobId,
        status,
        pct: typeof payload.pct === "number" ? payload.pct : null,
        step: typeof payload.step === "number" ? payload.step : null,
        total: typeof payload.total === "number" ? payload.total : null,
        phase: typeof payload.phase === "string" ? payload.phase : null,
        at: Date.now(),
      };
      // Keep only the recent tail; the queue list is the source of truth.
      const next = [...state.jobEvents.filter((item) => item.jobId !== jobId), entry].slice(-50);
      return { jobEvents: next, lastEventAt: Date.now() };
    }),
  applyInstallEvent: (payload) =>
    set((state) => {
      const base = state.install ?? idleInstall;
      const incomingState = typeof payload.state === "string" ? (payload.state as InstallState["state"]) : null;
      const nextState = incomingState ?? (base.state === "succeeded" || base.state === "failed" ? base.state : "running");
      return {
        lastEventAt: Date.now(),
        install: {
          ...base,
          ...payload,
          state: nextState,
          busy: nextState === "running",
          message: typeof payload.message === "string" ? payload.message : base.message,
          phase: typeof payload.phase === "string" ? payload.phase : base.phase,
          pct: typeof payload.pct === "number" ? payload.pct : payload.pct === null ? null : base.pct,
          version: typeof payload.version === "string" ? payload.version : base.version,
          error: (payload.error as InstallState["error"]) ?? base.error,
        },
      };
    }),
  reset: () => set({ connected: false, install: null, lastEventAt: null, jobEvents: [] }),
}));

export function resolveInstall(
  fromQuery?: InstallState | null,
  fromLive?: InstallState | null,
): InstallState {
  if (fromLive && fromLive.state !== "idle") return fromLive;
  return fromQuery ?? idleInstall;
}
