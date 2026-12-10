export type ReadinessLevel = "ok" | "warn" | "block";

export interface GpuInfo {
  present: boolean;
  name: string;
  driver: string;
  memoryMb: number;
  computeCap: number | null;
  smArch: string | null;
  deviceCount: number;
  source: string;
  notes: string[];
}

export interface Hardware {
  gpu: GpuInfo;
  driverCudaCeiling: string;
  host: { totalMb: number; availableMb: number; loadPercent: number };
  readiness: {
    supported: boolean;
    level: ReadinessLevel;
    title: string;
    detail: string;
    reasons: string[];
  };
  platform: { os: string; python: string };
}

export type EngineSlot = "active" | "backup" | "installed";

export interface EngineVersion {
  version: string;
  slot: EngineSlot;
  exePath: string;
  path: string;
  sizeBytes: number;
  source: string;
  installedAt: string | null;
  verifiedAt: string | null;
  sha256: string | null;
  abi: number | null;
  exists: boolean;
}

export interface EngineState {
  root: string;
  external: boolean;
  installable: boolean;
  active: EngineVersion | null;
  backup: EngineVersion | null;
  installed: EngineVersion[];
  disk: { totalBytes: number; freeBytes: number; engineBytes: number };
  lastCheck: Partial<EngineCheck>;
  capabilitySummary: { version: string; flagCount: number; subcommands: string[] } | null;
  env: Record<string, string>;
}

export interface EngineAsset {
  name: string;
  size: number;
  digest: string;
  url: string;
}

export interface EngineCheck {
  latest: string;
  tag: string;
  name: string;
  publishedAt: string | null;
  notes: string;
  htmlUrl: string;
  prerelease: boolean;
  updateAvailable: boolean;
  current: string | null;
  assets: EngineAsset[];
  windowsAsset: EngineAsset | null;
  sumsAsset: EngineAsset | null;
  cached?: boolean;
}

export interface InstallError {
  code: string;
  message: string;
  detail: string;
}

export interface InstallState {
  state: "idle" | "running" | "succeeded" | "failed" | "cancelled";
  operation: string | null;
  phase: string | null;
  message: string;
  pct: number | null;
  version: string | null;
  startedAt: string | null;
  finishedAt: string | null;
  error: InstallError | null;
  warning: boolean;
  busy: boolean;
  active: string | null;
  receivedBytes?: number;
  totalBytes?: number;
  speedBps?: number;
  source?: string;
}

export interface Capabilities {
  version: string;
  abi: number | null;
  flags: string[];
  flagCount: number;
  subcommands: string[];
  helpChars: number;
  probedAt: string;
}

export interface DoctorCheck {
  id: string;
  label: string;
  status: "ok" | "warn" | "error";
  detail: string;
}

export interface DoctorIssue {
  code: string;
  severity: "info" | "warn" | "error";
  message: string;
}

export interface DoctorModels {
  dir: string;
  /** Empty-object placeholders: only the count is meaningful (catalog sends one per DiT). */
  checkpoints: string[];
  textEncoder: boolean;
  videoVaeEnc?: boolean;
  videoVaeDec?: boolean;
  /** Catalog-derived: the model root the runner injects has a Video VAE. */
  videoVae?: boolean;
  /** Every scanned root, primary first (catalog-derived). */
  roots?: string[];
  /** Catalog-derived: the model root the runner actually injects has DiT + text encoder. */
  ready?: boolean;
  /** ``catalog`` when the verdict came from the asset scan rather than doctor. */
  source?: "catalog" | "doctor";
}

export interface DoctorResult {
  available: boolean;
  ok: boolean;
  error?: InstallError;
  ranAt?: string;
  durationMs?: number;
  engineVersion?: string;
  gpu?: {
    name: string;
    cc: number;
    support: string;
    vramTotalMb: number;
    vramFreeMb: number;
    driverVersion: number;
    runtimeVersion: string;
    maxResidentBlocks: Record<string, number>;
  };
  models?: DoctorModels;
  media?: { ffmpeg: boolean; ffprobe: boolean; version: string };
  host?: { ramTotalMb: number; ramAvailMb: number };
  cache?: { dir: string; writable: boolean };
  checks: DoctorCheck[];
  issues: DoctorIssue[];
  raw?: unknown;
}

export interface SettingsFile {
  schema: number;
  paths: { models: string; comfyui: string; cache: string; output: string };
  engine: { keepZip: boolean };
  download: { mirror: string; proxy: string };
  ui: { theme: string; language: string; onboarded?: boolean; startPage?: string; reduceMotion?: boolean; logFontSize?: number; checkOnStart?: boolean; preventSleep?: boolean; notify?: boolean };
  library: { sidecar: boolean };
}

export interface SettingsPublic {
  settings: SettingsFile;
  resolved: {
    models: string;
    comfyui: string;
    comfyuiDetected: string;
    cache: string;
    output: string;
    dataRoot: string;
    settingsPath: string;
    logsPath: string;
    engineRoot: string;
  };
  env: Record<string, string>;
}

export interface Bootstrap {
  app: {
    name: string;
    version: string;
    pid: number;
    port: number;
    dev: boolean;
    startedAt: number;
    dataRoot: string;
    externalEngine: boolean;
  };
  hardware: Hardware;
  engine: EngineState;
  engineInstall: InstallState;
  settings: SettingsPublic;
  doctor: {
    available: boolean;
    ok: boolean;
    ranAt: string | null;
    issues: DoctorIssue[];
    checks: DoctorCheck[];
    models?: DoctorModels;
  };
  firstRun: boolean;
  features: Record<string, boolean>;
}

export interface EngineEnvelope {
  engine: EngineState;
  install: InstallState;
}

export interface ProbeResult {
  path: string;
  exists: boolean;
  isDir: boolean;
  isFile: boolean;
  sizeBytes: number;
  sizeText: string;
  writable: boolean;
  disk: { totalBytes: number; freeBytes: number };
  name: string;
}

export interface ApiErrorBody {
  error: { code: string; message: string; detail?: string; actions?: { label: string; route: string }[] };
}

/* ------------------------------------------------------------------ */
/* spec / workbench (M1-B)                                            */
/* ------------------------------------------------------------------ */
export type AudioMode = "forced" | "generate" | "none" | "file";
export type LoraMode = "fold" | "branch" | "ref" | "none";

export interface SpecRef {
  id: string;
  kind: "image" | "video" | "audio";
  path: string;
  sizeExpr?: string;
  pinnedIndex?: number;
}

export interface SpecLora {
  path: string;
  strength?: number;
  mode?: LoraMode;
}

export interface Spec {
  specVersion: number;
  mode: string;
  engine: { version: string };
  model: { checkpoint: string; preset: string; loras: SpecLora[]; dwdAdapter: string; imageVae: string };
  refs: SpecRef[];
  firstFrame: string;
  lastFrame: string;
  refmods: { ref: string; strength?: number; copies?: number }[];
  prompt: { text: string; negative: string; fileMode: boolean };
  output: {
    dir: string;
    name: string;
    /** Legacy size expression ("0.92mp" / "512x512"); derived when aspect is used. */
    size?: string;
    /** Output geometry: aspect ratio + megapixel budget. */
    aspect?: string;
    megapixels?: number;
    width?: number;
    height?: number;
    /**
     * Clip length in seconds; frames is derived from it. Preset 1–15 s for most
     * modes, free-form 1–300 s for 长视频 (`durationBoundsFor` in lib/spec.ts).
     */
    durationS?: number;
    frames: number;
    seed: number;
    crf: number;
    pixFmt: string;
    /**
     * Output file name template; `{mode}` / `{seed}` / `{steps}` / `{frames}` /
     * `{size}` / `{sampler}` are substituted by `app.substitute`. Empty falls back
     * to `DEFAULT_NAME_TEMPLATE` (`{mode}_{seed}`). An explicit `name` wins over it.
     */
    nameTemplate?: string;
    /** Batch matrix axes (M4); mirrors the keys the runner expands. */
    axes?: Record<string, string | number>;
  };
  sampling: { sampler: string; steps: number; cfg: number; shift: string; knots: string };
  quant: Record<string, string>;
  accel: Record<string, unknown>;
  memory: Record<string, unknown>;
  audio: { mode: AudioMode; path: string };
  inpaint: Record<string, unknown>;
  storyboard: { source: string; filePath: string; shots: unknown[] };
  viggle: { pins: string; keyframeUntil: number | null; remake: boolean };
  advanced: { extraArgs: string[] };
}

export interface SpecIssue {
  code: string;
  ruleId: number;
  level: "block" | "warn" | "info";
  field?: string;
  message: string;
  hint?: string;
  fix?: {
    kind: "set" | "clear" | "download" | "openSettings" | "switchMode";
    label: string;
    value?: unknown;
    route?: string;
  };
}

export interface SpecSummary {
  block: number;
  warn: number;
  info: number;
  ok: boolean;
  total: number;
}

export interface SpecModeMeta {
  id: string;
  label: string;
  description: string;
  output: string;
  p0: boolean;
  requires: string[];
  /**
   * Material slots this mode consumes: `"refs"` (the ordered 添加素材 list) and
   * `"frames"` (first/last keyframe). Empty = prompt-only mode, so the workbench
   * hides the 素材槽 card entirely.
   */
  inputs: string[];
}

export interface SpecEstimate {
  vramPeakMb: number;
  seconds: number;
  level: "ok" | "tight" | "block";
  notes: string[];
  basis: { frames: number; megapixels: number; steps: number; precision: string };
}

/**
 * Windowed-render geometry computed by the backend (`window_plan`), so the
 * per-window prompt editor shows the same window count and time spans the
 * engine will plan. Null when windowing is off (`windowFrames` 0).
 */
export interface WindowPlan {
  windows: number;
  windowFrames: number;
  overlap: number;
  stepFrames: number;
  frames: number;
  /** Prompt beats already written (engine counts them the same way). */
  beats: number;
}

export interface SpecValidation {
  spec: Spec;
  issues: SpecIssue[];
  summary: SpecSummary;
  estimate?: SpecEstimate;
  /** Manifest plan: which models this spec needs and which are absent (M3). */
  downloads?: DownloadPlan | null;
  windowPlan?: WindowPlan | null;
}

export interface DownloadPlanItem {
  id: string;
  label: string;
  role: string;
  fileName: string;
  sizeBytes: number;
  path: string;
  optional: boolean;
}

export interface DownloadPlan {
  modelIds: string[];
  missing: DownloadPlanItem[];
  missingBytes: number;
  missingRequired: DownloadPlanItem[];
}

export interface CommandPreview {
  argv: string[];
  display: string;
  ps1: string;
  bat: string;
  promptPath: string;
  outputPath: string | null;
}

export interface PreviewResult extends SpecValidation {
  preview: CommandPreview;
}

export interface ModelEntry {
  name: string;
  relPath: string;
  path: string;
  /** Root this entry was scanned from (the primary root is `ModelCatalog.root`). */
  root: string;
  isPrimary: boolean;
  /**
   * Whether the engine can actually open this file: it only ever looks at the
   * top level of the primary root's role directory, never recursing.
   */
  engineResolvable: boolean;
  /**
   * DiT only: whether tela's loader can open it at all (`adaln_t_table`).
   * `undefined` when the header could not be read; `false` means the engine
   * will fail with "no tensor ...adaln_t_table".
   */
  engineLoadable?: boolean | null;
  role: string;
  sizeBytes: number;
  precision: string;
  quant: string;
  modifiedAt: string;
}

export interface ModelCatalog {
  root: string;
  /** Every scanned root, primary (the engine's TELA_MODELS) first. */
  roots: string[];
  exists: boolean;
  scannedAt: string;
  roles: Record<string, ModelEntry[]>;
  roleLabels: Record<string, string>;
  count: number;
  totalBytes: number;
}

export interface ModelImportResult {
  role: string;
  dir: string;
  imported: { name: string; path: string; sizeBytes: number }[];
  count: number;
}

export interface ModelDeleteResult {
  path: string;
  name: string;
  sizeBytes: number;
  recycle: boolean;
}

export interface ModelMoveResult {
  from: string;
  to: string;
  name: string;
  role: string;
}

export interface CacheStats {
  path: string;
  exists: boolean;
  files: number;
  bytes: number;
  modifiedAt: string;
}

export interface DiskUsage {
  totalBytes: number;
  freeBytes: number;
  usedBytes: number;
}

export interface CacheOverview {
  cache: CacheStats;
  disks: { cache: DiskUsage; models: DiskUsage; output: DiskUsage };
  protected: string;
}

export interface DraftSummary {
  id: string;
  title: string;
  mode: string;
  updatedAt: string;
  createdAt: string;
  sizeBytes: number;
}

/* ------------------------------------------------------------------ */
/* download centre (M3)                                               */
/* ------------------------------------------------------------------ */
export type DownloadState =
  | "missing"
  | "partial"
  | "queued"
  | "running"
  | "paused"
  | "failed"
  | "cancelled"
  | "complete";

export interface DownloadModel {
  id: string;
  role: string;
  label: string;
  repo: string;
  revision: string;
  file: string;
  fileName: string;
  /** Role directory under the model root the file lands in. */
  target: string;
  sizeBytes: number;
  precision: string;
  quantHint: Record<string, string>;
  arch: string[];
  modes: string[];
  packs: string[];
  optional: boolean;
  license: string;
  homepage: string;
  hasSha256: boolean;
  /** Absolute destination path (role dir + file name). */
  path: string;
  /** ``.part`` file when a transfer is resumable. */
  partialPath: string;
  state: DownloadState;
  pct: number | null;
  message: string;
  bytesDone: number;
  totalBytes: number;
  speedBps: number;
  /** ``sha256`` / ``md5`` / ``size`` once complete; empty otherwise. */
  verified: string;
  error:
    | { code: string; message: string; detail?: string }
    | null;
}

export interface DownloadPack {
  id: string;
  label: string;
  summary: string;
  requiresArch: string[];
  modelIds: string[];
  totalBytes: number;
  missingBytes: number;
  missingCount: number;
  complete: boolean;
}

/** One model the current spec needs (from ``/api/validate``'s ``downloads``). */
export type DownloadRequirement = DownloadPlanItem;

export interface DownloadsState {
  manifest: { schema: number; revision: string; note: string; error: { message: string; detail: string } | null };
  root: string;
  endpoint: string;
  concurrency: number;
  models: DownloadModel[];
  packs: DownloadPack[];
  recommended: {
    packId: string;
    label: string;
    summary: string;
    totalBytes: number;
    modelIds: string[];
    vramTotalMb: number | null;
    arch: string;
  };
  active: string[];
}

export interface Draft {
  id: string;
  title: string;
  spec: Spec;
  createdAt: string;
  updatedAt: string;
}

export interface AssetProbe {
  path: string;
  exists: boolean;
  kind: "image" | "video" | "audio" | "";
  name: string;
  sizeBytes: number;
  width: number | null;
  height: number | null;
  durationS: number | null;
  error: string;
}

/* ------------------------------------------------------------------ */
/* jobs (M1-C)                                                        */
/* ------------------------------------------------------------------ */
export type JobStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled" | "interrupted";

export interface JobArtifact {
  path: string;
  sizeBytes: number;
  kind: string;
}

export interface JobError {
  code: string;
  message: string;
  detail: string;
  hint: string;
}

export interface JobProgress {
  phase: string;
  step: number | null;
  total: number | null;
  pct: number | null;
  activityAt: string | null;
}

export interface Job {
  id: string;
  status: JobStatus;
  mode: string;
  title: string;
  createdAt: string;
  createdEpoch: number;
  startedAt: string | null;
  finishedAt: string | null;
  durationS: number | null;
  exitCode: number | null;
  pid: number | null;
  engineVersion: string | null;
  outputPath: string | null;
  artifacts: JobArtifact[];
  error: JobError | null;
  progress: JobProgress | null;
  spec?: Spec;
  argv?: string[];
  display?: string;
}

export interface JobLogLine {
  seq: number;
  stream: string;
  level: "error" | "warn" | "info" | "debug";
  line: string;
  ts: string;
}

export interface JobLogs {
  lines: JobLogLine[];
  nextSeq: number;
  total: number;
}

/* ------------------------------------------------------------------ */
/* batch / queue transfer / presets (M4)                              */
/* ------------------------------------------------------------------ */

/** What a batch does when one of its jobs fails. */
export type FailurePolicy = "continue" | "stop";

/** `POST /api/jobs/batch`: one spec expanded over seed / steps / sampler / size / cfg axes. */
export interface BatchRequest {
  spec: Spec;
  title?: string;
  count: number;
  seed?: number;
  seedStep?: number;
  steps?: number[];
  samplers?: string[];
  sizes?: string[];
  cfgs?: number[];
  failurePolicy?: FailurePolicy;
  nameTemplate?: string;
}

export interface BatchResult {
  jobs: Job[];
  count: number;
  policy: FailurePolicy;
}

/** Portable queue document (`GET /api/queue/export` and `POST /api/queue/import`). */
export interface QueueExport {
  schema: number;
  jobs: { title: string; mode: string; spec: Spec }[];
}

export interface QueueImportResult {
  jobs: Job[];
  count: number;
  skipped: { index: number; title: string; code: string; message: string }[];
}

export interface Preset {
  id: string;
  title: string;
  description: string;
  mode: string;
  spec: Spec;
  builtin: boolean;
  createdAt: string;
  updatedAt: string;
}

/* ------------------------------------------------------------------ */
/* library                                                             */
/* ------------------------------------------------------------------ */

export interface LibraryItem {
  id: string;
  path: string;
  name: string;
  kind: string;
  sizeBytes: number;
  width: number | null;
  height: number | null;
  durationS: number | null;
  createdAt: string;
  mode: string;
  seed: number | null;
  model: string;
  prompt: string;
  jobId: string;
  argv: string[];
  favorite: boolean;
  tags: string[];
  engine: string;
  elapsedS: number | null;
  exists: boolean;
}

export interface LibraryList {
  items: LibraryItem[];
  total: number;
  limit: number;
  offset: number;
  modes: string[];
}

export interface LibraryQuery {  query?: string;
  kind?: string;
  mode?: string;
  favorite?: boolean;
  sort?: string;
  limit?: number;
  offset?: number;
  refresh?: boolean;
}

export type LibrarySort = "newest" | "oldest" | "largest" | "name";

export interface LibraryScan {
  added: number;
  updated: number;
  skipped: number;
  removed: number;
}
