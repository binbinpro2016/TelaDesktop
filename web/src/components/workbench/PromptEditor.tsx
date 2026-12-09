import clsx from "clsx";
import { Braces, Columns3, FileText, Languages, Plus, Sparkles, TriangleAlert, Wand2, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { Spec, SpecIssue, WindowPlan } from "../../lib/types";
import {
  SECTION_LABELS,
  SIX_SECTIONS,
  countDialogueTags,
  countPictureRefs,
  hasDialogueIntent,
  joinBeats,
  joinPrompt,
  mergeSkeleton,
  presentSections,
  splitBeats,
  splitPrompt,
  type SixSection,
} from "../../lib/spec";
import { Badge, Button, Tooltip } from "../ui";
import { useWorkbench } from "../../stores/workbench";

type Mode = "text" | "sections" | "beats";

export function PromptEditor({
  spec,
  onChange,
  notice = null,
  windowPlan = null,
}: {
  spec: Spec;
  onChange: (spec: Spec) => void;
  /** 分窗渲染时提示词段数与窗口数不匹配（后端 V28），直接显示在编辑器里。 */
  notice?: SpecIssue | null;
  /** 后端算好的窗口规划；没有开窗时为 null。 */
  windowPlan?: WindowPlan | null;
}) {
  const [mode, setMode] = useState<Mode>("text");
  const [showNegative, setShowNegative] = useState(false);

  const text = spec.prompt.text;
  const parsed = useMemo(() => splitPrompt(text), [text]);
  const present = useMemo(() => presentSections(text), [text]);
  const pictures = countPictureRefs(text);
  const dialogueTags = countDialogueTags(text);
  const wantsDialogue = hasDialogueIntent(text);
  const negativeDisabled = !(spec.sampling.cfg > 1.0);

  // 分窗编辑只在真的分窗（≥2 个窗口）时有意义；模式切走或关窗后自动退回纯文本。
  const windows = windowPlan?.windows ?? 0;
  const canEditBeats = windows >= 2;
  const activeMode: Mode = mode === "beats" && !canEditBeats ? "text" : mode;

  // Edit against the live spec, not this render's snapshot: a section edit while
  // a validation response is being adopted would otherwise resurrect old text.
  const latestSpec = () => useWorkbench.getState().spec ?? spec;

  const setText = (value: string) => {
    const base = latestSpec();
    onChange({ ...base, prompt: { ...base.prompt, text: value } });
  };

  const setSection = (section: SixSection, value: string) => {
    const next = { ...parsed.sections, [section]: value };
    setText(joinPrompt(parsed.preamble, next));
  };

  const insertSkeleton = () => {
    setText(mergeSkeleton(text));
    setMode("sections");
  };

  // 分窗槽位保留本地草稿，避免把某一段清空时后面的段整体前移、光标跳位。
  const [draftBeats, setDraftBeats] = useState<string[] | null>(null);
  const lastEmitted = useRef("");
  useEffect(() => {
    if (draftBeats !== null && text !== lastEmitted.current) setDraftBeats(null);
  }, [text, draftBeats]);

  const beats = useMemo(() => {
    if (draftBeats) return draftBeats;
    const existing = splitBeats(text);
    const slots = Math.max(windows, existing.length, 1);
    return Array.from({ length: slots }, (_, index) => existing[index] ?? "");
  }, [draftBeats, text, windows]);

  const writeBeats = (next: string[]) => {
    setDraftBeats(next);
    const joined = joinBeats(next);
    lastEmitted.current = joined;
    setText(joined);
  };

  /** 该窗口覆盖的时间区间（秒）；最后一窗按总时长裁切。 */
  const windowSpan = (index: number): string => {
    if (!windowPlan) return "";
    const start = (index * windowPlan.stepFrames) / 24;
    const end = Math.min((index * windowPlan.stepFrames + windowPlan.windowFrames) / 24, windowPlan.frames / 24);
    return `${start.toFixed(2)}–${end.toFixed(2)} s`;
  };

  return (
    <section className="wb-card" aria-label="提示词">
      <header className="wb-card-head">
        <FileText size={15} />
        <h3>提示词</h3>
        <div className="segmented" role="tablist" aria-label="提示词编辑方式">
          <button
            type="button"
            role="tab"
            aria-selected={activeMode === "text"}
            className={clsx(activeMode === "text" && "is-active")}
            onClick={() => setMode("text")}
          >
            纯文本
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeMode === "sections"}
            className={clsx(activeMode === "sections" && "is-active")}
            onClick={() => setMode("sections")}
          >
            六段式
          </button>
          {canEditBeats && (
            <button
              type="button"
              role="tab"
              aria-selected={activeMode === "beats"}
              className={clsx(activeMode === "beats" && "is-active")}
              onClick={() => setMode("beats")}
              title="按窗口逐段编辑（用 || 拼成一条提示词）"
            >
              分窗 · {windows} 窗
            </button>
          )}
        </div>
        <span className="spacer" />
        <Button variant="ghost" size="sm" icon={<Wand2 size={13} />} onClick={insertSkeleton}>
          插入六段骨架
        </Button>
      </header>

      <div className="wb-card-body">
        {notice && (
          <p className="warn-text small row gap-1" data-field="prompt.text">
            <TriangleAlert size={12} />
            <span>
              {notice.message}。{notice.hint}
            </span>
          </p>
        )}
        {activeMode === "text" ? (
          <textarea
            className="input textarea prompt-textarea mono"
            data-field="prompt.text"
            value={text}
            onChange={(event) => setText(event.target.value)}
            placeholder="描述镜头、主体、动作、镜头语言与声音…"
            spellCheck={false}
            rows={14}
          />
        ) : activeMode === "beats" ? (
          <div className="beat-editor">
            <p className="muted small row gap-1">
              <Columns3 size={12} />
              每个窗口一段，保存时用 <code> || </code> 拼成一条提示词。窗口数与时间区间由「时长 / 窗口参数」决定。
            </p>
            {beats.map((beat, index) => {
              const isWindow = index < windows;
              const empty = !beat.trim();
              return (
                <div
                  key={index}
                  className={clsx("beat-row", isWindow && empty && "is-missing", !isWindow && "is-extra")}
                  data-field={isWindow ? `prompt.beat.${index}` : undefined}
                >
                  <div className="beat-row-head">
                    <span className="beat-row-title">
                      窗口 {index + 1}
                      <span className="muted small mono"> {windowSpan(index)}</span>
                    </span>
                    {isWindow ? (
                      empty ? <Badge tone="warn">空</Badge> : <Badge tone="success">{beat.trim().length} 字</Badge>
                    ) : (
                      <Badge tone="warn">多余，会被忽略</Badge>
                    )}
                    {beats.length > 1 && (
                      <button
                        type="button"
                        className="beat-row-remove"
                        aria-label={`删除窗口 ${index + 1} 提示`}
                        onClick={() => writeBeats(beats.filter((_, i) => i !== index))}
                      >
                        <X size={13} />
                      </button>
                    )}
                  </div>
                  <textarea
                    className="input textarea section-textarea"
                    value={beat}
                    onChange={(event) => {
                      const next = [...beats];
                      next[index] = event.target.value;
                      writeBeats(next);
                    }}
                    placeholder={
                      isWindow
                        ? `窗口 ${index + 1} 发生什么（约 ${((windowPlan?.windowFrames ?? 0) / 24).toFixed(2)} 秒内容）…`
                        : ""
                    }
                    spellCheck={false}
                    rows={3}
                  />
                </div>
              );
            })}
            <div className="row gap-2">
              <Button variant="ghost" size="sm" icon={<Plus size={13} />} onClick={() => writeBeats([...beats, ""])}>
                追加一段
              </Button>
              <span className={clsx("small", windowPlan && windowPlan.beats !== windows && "warn-text")}>
                已写 {beats.filter((beat) => beat.trim()).length} 段 / 需要 {windows} 段
              </span>
            </div>
          </div>
        ) : (
          <>
            {parsed.preamble && (
              <div className="section-preamble">
                <div className="muted small">分区之前的自由文本（保留，不参与分段编辑）</div>
                <pre className="preformatted small">{parsed.preamble}</pre>
              </div>
            )}
            <div className="section-editor">
              {SIX_SECTIONS.map((section) => (
                <div
                  key={section}
                  className={clsx("section-row", !present.includes(section) && "is-missing")}
                  data-field={`prompt.text.${section}`}
                >
                  <label className="section-row-head" htmlFor={`sec-${section}`}>
                    <code>{section}</code>
                    <span className="muted small">{SECTION_LABELS[section]}</span>
                    {present.includes(section) ? <Badge tone="success">已写</Badge> : <Badge tone="warn">缺失</Badge>}
                  </label>
                  <textarea
                    id={`sec-${section}`}
                    className="input textarea section-textarea"
                    value={parsed.sections[section]}
                    onChange={(event) => setSection(section, event.target.value)}
                    placeholder={`${SECTION_LABELS[section]}…`}
                    spellCheck={false}
                    rows={section === "detailed_description" ? 6 : 2}
                  />
                </div>
              ))}
            </div>
          </>
        )}

        <div className="prompt-meta">
          <span>{text.length} 字符</span>
          <span>{text.split(/\r?\n/).length} 行</span>
          <span className="row gap-1">
            <Braces size={12} />
            <code>&lt;Picture N&gt;</code> 引用：{pictures.length > 0 ? pictures.map((i) => `<Picture ${i}>`).join(" ") : "—"}
          </span>
          <span className={clsx("row gap-1", wantsDialogue && dialogueTags === 0 && "warn-text")}>
            <Languages size={12} />
            台词标签：{dialogueTags}
          </span>
          {present.length > 0 && <span>六段：{present.length}/6</span>}
          {hintFor(present.length, text) && (
            <span className="muted row gap-1">
              <Sparkles size={12} />
              {hintFor(present.length, text)}
            </span>
          )}
        </div>

        {wantsDialogue && dialogueTags === 0 && (
          <p className="warn-text small row gap-1">
            <TriangleAlert size={12} />
            描述中出现说话/唱歌，但没有 <code>&lt;d&gt;[English] …&lt;/d&gt;</code> 台词标签，音频可能生成乱码。
          </p>
        )}

        <div className="negative-block">
          <button
            type="button"
            className="negative-toggle"
            aria-expanded={showNegative}
            onClick={() => setShowNegative((value) => !value)}
          >
            负面提示词 {spec.prompt.negative ? "· 已填写" : "· 空"}
            <span className="muted small">{negativeDisabled ? "（cfg ≤ 1.0，不生效）" : ""}</span>
          </button>
          {showNegative && (
            <Tooltip content={negativeDisabled ? "cfg ≤ 1.0 时负面提示词不生效" : ""}>
              <textarea
                className="input textarea"
                data-field="prompt.negative"
                value={spec.prompt.negative}
                onChange={(event) => {
                  const base = latestSpec();
                  onChange({ ...base, prompt: { ...base.prompt, negative: event.target.value } });
                }}
                placeholder="不想出现的元素…"
                spellCheck={false}
                rows={3}
                disabled={negativeDisabled}
              />
            </Tooltip>
          )}
        </div>
      </div>
    </section>
  );
}

function hintFor(presentCount: number, text: string): string {
  if (!text.trim()) return "先写一句 summary，再补 detailed_description。";
  if (presentCount === 0) return "纯文本会在校验里被提醒补六段结构。";
  if (presentCount < 6) return `还差 ${6 - presentCount} 个小节，可用“插入六段骨架”补齐。`;
  return "";
}

