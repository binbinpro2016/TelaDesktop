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
import { formatFrames, isFrameGridValid, nearest32, nearestGrid } from "../../lib/spec";
import { PathPicker } from "../PathPicker";
import { Badge, Button, IconButton, Input, Select, Switch, Tooltip } from "../ui";

const QUANT_PARTS = ["dit", "attn", "attn-dense", "attn-sparse", "vae-video-enc", "vae-video-dec", "text"] as const;
const QUANT_VALUES = ["", "w4a8", "w4a4", "nvfp4", "nvfp4a8", "int8", "bf16"];
const SIZE_PRESETS = ["0.92mp", "1.2mp", "0.5mp", "512x512", "3552x4736", "2496x2496"];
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
  const [showAccel, setShowAccel] = useState(false);
  const [showExpert, setShowExpert] = useState(false);

  const diffusion = modelsQuery.data?.models.roles.diffusion ?? [];
  const loras = modelsQuery.data?.models.roles.lora ?? [];
  const vaes = modelsQuery.data?.models.roles.vae ?? [];

  const frames = spec.output.frames;
  const framesValid = isFrameGridValid(frames);
  const snapped = nearestGrid(frames);

  const patch = (mutate: (draft: Spec) => void) => {
    const next = JSON.parse(JSON.stringify(spec)) as Spec;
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

  const modelOptions = useMemo(() => {
    const seen = new Set<string>();
    const items: { value: string; label: string }[] = [];
    for (const entry of [...diffusion, ...loras, ...vaes]) {
      if (seen.has(entry.name)) continue;
      seen.add(entry.name);
      items.push({ value: entry.name, label: entry.name });
    }
    return items;
  }, [diffusion, loras, vaes]);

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
            <Input
              className="mono"
              list="model-checkpoints"
              value={spec.model.checkpoint}
              onChange={(event) => setModel("checkpoint", event.target.value)}
              placeholder="h3-image-int4.safetensors"
              spellCheck={false}
            />
            <datalist id="model-checkpoints">
              {modelOptions.map((item) => (
                <option key={item.value} value={item.value} />
              ))}
            </datalist>
            <span className="field-hint">
              {modelsQuery.data ? `${modelsQuery.data.models.count} 个模型文件 · ${modelsQuery.data.models.root}` : "扫描中…"}
            </span>
          </label>

          <div className="form-grid-2">
            <label className="field" data-field="model.preset">
              <span className="field-label">preset</span>
              <Input value={spec.model.preset} onChange={(event) => setModel("preset", event.target.value)} placeholder="（可空）" spellCheck={false} />
            </label>
            <label className="field" data-field="model.imageVae">
              <span className="field-label">image-vae</span>
              <Input value={spec.model.imageVae} onChange={(event) => setModel("imageVae", event.target.value)} placeholder="auto / off / 文件名" spellCheck={false} />
            </label>
          </div>

          <div className="field" data-field="model.loras">
            <div className="field-head">
              <span className="field-label">LoRA 与适配器</span>
              <Button
                variant="ghost"
                size="sm"
                icon={<Plus size={13} />}
                onClick={() => patch((draft) => void draft.model.loras.push({ path: "", strength: 1 }))}
              >
                添加
              </Button>
            </div>
            {spec.model.loras.length === 0 ? (
              <p className="muted small">未挂载 LoRA。INT4 / NVFP4 checkpoint 会自动加 <code>:branch</code>。</p>
            ) : (
              <div className="lora-list">
                {spec.model.loras.map((lora, index) => (
                  <div key={index} className="lora-row" data-field={`model.loras.${index}.path`}>
                    <Input
                      className="mono"
                      value={lora.path}
                      onChange={(event) =>
                        patch((draft) => {
                          draft.model.loras[index].path = event.target.value;
                        })
                      }
                      placeholder="lora 文件名或 none"
                      spellCheck={false}
                      aria-label={`LoRA ${index + 1} 路径`}
                    />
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
            <label className="field" data-field="output.size">
              <span className="field-label">size</span>
              <div className="row gap-1">
                <Select
                  value={SIZE_PRESETS.includes(spec.output.size ?? "") ? spec.output.size ?? "" : "custom"}
                  onChange={(event) => {
                    const value = event.target.value;
                    if (value === "custom") setOutput("size", spec.output.size ?? "");
                    else setOutput("size", value);
                  }}
                >
                  {SIZE_PRESETS.map((preset) => (
                    <option key={preset} value={preset}>
                      {preset}
                    </option>
                  ))}
                  <option value="custom">自定义</option>
                </Select>
                <Input
                  value={spec.output.size ?? ""}
                  onChange={(event) => setOutput("size", event.target.value || undefined)}
                  placeholder="1280x704"
                  spellCheck={false}
                  aria-label="自定义尺寸"
                />
              </div>
              <span className="field-hint">宽高必须是 32 的倍数；留空使用模式默认。</span>
            </label>
            <label className="field" data-field="output.frames">
              <span className="field-label">frames</span>
              <div className="row gap-1">
                <Input
                  type="number"
                  min={1}
                  value={frames}
                  onChange={(event) => setOutput("frames", num(event.target.value, 1))}
                />
                <Input
                  className="input-sm mono"
                  type="number"
                  min={32}
                  step={32}
                  placeholder="宽"
                  value={spec.output.width ?? ""}
                  onChange={(event) => {
                    const width = event.target.value ? nearest32(num(event.target.value, 32)) : undefined;
                    patch((draft) => {
                      if (width) draft.output.width = width;
                      else delete draft.output.width;
                      if (width && draft.output.height) delete draft.output.size;
                    });
                  }}
                  aria-label="宽度"
                />
                <Input
                  className="input-sm mono"
                  type="number"
                  min={32}
                  step={32}
                  placeholder="高"
                  value={spec.output.height ?? ""}
                  onChange={(event) => {
                    const height = event.target.value ? nearest32(num(event.target.value, 32)) : undefined;
                    patch((draft) => {
                      if (height) draft.output.height = height;
                      else delete draft.output.height;
                      if (height && draft.output.width) delete draft.output.size;
                    });
                  }}
                  aria-label="高度"
                />
              </div>
              <span className={clsx("field-hint", !framesValid && "warn-text")}>
                {formatFrames(frames)}
                {!framesValid ? ` · 会吸附到 ${snapped} 帧` : ""}
              </span>
            </label>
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
