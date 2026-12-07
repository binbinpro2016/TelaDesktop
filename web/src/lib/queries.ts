import { useQuery } from "@tanstack/react-query";
import { api } from "./api";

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
