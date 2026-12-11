import clsx from "clsx";
import {
  ArrowDown,
  ArrowUp,
  FileAudio,
  Film,
  ImageIcon,
  Plus,
  Trash2,
  TriangleAlert,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError } from "../../lib/api";
import type { AssetProbe, Spec } from "../../lib/types";
import { countPictureRefs } from "../../lib/spec";
import { bytes } from "../../lib/format";
import { toast } from "../../stores/toasts";
import { useWorkbench } from "../../stores/workbench";
import { Button, IconButton, Input, Tooltip } from "../ui";

const IMAGE_FILTERS = [{ label: "图片", pattern: "*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.tif;*.tiff" }];
const VIDEO_FILTERS = [{ label: "视频", pattern: "*.mp4;*.mov;*.mkv;*.webm;*.avi;*.m4v" }];
const AUDIO_FILTERS = [{ label: "音频", pattern: "*.wav;*.mp3;*.flac;*.m4a;*.aac;*.ogg;*.opus" }];
/**
 * Default filter for the material slot: every supported kind at once.
 *
 * The common dialog lists the filters in a dropdown in its bottom-right corner,
 * so switching to a specific kind is one click away — but it must not *start*
 * on "图片", which hid every video and audio file the user meant to add. The
 * combined entry comes first because the dialog opens on filter #1.
 */
const ANY_MEDIA = [
  {
    label: "全部素材",
    pattern: [IMAGE_FILTERS, VIDEO_FILTERS, AUDIO_FILTERS].map((group) => group[0].pattern).join(";"),
  },
  ...IMAGE_FILTERS,
  ...VIDEO_FILTERS,
  ...AUDIO_FILTERS,
];

/**
 * What each mode expects in its slots, shown only when the slots are empty.
 * Prompt-only modes (`inputs: []`) are absent on purpose: their card is not
 * rendered at all, so a hint there would never appear.
 */
const MODE_EMPTY_HINT: Record<string, string> = {
  "ref2va-swap": "放入 guide 视频与被替换人物的参考图；动作与音频取自视频。",
  "ref2va-multi": "人物、道具、场景各一张，顺序即 <Picture N> 的编号顺序。",
  i2v: "只需要一张首帧图；尾帧留空即自由生成。",
  "fl2va-keyframes": "首帧与尾帧都要给；中间过程由引擎插值。",
  "viggle-remake": "放入源视频与 sheet / RefMod，重制时保留动作节奏。",
  "long-video": "参考图可选；长视频的分镜靠提示词按窗口分段。",
  "image-16mp": "参考图可选；高分辨率静图渲染更久、更容易 OOM。",
  "image-4-8mp": "参考图可选；适合快速迭代构图。",
};

function kindOf(path: string): "image" | "video" | "audio" {
  const suffix = path.split(".").pop()?.toLowerCase() ?? "";
  if (["mp4", "mov", "mkv", "webm", "avi", "m4v"].includes(suffix)) return "video";
  if (["wav", "mp3", "flac", "m4a", "aac", "ogg", "opus"].includes(suffix)) return "audio";
  return "image";
}

export function AssetSlots({
  spec,
  onChange,
  inputs = null,
  modeLabel = "",
  disabled = false,
}: {
  spec: Spec;
  onChange: (spec: Spec) => void;
  /**
   * Slots the current mode consumes (`refs` / `frames`), from the mode metadata.
   * `null` means the metadata has not loaded yet - show everything rather than
   * flashing an empty card and then re-filling it.
   */
  inputs?: string[] | null;
  modeLabel?: string;
  disabled?: boolean;
}) {
  const [probes, setProbes] = useState<Record<string, AssetProbe>>({});
  const [busy, setBusy] = useState(false);

  const refs = spec.refs;
  const showRefs = inputs === null || inputs.includes("refs");
  const showFrames = inputs === null || inputs.includes("frames");
  const pictureCount = refs.filter((ref) => ref.kind === "image" || ref.kind === "video").length;
  const referenced = countPictureRefs(spec.prompt.text);
  // Values survive a mode switch (the picker promises that), so a mode can hold
  // material it no longer displays. build_args still emits those flags, so warn
  // instead of letting them travel invisibly.
  const hiddenRefs = !showRefs ? refs.length : 0;
  const hiddenFrames = !showFrames ? [spec.firstFrame, spec.lastFrame].filter(Boolean).length : 0;

  // Probe every path we do not have a result for yet (survives draft reloads).
  // Depend on a stable string key instead of `probes` itself: including the
  // state we write here made the effect re-run on its own results.
  const probeKey = useMemo(
    () =>
      JSON.stringify(
        refs
          .map((ref) => ref.path)
          .concat([spec.firstFrame, spec.lastFrame].filter(Boolean))
          .filter((path) => path && !probes[path]),
      ),
    [probes, refs, spec.firstFrame, spec.lastFrame],
  );

  useEffect(() => {
    let missing: string[] = [];
    try {
      missing = JSON.parse(probeKey) as string[];
    } catch {
      missing = [];
    }
    if (missing.length === 0) return;
    let cancelled = false;
    api
      .probeAssets(missing)
      .then((result) => {
        if (cancelled) return;
        setProbes((current) => {
          const next = { ...current };
          for (const asset of result.assets) next[asset.path] = asset;
          return next;
        });
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [probeKey]);

  const pick = useCallback(
    async (kind: "media" | "image") => {
      if (busy) return;
      setBusy(true);
      try {
        const result = await api.pick({
          kind: "file",
          title: kind === "media" ? "添加参考素材" : "选择图片",
          filters: kind === "media" ? ANY_MEDIA : IMAGE_FILTERS,
        });
        if (result.paths.length === 0) return;
        const probed = await api.probeAssets(result.paths);
        const usable = probed.assets.filter((asset) => {
          if (asset.kind) return true;
          toast.warn("已跳过不支持的素材", `${asset.name} 不是图片 / 视频 / 音频`);
          return false;
        });
        if (usable.length === 0) return;
        setProbes((current) => {
          const next = { ...current };
          for (const asset of usable) next[asset.path] = asset;
          return next;
        });
        // Read the freshest spec from the store: the dialog is modal, but other
        // edits (probe results, a draft reload) can land while it is open, and
        // this callback closes over `spec` from an earlier render.
        const latest = useWorkbench.getState().spec ?? spec;
        const nextRefs = [...latest.refs];
        for (const asset of usable) {
          nextRefs.push({
            id: `r${nextRefs.length + 1}`,
            kind: asset.kind || kindOf(asset.path),
            path: asset.path,
          });
        }
        onChange({ ...latest, refs: nextRefs.map((ref, index) => ({ ...ref, id: `r${index + 1}` })) });
      } catch (error) {
        toast.error("无法添加素材", error instanceof ApiError ? error.message : String(error));
      } finally {
        setBusy(false);
      }
    },
    [busy, onChange, spec],
  );

  const pickFrame = useCallback(
    async (which: "firstFrame" | "lastFrame") => {
      if (busy) return;
      setBusy(true);
      try {
        const result = await api.pick({
          kind: "file",
          title: which === "firstFrame" ? "选择首帧" : "选择尾帧",
          filters: IMAGE_FILTERS,
        });
        if (result.paths.length === 0) return;
        const probed = await api.probeAssets([result.paths[0]]);
        const asset = probed.assets[0];
        if (asset?.kind !== "image") {
          toast.warn("请选择图片文件");
          return;
        }
        setProbes((current) => ({ ...current, [asset.path]: asset }));
        const latest = useWorkbench.getState().spec ?? spec;
        onChange({ ...latest, [which]: asset.path });
      } catch (error) {
        toast.error("无法选择首尾帧", error instanceof ApiError ? error.message : String(error));
      } finally {
        setBusy(false);
      }
    },
    [busy, onChange, spec],
  );

  const removeRef = (index: number) => {
    const next = refs.filter((_, position) => position !== index);
    onChange({ ...spec, refs: next.map((ref, position) => ({ ...ref, id: `r${position + 1}` })) });
  };

  const move = (index: number, delta: number) => {
    const target = index + delta;
    if (target < 0 || target >= refs.length) return;
    const next = [...refs];
    [next[index], next[target]] = [next[target], next[index]];
    onChange({ ...spec, refs: next.map((ref, position) => ({ ...ref, id: `r${position + 1}` })) });
  };

  const setSizeExpr = (index: number, value: string) => {
    const next = refs.map((ref, position) =>
      position === index ? { ...ref, sizeExpr: value.trim() || undefined } : ref,
    );
    onChange({ ...spec, refs: next });
  };

  const renderThumb = (path: string, kind: "image" | "video" | "audio") => {
    const probe = probes[path];
    if (kind === "image" && probe?.exists) {
      return <img className="asset-thumb" src={api.mediaUrl(path)} alt="" loading="lazy" />;
    }
    return (
      <span className={clsx("asset-thumb is-icon", kind === "audio" && "is-audio")}>
        {kind === "video" ? <Film size={18} /> : kind === "audio" ? <FileAudio size={18} /> : <ImageIcon size={18} />}
      </span>
    );
  };

  // Prompt-only modes (t2v / pi-H3 / long video / storyboard / quantize) have
  // nothing to pick, so the whole card goes away instead of showing an empty
  // shell. If material is left over from another mode, keep the card so the
  // notice below can offer to clear it.
  if (!showRefs && !showFrames && hiddenRefs === 0 && hiddenFrames === 0) return null;

  const subtitle = !showRefs
    ? "首帧 / 尾帧作为关键帧约束"
    : !showFrames
      ? "顺序即 <Picture 1..N> / <Video 1> / <Audio 1>"
      : "参考素材，或首帧 / 尾帧关键帧";

  return (
    <section className="wb-card" aria-label="参考素材">
      <header className="wb-card-head">
        <ImageIcon size={15} />
        <h3>素材槽</h3>
        <span className="muted small">{modeLabel ? `${modeLabel} · ${subtitle}` : subtitle}</span>
      </header>
      <div className="wb-card-body">
        <div className="row gap-2 wrap">
          {showRefs && (
            <Button variant="secondary" size="sm" icon={<Plus size={14} />} loading={busy} onClick={() => void pick("media")} disabled={disabled}>
              添加素材
            </Button>
          )}
          {showFrames && (
            <>
              <Button variant="ghost" size="sm" icon={<ImageIcon size={14} />} onClick={() => void pickFrame("firstFrame")} disabled={disabled || busy}>
                首帧
              </Button>
              <Button variant="ghost" size="sm" icon={<ImageIcon size={14} />} onClick={() => void pickFrame("lastFrame")} disabled={disabled || busy}>
                尾帧
              </Button>
            </>
          )}
          <span className="spacer" />
          {showRefs && (
            <span className="muted small">
              图片/视频槽 {pictureCount} · 提示词引用 {referenced.length > 0 ? referenced.join(", ") : "—"}
            </span>
          )}
        </div>

        {(hiddenRefs > 0 || hiddenFrames > 0) && (
          <div className="asset-empty">
            <TriangleAlert size={16} />
            <span>
              {modeLabel || "当前模式"}不使用素材槽，已保留的
              {hiddenRefs > 0 ? ` ${hiddenRefs} 项参考素材` : ""}
              {hiddenRefs > 0 && hiddenFrames > 0 ? "、" : ""}
              {hiddenFrames > 0 ? ` ${hiddenFrames} 个首尾帧` : ""}
              仍会随命令提交。切回原模式可继续使用，或在此清空。
            </span>
            <Button
              variant="ghost"
              size="sm"
              icon={<Trash2 size={13} />}
              disabled={disabled}
              onClick={() => onChange({ ...spec, refs: [], firstFrame: "", lastFrame: "" })}
            >
              清空
            </Button>
          </div>
        )}

        {showFrames && (spec.firstFrame || spec.lastFrame) && (
          <div className="frame-row">
            {(["firstFrame", "lastFrame"] as const).map((which) =>
              spec[which] ? (
                <div key={which} className="frame-chip">
                  {renderThumb(spec[which], "image")}
                  <span className="frame-chip-text">
                    <span className="frame-chip-label">{which === "firstFrame" ? "首帧" : "尾帧"}</span>
                    <span className="truncate small mono">{spec[which].split(/[\\/]/).pop()}</span>
                  </span>
                  <IconButton label={`移除${which === "firstFrame" ? "首帧" : "尾帧"}`} onClick={() => onChange({ ...spec, [which]: "" })}>
                    <X size={13} />
                  </IconButton>
                </div>
              ) : null,
            )}
          </div>
        )}

        {showRefs && (
          refs.length === 0 ? (
            <div className="asset-empty">
              <ImageIcon size={16} />
              <span>
                {inputs?.includes("frames")
                  ? "还没有参考素材。也可以只填首帧 / 尾帧。"
                  : "还没有素材。这个模式需要至少 1 个参考图 / 视频。"}
              </span>
              {/* Mode-specific guidance lives inside the empty state, not next
                  to the filled list: it explains what to drop in, so it is
                  noise once there is something to look at. */}
              {MODE_EMPTY_HINT[spec.mode] && <span className="muted small">{MODE_EMPTY_HINT[spec.mode]}</span>}
            </div>
          ) : (
            <ol className="asset-list">
              {refs.map((ref, index) => {
                const probe = probes[ref.path];
                const pictureIndex = ref.kind === "audio" ? null : refs.slice(0, index + 1).filter((item) => item.kind !== "audio").length;
                return (
                  <li key={`${ref.path}-${index}`} className="asset-row" data-field={`refs.${index}`}>
                    <span className="asset-slot-no">{ref.kind === "audio" ? "A" : `P${pictureIndex}`}</span>
                    {renderThumb(ref.path, ref.kind)}
                    <span className="asset-main">
                      <span className="asset-name truncate">{ref.path.split(/[\\/]/).pop()}</span>
                      <span className="asset-meta">
                        <span className="badge badge-neutral">{ref.kind}</span>
                        {probe ? (
                          <>
                            {probe.width && probe.height ? <span>{probe.width}×{probe.height}</span> : null}
                            {probe.sizeBytes > 0 ? <span>{bytes(probe.sizeBytes)}</span> : null}
                            {probe.durationS ? <span>{probe.durationS.toFixed(1)}s</span> : null}
                            {probe.error ? (
                              <Tooltip content={probe.error}>
                                <span className="warn-text row gap-1">
                                  <TriangleAlert size={11} /> {probe.error}
                                </span>
                              </Tooltip>
                            ) : null}
                          </>
                        ) : (
                          <span className="muted">读取中…</span>
                        )}
                      </span>
                    </span>
                    <Input
                      className="input compact asset-size-input"
                      placeholder="尺寸修饰"
                      defaultValue={ref.sizeExpr ?? ""}
                      onBlur={(event) => setSizeExpr(index, event.target.value)}
                      disabled={disabled || ref.kind === "audio"}
                      aria-label="尺寸修饰"
                    />
                    <span className="asset-actions">
                      <IconButton label="上移" onClick={() => move(index, -1)} disabled={index === 0}>
                        <ArrowUp size={13} />
                      </IconButton>
                      <IconButton label="下移" onClick={() => move(index, 1)} disabled={index === refs.length - 1}>
                        <ArrowDown size={13} />
                      </IconButton>
                      <IconButton label="移除" tone="danger" onClick={() => removeRef(index)} disabled={disabled}>
                        <Trash2 size={13} />
                      </IconButton>
                    </span>
                  </li>
                );
              })}
            </ol>
          )
        )}

        {showRefs && pictureCount > 0 && referenced.some((index) => index > pictureCount) && (
          <p className="warn-text small row gap-1">
            <TriangleAlert size={12} />
            提示词引用了超出 {pictureCount} 个槽位的编号，校验会阻断。
          </p>
        )}
      </div>
    </section>
  );
}
