import { create } from "zustand";
import type { InstallState } from "../lib/types";

interface LiveState {
  connected: boolean;
  install: InstallState | null;
  lastEventAt: number | null;
  setConnected: (value: boolean) => void;
  applyInstallEvent: (payload: Record<string, unknown>) => void;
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
  setConnected: (value) => set({ connected: value }),
  setInstall: (state) => set({ install: state }),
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
  reset: () => set({ connected: false, install: null, lastEventAt: null }),
}));

export function resolveInstall(
  fromQuery?: InstallState | null,
  fromLive?: InstallState | null,
): InstallState {
  if (fromLive && fromLive.state !== "idle") return fromLive;
  return fromQuery ?? idleInstall;
}
