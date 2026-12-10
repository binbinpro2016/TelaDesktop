import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import {
  ChevronDown,
  ChevronRight,
  Cpu,
  Dices,
  Gauge,
  HardDrive,
  Plus,
  RotateCcw,
  SlidersHorizontal,
  Trash2,
  Zap,
} from "lucide-react";
import { useMemo, useState } from "react";
import { api } from "../../lib/api";
import type { ModelEntry, Spec } from "../../lib/types";
import {
  ASPECTS,
  DURATION_MAX,
  DURATION_MIN,
  MEGAPIXEL_PRESETS,
  aspectLabel,
  dimensionsFor,
  durationBoundsFor,
  durationFromFrames,
  formatFrames,
  framesForDuration,
  isFrameGridValid,
} from "../../lib/spec";
import { useWorkbench } from "../../stores/workbench";
import { PathPicker } from "../PathPicker";
import { Badge, Button, IconButton, Input, Select, Switch, Tooltip } from "../ui";

const QUANT_PARTS = ["dit", "attn", "attn-dense", "attn-sparse", "vae-video-enc", "vae-video-dec", "text"] as const;
const QUANT_VALUES = ["", "w4a8", "w4a4", "nvfp4", "nvfp4a8", "int8", "bf16"];
const SAMPLERS = ["lcm", "euler", "piflow"];
const PIX_FMTS = ["yuv420p", "yuv444p", "rgb24"];
const AUDIO_MODES = [
  { value: "forced", label: "沿用 guide 音轨（forced）" },
  { value: "generate", label: "生成语音（generate）" },
  { value: "none", label: "无音频（none）" },
  { value: "file", label: "外部音频文件（file）" },
];
const VRAM_BUDGETS = ["auto", "6gb", "8gb", "12gb", "16gb", "24gb"];

function num(value: string, fallback: number): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

export function ParamsPanel({
  spec,
  onChange,
  recommended,
  onRestoreRecommended,
}: {
  spec: Spec;
  onChange: (spec: Spec) => void;
  recommended: Spec | null;
  onRestoreRecommended: () => void;
}) {
  const modelsQuery = useQuery({ queryKey: ["models"], queryFn: api.models, staleTime: 10_000 });
  // "加速与显存" starts expanded: it holds the knobs users reach for first
  // (vram-budget, cuda-graph, ref-cache) plus audio and long-video window
  // settings. "专家模式" stays collapsed — it is raw key=value overrides.
  const [showAccel, setShowAccel] = useState(true);
  const [showExpert, setShowExpert] = useState(false);

  const diffusion = modelsQuery.data?.models.roles.diffusion ?? [];
  const loras = modelsQuery.data?.models.roles.lora ?? [];
  const vaes = modelsQuery.data?.models.roles.vae ?? [];

  const frames = spec.output.frames;
  const framesValid = isFrameGridValid(frames);

  // -- output geometry -------------------------------------------------
  const isImageMode = spec.mode.startsWith("image");
  const aspect = spec.output.aspect ?? null;
  const megapixels = Number.isFinite(spec.output.megapixels) ? (spec.output.megapixels as number) : null;
  // The backend owns width/height; when a draft predates the aspect control we
  // fall back to a local preview so the read-only pair is still meaningful.
  const previewGeometry =
    aspect && megapixels ? dimensionsFor(aspect, megapixels) : null;
  const actualSize =
    spec.output.width && spec.output.height
      ? { width: spec.output.width, height: spec.output.height }
      : previewGeometry;
  const width = actualSize?.width;
  const height = actualSize?.height;

  const mpOptions = useMemo(() => {
    const values: number[] = [...MEGAPIXEL_PRESETS];
    if (megapixels !== null && !values.includes(megapixels)) values.push(megapixels);
    return values.sort((a, b) => a - b);
  }, [megapixels]);

  const durationOptions = useMemo(
    () => Array.from({ length: DURATION_MAX - DURATION_MIN + 1 }, (_, index) => DURATION_MIN + index),
    [],
  );
  // 长视频 accepts a typed clip length; every other mode keeps the short preset
  // list. Both bounds and the frame derivation come from one place so the value
  // shown here matches what the backend clamps to.
  const durationBounds = durationBoundsFor(spec.mode);
  const freeDuration = durationBounds.max > DURATION_MAX;
  // durationS is authoritative when present; older drafts only stored frames.
  const duration =
    spec.output.durationS !== undefined
      ? Math.round(spec.output.durationS)
      : durationFromFrames(frames, durationBounds.max);
  // Free-form entry keeps a local draft so clearing the field mid-typing does not
  // snap back to the last committed value. Committed on blur.
  const [durationDraft, setDurationDraft] = useState<string | null>(null);
  const shownDuration = durationDraft ?? String(duration);

  const setDuration = (seconds: number) => {
    const clamped = Math.min(Math.max(Math.round(seconds), durationBounds.min), durationBounds.max);
    patch((draft) => {
      draft.output.durationS = clamped;
      // The backend derives frames; mirror it so the preview and the queued
      // command agree before the round-trip lands.
      draft.output.frames = framesForDuration(clamped, durationBounds.max);
    });
  };
  const commitDurationDraft = () => {
    const parsed = Number(durationDraft);
    if (durationDraft !== null && Number.isFinite(parsed) && parsed >= durationBounds.min) {
      setDuration(parsed);
    }
    setDurationDraft(null);
  };

  const applyGeometry = (nextAspect: string, nextMegapixels: number | null) => {    if (!nextAspect || nextMegapixels === null) return;
    patch((draft) => {
      draft.output.aspect = nextAspect;
      draft.output.megapixels = nextMegapixels;
      // Drop the legacy expression so the backend derives from aspect+MP.
      delete draft.output.size;
      const dims = dimensionsFor(nextAspect, nextMegapixels);
      if (dims) {
        draft.output.width = dims.width;
        draft.output.height = dims.height;
      }
    });
  };

  // Every edit must be applied to the *current* spec, not the one captured when
  // this render was created. Two controls changed in the same tick (or one edit
  // while a validation response is being adopted) used to overwrite each other,
  // which is why a control sometimes needed several clicks to stick.
  const patch = (mutate: (draft: Spec) => void) => {
    const base: Spec = useWorkbench.getState().spec ?? spec;
    const next = JSON.parse(JSON.stringify(base)) as Spec;
    mutate(next);
    onChange(next);
  };

  const setModel = (key: keyof Spec["model"], value: unknown) =>
    patch((draft) => {
      (draft.model as unknown as Record<string, unknown>)[key] = value;
    });

  const setOutput = (key: keyof Spec["output"], value: unknown) =>
    patch((draft) => {
      (draft.output as unknown as Record<string, unknown>)[key] = value;
    });

  const setSampling = (key: keyof Spec["sampling"], value: unknown) =>
    patch((draft) => {
      (draft.sampling as unknown as Record<string, unknown>)[key] = value;
    });

  const setAccel = (key: string, value: unknown) =>
    patch((draft) => {
      draft.accel = { ...draft.accel, [key]: value };
    });

  const setMemory = (key: string, value: unknown) =>
    patch((draft) => {
      draft.memory = { ...draft.memory, [key]: value };
    });

  const setQuant = (part: string, value: string) =>
    patch((draft) => {
      const next = { ...draft.quant };
      if (value) next[part] = value;
      else delete next[part];
      draft.quant = next;
    });

  // Each picker must only offer files from its own model directory. Mixing all
  // roles into one list let a user select a LoRA as the checkpoint.
  //
  // The value has to be something the engine can resolve. The engine joins a
  // relative value onto `<TELA_MODELS>/<role dir>/` with no recursion and no
  // cross-root lookup, so only a file sitting directly in the primary root's
  // role directory may keep its bare name. Everything else — nested, or from a
  // borrowed root such as ComfyUI — is passed as an absolute path, which the
  // engine does accept for --checkpoint / --lora / --image-vae.
  //
  // `relPath` includes the role directory (`diffusion_models/x.safetensors`),
  // so compare against the path relative to that directory, not the raw value.
  const toOptions = (entries: ModelEntry[], primaryRoot: string) =>
    entries.map((entry) => {
      const sameRoot = !primaryRoot || entry.root === primaryRoot;
      const cut = entry.relPath.indexOf("/");
      const inner = cut >= 0 ? entry.relPath.slice(cut + 1) : entry.name;
      const bareName = sameRoot && inner === entry.name;
      const value = bareName ? entry.name : entry.path;
      const where = sameRoot ? "" : " · 外部目录";
      // A checkpoint the engine cannot load at all (wrong tensor layout, e.g. a
      // ComfyUI-native export) still shows up in the scan. Say so in the label
      // instead of letting the user discover it from a failed job.
      const broken = entry.role === "diffusion" && entry.engineLoadable === false;
      const warn = broken ? " · 引擎无法加载" : "";
      const label = bareName
        ? `${entry.name}${where}${warn}`
        : `${inner}${where}${warn}`;
      return { value, label, broken };
    });

  const primaryRoot = modelsQuery.data?.models.root ?? "";
  const checkpointOptions = useMemo(() => toOptions(diffusion, primaryRoot), [diffusion, primaryRoot]);
  const loraOptions = useMemo(() => toOptions(loras, primaryRoot), [loras, primaryRoot]);
  const vaeOptions = useMemo(() => toOptions(vaes, primaryRoot), [vaes, primaryRoot]);

  // Keep a selected value visible even when the scan no longer returns it
  // (e.g. the file moved): otherwise the <select> silently shows the first item
  // while the spec still holds the old value.
  const withCurrent = (options: { value: string; label: string }[], current: string) => {
    const value = (current || "").trim();
    if (!value || options.some((item) => item.value === value)) return options;
    // A draft may still hold the bare filename of a nested or external file.
    // The engine cannot resolve that (which is why options now carry a full
    // path), so keep the value — silently rewriting the draft would hide the
    // change — but label it with the real entry and ask for a re-pick.
    const stem = value.split(/[\\/]/).pop() ?? value;
    const sameFile = options.find((item) => item.value.split(/[\\/]/).pop() === stem);
    if (sameFile) return [{ value, label: `${sameFile.label}（旧值，请重选）` }, ...options];
    return [{ value, label: `${value}（未在模型目录中）` }, ...options];
  };

  return (
    <div className="wb-stack">
      <section className="wb-card">
        <header className="wb-card-head">
          <HardDrive size={15} />
          <h3>模型</h3>
          <span className="spacer" />
          <Tooltip content="重新扫描模型根">
            <IconButton label="刷新模型列表" onClick={() => void modelsQuery.refetch()}>
              <RotateCcw size={13} />
            </IconButton>
          </Tooltip>
        </header>
        <div className="wb-card-body">
          <label className="field" data-field="model.checkpoint">
            <span className="field-label">
              checkpoint
              {modelsQuery.data && !modelsQuery.data.models.exists && <Badge tone="warn">模型根不存在</Badge>}
            </span>
            <div className="row gap-1">
              <Select
                className="mono"
                value={spec.model.checkpoint}
                onChange={(event) => setModel("checkpoint", event.target.value)}
                aria-label="checkpoint"
              >
                <option value="">
                  {checkpointOptions.length === 0 ? "（diffusion_models 里没有模型）" : "（未选择）"}
                </option>
                {withCurrent(checkpointOptions, spec.model.checkpoint).map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </Select>
            </div>
            <span className="field-hint">
              {modelsQuery.data
                ? `diffusion_models · ${diffusion.length} 个 · 根目录 ${modelsQuery.data.models.root}` +
                  (modelsQuery.data.models.roots.length > 1
                    ? `（另含 ${modelsQuery.data.models.roots.length - 1} 个只读目录）`
                    : "")
                : "扫描中…"}
            </span>
          </label>

          <div className="form-grid-2">
            <label className="field" data-field="model.preset">
              <span className="field-label">preset</span>
              <Input value={spec.model.preset} onChange={(event) => setModel("preset", event.target.value)} placeholder="（可空）" spellCheck={false} />
            </label>
            <label className="field" data-field="model.imageVae">
              <span className="field-label">image-vae</span>
              <Select
                className="mono"
                value={spec.model.imageVae}
                onChange={(event) => setModel("imageVae", event.target.value)}
                aria-label="image-vae"
              >
                <option value="">（未选择）</option>
                <option value="auto">auto</option>
                <option value="off">off</option>
                {withCurrent(vaeOptions, spec.model.imageVae).map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </Select>
              <span className="field-hint">vae 目录 · {vaes.length} 个</span>
            </label>
          </div>

          <div className="field" data-field="model.loras">
            <div className="field-head">
              <span className="field-label">LoRA 与适配器</span>
              <Button
                variant="ghost"
                size="sm"
                icon={<Plus size={13} />}
                onClick={() =>
                  patch((draft) => {
                    // Seed the row with a real file when one is available: the
                    // backend drops LoRA entries with an empty path, so pushing
                    // `{ path: "" }` made the row vanish until a second click.
                    const first = loraOptions[0]?.value ?? "";
                    draft.model.loras.push({ path: first, strength: 1 });
                  })
                }
                disabled={loraOptions.length === 0}
              >
                添加
              </Button>
            </div>
            {spec.model.loras.length === 0 ? (
              <p className="muted small">
                {loraOptions.length === 0
                  ? "loras 目录里没有可用模型，先在设置里确认模型根。"
                  : `未挂载 LoRA（loras 目录里 ${loras.length} 个）。INT4 / NVFP4 checkpoint 会自动加 :branch。`}
              </p>
            ) : (
              <div className="lora-list">
                {spec.model.loras.map((lora, index) => (
                  <div key={index} className="lora-row" data-field={`model.loras.${index}.path`}>
                    <Select
                      className="mono"
                      value={lora.path}
                      onChange={(event) =>
                        patch((draft) => {
                          draft.model.loras[index].path = event.target.value;
                        })
                      }
                      aria-label={`LoRA ${index + 1} 路径`}
                    >
                      <option value="">（未选择）</option>
                      <option value="none">none（不挂载）</option>
                      {withCurrent(loraOptions, lora.path)
                        .filter((item) => item.value !== "none")
                        .map((item) => (
                          <option key={item.value} value={item.value}>
                            {item.label}
                          </option>
                        ))}
                    </Select>
                    <Input
                      className="input-sm"
                      type="number"
                      step="0.05"
                      value={lora.strength ?? 1}
                      onChange={(event) =>
                        patch((draft) => {
                          draft.model.loras[index].strength = num(event.target.value, 1);
                        })
                      }
                      aria-label={`LoRA ${index + 1} 强度`}
                    />
                    <Select
                      value={lora.mode ?? ""}
                      onChange={(event) =>
                        patch((draft) => {
                          const mode = event.target.value;
                          if (mode) draft.model.loras[index].mode = mode as NonNullable<typeof lora.mode>;
                          else delete draft.model.loras[index].mode;
                        })
                      }
                      aria-label={`LoRA ${index + 1} 模式`}
                    >
                      <option value="">默认</option>
                      <option value="fold">fold</option>
                      <option value="branch">branch</option>
                      <option value="ref">ref</option>
                      <option value="none">none</option>
                    </Select>
                    <IconButton
                      label="移除 LoRA"
                      tone="danger"
                      onClick={() => patch((draft) => void draft.model.loras.splice(index, 1))}
                    >
                      <Trash2 size={13} />
                    </IconButton>
                  </div>
                ))}
              </div>
            )}
            <label className="field mt-2" data-field="model.dwdAdapter">
              <span className="field-label">dwd-adapter</span>
              <Input value={spec.model.dwdAdapter} onChange={(event) => setModel("dwdAdapter", event.target.value)} placeholder="pi-H3 DWD 适配器（可空）" spellCheck={false} />
            </label>
          </div>
        </div>
      </section>

      <section className="wb-card">
        <header className="wb-card-head">
          <SlidersHorizontal size={15} />
          <h3>采样</h3>
          <span className="spacer" />
          <Tooltip content={recommended ? "回到该模式的推荐采样参数" : "暂无推荐值"}>
            <span>
              <Button variant="ghost" size="sm" icon={<RotateCcw size={13} />} onClick={onRestoreRecommended} disabled={!recommended}>
                恢复推荐
              </Button>
            </span>
          </Tooltip>
        </header>
        <div className="wb-card-body">
          <div className="form-grid-2">
            <label className="field" data-field="sampling.sampler">
              <span className="field-label">sampler</span>
              <Select value={spec.sampling.sampler} onChange={(event) => setSampling("sampler", event.target.value)}>
                {SAMPLERS.includes(spec.sampling.sampler) ? null : <option value={spec.sampling.sampler}>{spec.sampling.sampler}</option>}
                {SAMPLERS.map((sampler) => (
                  <option key={sampler} value={sampler}>
                    {sampler}
                  </option>
                ))}
              </Select>
            </label>
            <label className="field" data-field="sampling.shift">
              <span className="field-label">shift（V/A）</span>
              <Input value={spec.sampling.shift} onChange={(event) => setSampling("shift", event.target.value)} placeholder="12/3" spellCheck={false} />
            </label>
            <label className="field" data-field="sampling.steps">
              <span className="field-label">steps</span>
              <Input
                type="number"
                min={1}
                value={spec.sampling.steps}
                onChange={(event) => setSampling("steps", num(event.target.value, 1))}
              />
            </label>
            <label className="field" data-field="sampling.cfg">
              <span className="field-label">cfg</span>
              <Input
                type="number"
                step="0.1"
                min={0}
                value={spec.sampling.cfg}
                onChange={(event) => setSampling("cfg", num(event.target.value, 1))}
              />
            </label>
          </div>
          <label className="field" data-field="sampling.knots">
            <span className="field-label">knots</span>
            <Input value={spec.sampling.knots} onChange={(event) => setSampling("knots", event.target.value)} placeholder="（可空）" spellCheck={false} />
          </label>
        </div>
      </section>

      <section className="wb-card">
        <header className="wb-card-head">
          <Gauge size={15} />
          <h3>输出</h3>
        </header>
        <div className="wb-card-body">
          <div className="form-grid-2">
            {/* Resolution: aspect ratio + megapixel budget, ComfyUI style. */}
            <label className="field" data-field="output.aspect">
              <span className="field-label">宽高比</span>
              <Select
                value={aspect ?? ""}
                onChange={(event) => applyGeometry(event.target.value, megapixels ?? 0.92)}
                aria-label="宽高比"
              >
                {!aspect && <option value="">（自定义 size）</option>}
                {ASPECTS.map((item) => (
                  <option key={item} value={item}>
                    {item} · {aspectLabel(item)}
                  </option>
                ))}
              </Select>
              <span className="field-hint">换比例会按当前百万像素重算宽高。</span>
            </label>
            <label className="field" data-field="output.megapixels">
              <span className="field-label">像素预算</span>
              <Select
                value={megapixels !== null ? String(megapixels) : ""}
                onChange={(event) => applyGeometry(aspect ?? "16:9", Number(event.target.value))}
                aria-label="像素预算"
              >
                {megapixels === null && <option value="">（自定义 size）</option>}
                {mpOptions.map((value) => (
                  <option key={value} value={String(value)}>
                    {value} MP
                  </option>
                ))}
              </Select>
              <span className="field-hint">
                {actualSize ? `实际 ${actualSize.width}×${actualSize.height} · ${((actualSize.width * actualSize.height) / 1_000_000).toFixed(2)} MP` : "选择比例后计算"}
              </span>
            </label>
          </div>

          <div className="form-grid-2">
            <label className="field" data-field="output.frames">
              <span className="field-label">时长</span>
              {freeDuration ? (
                <div className="row gap-1">
                  <Input
                    type="number"
                    className="input-sm mono"
                    min={durationBounds.min}
                    max={durationBounds.max}
                    step={1}
                    value={shownDuration}
                    placeholder="30"
                    onChange={(event) => setDurationDraft(event.target.value)}
                    onBlur={commitDurationDraft}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") event.currentTarget.blur();
                    }}
                    aria-label="时长（秒）"
                    disabled={isImageMode}
                  />
                  <span className="muted small">秒</span>
                </div>
              ) : (
                <Select
                  value={String(duration)}
                  onChange={(event) => setDuration(num(event.target.value, 3))}
                  aria-label="时长（秒）"
                  disabled={isImageMode}
                >
                  {durationOptions.map((seconds) => (
                    <option key={seconds} value={String(seconds)}>
                      {seconds} 秒 · {framesForDuration(seconds, durationBounds.max)} 帧
                    </option>
                  ))}
                </Select>
              )}
              <span className={clsx("field-hint", !framesValid && "warn-text")}>
                {isImageMode
                  ? "图片模式固定 1 帧"
                  : freeDuration
                    ? `${formatFrames(frames)} · 可输入 ${durationBounds.min}–${durationBounds.max} 秒`
                    : formatFrames(frames)}
              </span>
            </label>
            <div className="field" data-field="output.dimensions">
              <span className="field-label">宽 × 高</span>
              <div className="row gap-1">
                <Input
                  className="input-sm mono"
                  value={width ?? ""}
                  placeholder="—"
                  readOnly
                  aria-label="宽度（只读）"
                  tabIndex={-1}
                />
                <Input
                  className="input-sm mono"
                  value={height ?? ""}
                  placeholder="—"
                  readOnly
                  aria-label="高度（只读）"
                  tabIndex={-1}
                />
              </div>
              <span className="field-hint">
                {width && height ? `由宽高比与像素预算算出，均为 32 的倍数` : "尚未确定尺寸"}
              </span>
            </div>
          </div>

          <div className="form-grid-2">
            <label className="field" data-field="output.seed">
              <span className="field-label">seed</span>
              <div className="row gap-1">
                <Input
                  type="number"
                  value={spec.output.seed}
                  onChange={(event) => setOutput("seed", num(event.target.value, -1))}
                />
                <Tooltip content="随机 seed">
                  <IconButton
                    label="随机 seed"
                    onClick={() => setOutput("seed", Math.floor(Math.random() * 2_147_483_647))}
                  >
                    <Dices size={14} />
                  </IconButton>
                </Tooltip>
              </div>
              <span className="field-hint">-1 随机；0 仅对静图有意义。</span>
            </label>
            <label className="field" data-field="output.crf">
              <span className="field-label">crf / pix-fmt</span>
              <div className="row gap-1">
                <Input
                  type="number"
                  min={0}
                  max={51}
                  value={spec.output.crf}
                  onChange={(event) => setOutput("crf", num(event.target.value, 16))}
                />
                <Select value={spec.output.pixFmt} onChange={(event) => setOutput("pixFmt", event.target.value)}>
                  {PIX_FMTS.map((fmt) => (
                    <option key={fmt} value={fmt}>
                      {fmt}
                    </option>
                  ))}
                </Select>
              </div>
            </label>
          </div>

          <div className="field" data-field="output.dir">
            <span className="field-label">输出目录</span>
            <PathPicker value={spec.output.dir} onChange={(value) => setOutput("dir", value)} hint="留空使用设置里的默认输出目录" />
          </div>
          <label className="field" data-field="output.name">
            <span className="field-label">文件名</span>
            <Input value={spec.output.name} onChange={(event) => setOutput("name", event.target.value)} placeholder="留空自动命名" spellCheck={false} />
          </label>
        </div>
      </section>

      <section className="wb-card">
        <header className="wb-card-head">
          <Cpu size={15} />
          <h3>精度</h3>
          <span className="muted small">按需分部件量化</span>
        </header>
        <div className="wb-card-body">
          <div className="quant-grid">
            {QUANT_PARTS.map((part) => (
              <label key={part} className="field" data-field={`quant.${part}`}>
                <span className="field-label mono">{part}</span>
                <Select value={spec.quant[part] ?? ""} onChange={(event) => setQuant(part, event.target.value)}>
                  {QUANT_VALUES.map((value) => (
                    <option key={value || "default"} value={value}>
                      {value || "默认"}
                    </option>
                  ))}
                </Select>
              </label>
            ))}
          </div>
        </div>
      </section>

      <section className="wb-card">
        <header className="wb-card-head">
          <Zap size={15} />
          <h3>加速与显存</h3>
          <span className="spacer" />
          <button type="button" className="wb-collapse" onClick={() => setShowAccel((value) => !value)} aria-expanded={showAccel}>
            {showAccel ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
            {showAccel ? "收起" : "展开"}
          </button>
        </header>
        {showAccel && (
          <div className="wb-card-body">
            <div className="form-grid-2">
              <label className="field" data-field="memory.vramBudget">
                <span className="field-label">vram-budget</span>
                <Select value={String(spec.memory.vramBudget ?? "auto")} onChange={(event) => setMemory("vramBudget", event.target.value)}>
                  {VRAM_BUDGETS.map((budget) => (
                    <option key={budget} value={budget}>
                      {budget}
                    </option>
                  ))}
                </Select>
              </label>
              <label className="field" data-field="audio.mode">
                <span className="field-label">audio</span>
                <Select
                  value={spec.audio.mode}
                  onChange={(event) =>
                    patch((draft) => {
                      draft.audio.mode = event.target.value as Spec["audio"]["mode"];
                    })
                  }
                >
                  {AUDIO_MODES.map((item) => (
                    <option key={item.value} value={item.value}>
                      {item.label}
                    </option>
                  ))}
                </Select>
              </label>
              {spec.audio.mode === "file" && (
                <label className="field" data-field="audio.path">
                  <span className="field-label">外部音频</span>
                  <PathPicker
                    kind="file"
                    value={spec.audio.path}
                    onChange={(value) =>
                      patch((draft) => {
                        draft.audio.path = value;
                      })
                    }
                    filters={[{ label: "音频", pattern: "*.wav;*.mp3;*.flac;*.m4a" }]}
                  />
                </label>
              )}
            </div>
            <div className="form-grid-2">
              {[
                ["windowFrames", "window-frames"],
                ["windowOverlap", "window-overlap"],
                ["windowBlend", "window-blend"],
                ["windowRope", "window-rope"],
              ].map(([key, label]) => (
                <label key={key} className="field" data-field={`memory.${key}`}>
                  <span className="field-label mono">{label}</span>
                  <Input
                    value={String(spec.memory[key] ?? "")}
                    onChange={(event) => setMemory(key, event.target.value || undefined)}
                    placeholder="（可空）"
                    spellCheck={false}
                  />
                </label>
              ))}
            </div>
            <div className="form-grid-2">
              {[
                ["refTokens", "ref-tokens"],
                ["qkvChunk", "qkv-chunk"],
                ["refVlmDrop", "ref-vlm-drop"],
                ["refMask", "ref-mask"],
              ].map(([key, label]) => (
                <label key={key} className="field" data-field={`accel.${key}`}>
                  <span className="field-label mono">{label}</span>
                  <Input
                    value={String(spec.accel[key] ?? "")}
                    onChange={(event) => setAccel(key, event.target.value || undefined)}
                    placeholder="（可空）"
                    spellCheck={false}
                  />
                </label>
              ))}
            </div>
            <Switch
              checked={spec.accel.cudaGraph === true}
              onCheckedChange={(value) => setAccel("cudaGraph", value ? true : undefined)}
              label="CUDA Graph"
              description="固定形状时更快，改尺寸或帧数后首次会重建。"
            />
            <Switch
              checked={spec.accel.refCache === true}
              onCheckedChange={(value) => setAccel("refCache", value ? true : undefined)}
              label="参考缓存（ref-cache）"
              description="多任务复用同一参考编码结果。"
            />
          </div>
        )}
      </section>

      <section className="wb-card">
        <header className="wb-card-head">
          <span className="wb-collapse-title">专家模式</span>
          <span className="spacer" />
          <button type="button" className="wb-collapse" onClick={() => setShowExpert((value) => !value)} aria-expanded={showExpert}>
            {showExpert ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
            {showExpert ? "收起" : "展开"}
          </button>
        </header>
        {showExpert && (
          <div className="wb-card-body">
            <label className="field" data-field="advanced.extraArgs">
              <span className="field-label">附加参数（每行一个）</span>
              <textarea
                className="input textarea mono"
                value={spec.advanced.extraArgs.join("\n")}
                onChange={(event) =>
                  patch((draft) => {
                    draft.advanced.extraArgs = event.target.value
                      .split(/\r?\n/)
                      .map((line) => line.trim())
                      .filter(Boolean);
                  })
                }
                placeholder="--spark on"
                spellCheck={false}
                rows={4}
              />
              <span className="field-hint">原样追加到 argv 末尾；未知 flag 会被校验规则 27 拦下。</span>
            </label>
          </div>
        )}
      </section>
    </div>
  );
}

export function modelName(entry: ModelEntry): string {
  return entry.relPath || entry.name;
}
