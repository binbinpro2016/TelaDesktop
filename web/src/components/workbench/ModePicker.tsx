import clsx from "clsx";
import { Check, ImageIcon, Layers, Sparkles, Video } from "lucide-react";
import type { SpecModeMeta } from "../../lib/types";
import { Badge, Spinner } from "../ui";

// Grouping mirrors how often each mode is used, not the mode id order in
// app/spec.py. Editing these ids means touching that tuple's docs too.
const GROUPS: { title: string; ids: string[] }[] = [
  { title: "核心模式", ids: ["t2v", "i2v", "fl2va-keyframes", "ref2va-multi", "image-16mp", "image-4-8mp"] },
  { title: "扩展视频", ids: ["ref2va-swap", "long-video", "pih3-fast"] },
  { title: "专业工具", ids: ["storyboard", "inpaint", "viggle-remake", "refmod", "quantize"] },
];

export function ModePicker({
  modes,
  current,
  onSelect,
  pending = null,
  disabled = false,
}: {
  modes: SpecModeMeta[];
  current: string;
  onSelect?: (mode: string) => void;
  pending?: string | null;
  disabled?: boolean;
}) {
  const byId = new Map(modes.map((mode) => [mode.id, mode]));
  return (
    <section className="wb-card" aria-label="生成模式">
      <header className="wb-card-head">
        <Layers size={15} />
        <h3>生成模式</h3>
        <span className="muted small">
          {pending ? "正在切换…" : "切换会套用该模式的推荐默认值"}
        </span>
      </header>
      {GROUPS.map((group) => (
        <div key={group.title} className="mode-group">
          <div className="mode-group-title">{group.title}</div>
          <div className="mode-grid" role="group" aria-label={group.title}>
            {group.ids.map((id) => {
              const meta = byId.get(id);
              if (!meta) return null;
              const active = current === id;
              const busy = pending === id;
              return (
                <button
                  key={id}
                  type="button"
                  className={clsx("mode-card", active && "is-active", busy && "is-pending")}
                  onClick={() => onSelect?.(id)}
                  disabled={disabled}
                  aria-pressed={active}
                  aria-busy={busy}
                >
                  <span className="mode-card-top">
                    {busy ? (
                      <Spinner size={14} />
                    ) : meta.output === "png" ? (
                      <ImageIcon size={14} />
                    ) : (
                      <Video size={14} />
                    )}
                    <span className="mode-card-label">{meta.label}</span>
                    {meta.p0 && <Badge tone="accent">P0</Badge>}
                    {active && !busy && <Check size={14} className="mode-card-check" />}
                  </span>
                  <span className="mode-card-desc">{meta.description}</span>
                </button>
              );
            })}
          </div>
        </div>
      ))}
      <div className="mode-hint">
        <Sparkles size={13} />
        <span>
          已填写的素材与提示词在切换模式时保留；该模式不用的素材槽会隐藏并提示清空。采样与输出参数回到该模式推荐值。
        </span>
      </div>
    </section>
  );
}
