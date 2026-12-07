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
  models?: {
    dir: string;
    checkpoints: string[];
    textEncoder: boolean;
    videoVaeEnc: boolean;
    videoVaeDec: boolean;
    imageVae: string;
    audioVae: boolean;
  };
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
  engine: { channel: string; keepZip: boolean };
  download: { mirror: string; proxy: string };
  ui: { theme: string; language: string; onboarded?: boolean; startPage?: string; reduceMotion?: boolean; logFontSize?: number };
  advanced: { devtools: boolean };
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
  doctor: { available: boolean; ok: boolean; ranAt: string | null; issues: DoctorIssue[]; checks: DoctorCheck[] };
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
