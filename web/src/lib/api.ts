import type {
  ApiErrorBody,
  AssetProbe,
  BatchRequest,
  BatchResult,
  Bootstrap,
  CacheOverview,
  CacheStats,
  Capabilities,
  DoctorResult,
  DownloadsState,
  Draft,
  DraftSummary,
  EngineCheck,
  EngineEnvelope,
  FailurePolicy,
  Hardware,
  Job,
  JobLogs,
  LibraryItem,
  LibraryList,
  LibraryQuery,
  LibraryScan,
  ModelCatalog,
  ModelDeleteResult,
  ModelImportResult,
  ModelMoveResult,
  Preset,
  PreviewResult,
  ProbeResult,
  QueueExport,
  QueueImportResult,
  SettingsPublic,
  Spec,
  SpecModeMeta,
  SpecValidation,
} from "./types";

export class ApiError extends Error {
  code: string;
  detail: string;
  status: number;

  constructor(message: string, code = "INTERNAL", detail = "", status = 0) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.detail = detail;
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(path, { ...init, headers, credentials: "same-origin" });
  const text = await response.text();
  let payload: unknown = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = text;
    }
  }
  if (!response.ok) {
    const body = payload as ApiErrorBody | null;
    const error = body && typeof body === "object" && "error" in body ? body.error : null;
    throw new ApiError(
      error?.message || `请求失败（HTTP ${response.status}）`,
      error?.code || "HTTP_ERROR",
      error?.detail || (typeof payload === "string" ? payload : ""),
      response.status,
    );
  }
  return payload as T;
}

export const api = {
  bootstrap: () => request<Bootstrap>("/api/bootstrap"),
  hardware: (refresh = false) => request<Hardware>(`/api/system/hardware${refresh ? "?refresh=1" : ""}`),
  doctor: (refresh = false) => request<DoctorResult>(`/api/system/doctor${refresh ? "?refresh=1" : ""}`),
  engine: () => request<EngineEnvelope>("/api/engine"),
  checkUpdate: (force = true) =>
    request<{ check: EngineCheck }>("/api/engine/check", {
      method: "POST",
      body: JSON.stringify({ force }),
    }),
  install: (payload: { version?: string; zipPath?: string; expectedVersion?: string }) =>
    request<{ install: EngineEnvelope["install"] }>("/api/engine/install", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  cancelInstall: () =>
    request<{ install: EngineEnvelope["install"] }>("/api/engine/install/cancel", { method: "POST" }),
  activate: (version: string) =>
    request<{ engine: EngineEnvelope["engine"] }>("/api/engine/activate", {
      method: "POST",
      body: JSON.stringify({ version }),
    }),
  rollback: () => request<{ engine: EngineEnvelope["engine"] }>("/api/engine/rollback", { method: "POST" }),
  verify: (version?: string) =>
    request<{ verify: { ok: boolean; version: string; expected: string; output: string }; engine: EngineEnvelope["engine"] }>(
      "/api/engine/verify",
      { method: "POST", body: JSON.stringify(version ? { version } : {}) },
    ),
  removeVersion: (version: string) =>
    request<{ engine: EngineEnvelope["engine"] }>(`/api/engine/versions/${encodeURIComponent(version)}`, {
      method: "DELETE",
    }),
  capabilities: (version?: string, refresh = false) =>
    request<{ capabilities: Capabilities }>(
      `/api/engine/capabilities?${new URLSearchParams({
        ...(version ? { version } : {}),
        ...(refresh ? { refresh: "1" } : {}),
      })}`,
    ),
  settings: () => request<SettingsPublic>("/api/settings"),
  saveSettings: (patch: Record<string, unknown>) =>
    request<{ settings: SettingsPublic["settings"]; resolved: SettingsPublic["resolved"]; env: Record<string, string> }>(
      "/api/settings",
      { method: "PUT", body: JSON.stringify({ patch }) },
    ),
  pick: (payload: { kind: "file" | "dir" | "save"; title?: string; initialDir?: string; filters?: { label: string; pattern: string }[]; defaultName?: string }) =>
    request<{ paths: string[] }>("/api/fs/pick", { method: "POST", body: JSON.stringify(payload) }),
  probe: (path: string) => request<ProbeResult>("/api/fs/probe", { method: "POST", body: JSON.stringify({ path }) }),
  reveal: (path: string) => request<{ ok: boolean }>("/api/fs/reveal", { method: "POST", body: JSON.stringify({ path }) }),
  openPath: (path: string) => request<{ ok: boolean }>("/api/fs/open", { method: "POST", body: JSON.stringify({ path }) }),
  openExternal: (url: string) =>
    request<{ ok: boolean }>("/api/system/open-external", { method: "POST", body: JSON.stringify({ url }) }),
  diagnostics: (options?: { includeSettings?: boolean; includeLogs?: boolean }) =>
    request<{ path: string; sizeBytes: number; createdAt: string }>("/api/system/diagnostics", {
      method: "POST",
      body: JSON.stringify(options || {}),
    }),
  logs: (file = "", lines = 200) =>
    request<{ file: string; path?: string; lines: string[]; sizeBytes?: number }>(
      `/api/logs/tail?${new URLSearchParams({ file, lines: String(lines) })}`,
    ),

  // -- workbench (M1-B) ------------------------------------------------
  modes: () => request<{ version: number; modes: SpecModeMeta[] }>("/api/spec/modes"),
  defaults: (mode: string) =>
    request<{ spec: Spec }>(`/api/spec/defaults?mode=${encodeURIComponent(mode)}`),
  batchJobs: (payload: BatchRequest) =>
    request<BatchResult>("/api/jobs/batch", { method: "POST", body: JSON.stringify(payload) }),
  exportQueue: (includeFinished = true) =>
    request<{ queue: QueueExport; count: number }>(
      `/api/queue/export?includeFinished=${includeFinished ? "true" : "false"}`,
    ),
  importQueue: (queue: QueueExport, failurePolicy: FailurePolicy = "continue") =>
    request<QueueImportResult>("/api/queue/import", {
      method: "POST",
      body: JSON.stringify({ queue, failurePolicy }),
    }),
  presets: () => request<{ presets: Preset[] }>("/api/presets"),
  savePreset: (payload: { id: string; title: string; spec: Spec }) =>
    request<{ preset: Preset }>("/api/presets", { method: "POST", body: JSON.stringify(payload) }),
  deletePreset: (id: string) =>
    request<{ ok: boolean; id: string }>(`/api/presets/${encodeURIComponent(id)}`, { method: "DELETE" }),
  validate: (spec: Spec) =>
    request<SpecValidation>("/api/validate", { method: "POST", body: JSON.stringify({ spec }) }),
  preview: (spec: Spec, engineExe = "tela.exe") =>
    request<PreviewResult>("/api/command/preview", {
      method: "POST",
      body: JSON.stringify({ spec, engineExe }),
    }),
  exportCommand: (payload: { spec?: Spec; jobId?: string; format: "ps1" | "bat"; path: string }) =>
    request<{ path: string; format: string; sizeBytes: number; argvLength: number }>("/api/command/export", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  models: () => request<{ models: ModelCatalog }>("/api/models"),
  modelsScan: () => request<{ models: ModelCatalog }>("/api/models/scan", { method: "POST" }),
  importModels: (payload: { role: string; paths: string[] }) =>
    request<{ import: ModelImportResult; models: ModelCatalog }>("/api/models/import", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteModel: (path: string) =>
    request<{ deleted: ModelDeleteResult; models: ModelCatalog }>("/api/models/delete", {
      method: "POST",
      body: JSON.stringify({ path }),
    }),
  moveModel: (payload: { path: string; role: string }) =>
    request<{ moved: ModelMoveResult; models: ModelCatalog }>("/api/models/move", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  cache: () => request<CacheOverview>("/api/cache"),
  cleanCache: () =>
    request<{ clean: { path: string; files: number; bytes: number; freedBytes: number }; cache: CacheStats }>(
      "/api/cache/clean",
      { method: "POST" },
    ),
  downloads: () => request<{ downloads: DownloadsState }>("/api/models/downloads"),
  startDownloads: (payload: { modelIds?: string[]; pack?: string }) =>
    request<{ downloads: DownloadsState }>("/api/models/downloads", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  pauseDownload: (id: string) =>
    request<{ downloads: DownloadsState }>(`/api/models/downloads/${encodeURIComponent(id)}/pause`, {
      method: "POST",
    }),
  cancelDownload: (id: string) =>
    request<{ downloads: DownloadsState }>(`/api/models/downloads/${encodeURIComponent(id)}/cancel`, {
      method: "POST",
    }),
  cancelAllDownloads: () =>
    request<{ downloads: DownloadsState }>("/api/models/downloads/cancel-all", { method: "POST" }),
  drafts: () => request<{ drafts: DraftSummary[] }>("/api/specs"),
  draft: (id: string) => request<{ draft: Draft }>(`/api/specs/${encodeURIComponent(id)}`),
  saveDraft: (id: string, spec: Spec, title = "") =>
    request<{ draft: Draft }>(`/api/specs/${encodeURIComponent(id)}`, {
      method: "PUT",
      body: JSON.stringify({ spec, title }),
    }),
  deleteDraft: (id: string) =>
    request<{ ok: boolean }>(`/api/specs/${encodeURIComponent(id)}`, { method: "DELETE" }),
  probeAssets: (paths: string[]) =>
    request<{ assets: AssetProbe[] }>("/api/media/probe", {
      method: "POST",
      body: JSON.stringify({ paths }),
    }),
  mediaUrl: (path: string) => `/api/media/preview?path=${encodeURIComponent(path)}`,

  // -- jobs (M1-C) ------------------------------------------------------
  jobs: (status = "", limit = 200) =>
    request<{ jobs: Job[] }>(
      `/api/jobs?${new URLSearchParams({ ...(status ? { status } : {}), limit: String(limit) })}`,
    ),
  job: (id: string) => request<{ job: Job }>(`/api/jobs/${encodeURIComponent(id)}`),
  createJob: (spec: Spec, title = "") =>
    request<{ job: Job }>("/api/jobs", { method: "POST", body: JSON.stringify({ spec, title }) }),
  cancelJob: (id: string) =>
    request<{ job: Job }>(`/api/jobs/${encodeURIComponent(id)}/cancel`, { method: "POST" }),
  retryJob: (id: string) =>
    request<{ job: Job }>(`/api/jobs/${encodeURIComponent(id)}/retry`, { method: "POST" }),
  jobLogs: (id: string, after = 0, limit = 500) =>
    request<JobLogs>(
      `/api/jobs/${encodeURIComponent(id)}/logs?${new URLSearchParams({
        after: String(after),
        limit: String(limit),
      })}`,
    ),
  revealJob: (id: string) =>
    request<{ ok: boolean; path: string }>(`/api/jobs/${encodeURIComponent(id)}/reveal`, { method: "POST" }),
  deleteJob: (id: string) =>
    request<{ ok: boolean; jobId: string }>(`/api/jobs/${encodeURIComponent(id)}`, { method: "DELETE" }),
  thumbUrl: (path: string, size = 512) =>
    `/api/media/thumb?${new URLSearchParams({ path, size: String(size) })}`,
  // 作品库文件访问：只放行索引里的路径（后端校验）
  fileThumbUrl: (path: string, size = 512) =>
    `/api/files/thumb?${new URLSearchParams({ path, size: String(size) })}`,
  fileStreamUrl: (path: string) => `/api/files/stream?${new URLSearchParams({ path })}`,
  library: (params: LibraryQuery = {}) => {
    const search = new URLSearchParams();
    if (params.query) search.set("query", params.query);
    if (params.kind) search.set("kind", params.kind);
    if (params.mode) search.set("mode", params.mode);
    if (params.favorite !== undefined) search.set("favorite", params.favorite ? "1" : "0");
    if (params.sort) search.set("sort", params.sort);
    if (params.limit !== undefined) search.set("limit", String(params.limit));
    if (params.offset !== undefined) search.set("offset", String(params.offset));
    if (params.refresh) search.set("refresh", "1");
    return request<LibraryList>(`/api/library?${search.toString()}`);
  },
  libraryItem: (id: string) => request<{ item: LibraryItem }>(`/api/library/${encodeURIComponent(id)}`),
  libraryScan: () => request<{ scan: LibraryScan }>("/api/library/scan", { method: "POST" }),
  libraryUpdate: (id: string, patch: { favorite?: boolean; tags?: string[] }) =>
    request<{ item: LibraryItem }>(`/api/library/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  libraryDelete: (id: string, deleteFile = false) =>
    request<{ ok: boolean; fileDeleted: boolean }>(
      `/api/library/${encodeURIComponent(id)}${deleteFile ? "?delete_file=1" : ""}`,
      { method: "DELETE" },
    ),
  librarySpec: (id: string) =>
    request<{ spec: Spec }>(`/api/library/${encodeURIComponent(id)}/spec`),
};
