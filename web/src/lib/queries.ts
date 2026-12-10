import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";
import { fetchJobPreservingProgress } from "./useEvents";
import { specKey } from "./spec";
import type { Spec } from "./types";

export function useBootstrap() {
  return useQuery({
    queryKey: ["bootstrap"],
    queryFn: api.bootstrap,
    staleTime: 30_000,
    retry: 1,
  });
}

export function useEngine() {
  return useQuery({
    queryKey: ["engine"],
    queryFn: api.engine,
    staleTime: 5_000,
    refetchInterval: (query) => (query.state.data?.install?.busy ? 2000 : false),
  });
}

export function useDoctor(enabled = false) {
  const query = useQuery({
    queryKey: ["doctor"],
    queryFn: () => api.doctor(true),
    enabled,
    staleTime: 30_000,
  });
  return query;
}

export function useSettings() {
  return useQuery({ queryKey: ["settings"], queryFn: api.settings, staleTime: 10_000 });
}

export function useHardware(enabled = true) {
  return useQuery({
    queryKey: ["hardware"],
    queryFn: () => api.hardware(false),
    enabled,
    staleTime: 15_000,
  });
}

/* ------------------------------------------------------------------ */
/* workbench (M1-B)                                                    */
/* ------------------------------------------------------------------ */
export function useModes() {
  return useQuery({ queryKey: ["modes"], queryFn: api.modes, staleTime: Infinity });
}

export function useModels(enabled = true) {
  return useQuery({ queryKey: ["models"], queryFn: api.models, staleTime: 10_000, enabled });
}

export function useDrafts() {
  return useQuery({ queryKey: ["drafts"], queryFn: api.drafts, staleTime: 5_000 });
}

export function useValidation(spec: Spec | null) {
  return useQuery({
    queryKey: ["validate", specKey(spec)],
    queryFn: () => api.validate(spec as Spec),
    enabled: Boolean(spec),
    staleTime: 10_000,
    retry: 0,
    // No placeholderData: showing the previous spec's verdict while the new one
    // loads makes the summary footer describe the wrong spec, and callers that
    // adopt `data.spec` would revert the change they just made.
  });
}

export function useCommandPreview(spec: Spec | null, enabled = true) {
  return useQuery({
    queryKey: ["preview", specKey(spec)],
    queryFn: () => api.preview(spec as Spec),
    enabled: Boolean(spec) && enabled,
    staleTime: 10_000,
    retry: 0,
  });
}

/* ------------------------------------------------------------------ */
/* jobs (M1-C)                                                        */
/* ------------------------------------------------------------------ */
export function useJobs(status = "") {
  return useQuery({
    queryKey: ["jobs", status],
    queryFn: () => api.jobs(status),
    staleTime: 2_000,
    // Poll faster while something is queued or running so progress feels live.
    refetchInterval: (query) => {
      const jobs = query.state.data?.jobs ?? [];
      return jobs.some((job) => job.status === "running" || job.status === "queued") ? 2_000 : 10_000;
    },
  });
}

export function useJob(id: string | null) {
  const queryClient = useQueryClient();
  return useQuery({
    queryKey: ["job", id],
    // Polling must not overwrite progress that a newer SSE event already wrote.
    queryFn: () => fetchJobPreservingProgress(queryClient, id as string),
    enabled: Boolean(id),
    staleTime: 1_000,
    retry: 0,
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      // SSE patches are the primary update path; the poll is a safety net for
      // dropped events, so it can be slower than the 2 s queue list.
      return status === "running" || status === "queued" ? 3_000 : false;
    },
  });
}

/* ------------------------------------------------------------------ */
/* downloads (M3)                                                     */
/* ------------------------------------------------------------------ */
export function useDownloads() {
  return useQuery({
    queryKey: ["downloads"],
    queryFn: api.downloads,
    staleTime: 1_000,
    // SSE patches progress, but a dropped event must not pin a bar: poll while
    // anything is queued or running.
    refetchInterval: (query) => ((query.state.data?.downloads.active ?? []).length ? 2_500 : 20_000),
  });
}

export function useJobLogs(id: string | null, after = 0) {
  return useQuery({
    queryKey: ["job-logs", id, after],
    queryFn: () => api.jobLogs(id as string, after, 500),
    enabled: Boolean(id),
    staleTime: 1_000,
    retry: 0,
    refetchInterval: after === 0 ? 2_000 : false,
  });
}

/* ------------------------------------------------------------------ */
/* presets (M4)                                                       */
/* ------------------------------------------------------------------ */
export function usePresets() {
  return useQuery({
    queryKey: ["presets"],
    queryFn: () => api.presets().then((data) => data.presets),
  });
}
