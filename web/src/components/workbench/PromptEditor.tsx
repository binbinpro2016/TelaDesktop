import clsx from "clsx";
import { Braces, FileText, Languages, Sparkles, TriangleAlert, Wand2 } from "lucide-react";
import { useMemo, useState } from "react";
import type { Spec, SpecIssue } from "../../lib/types";
import {
  SECTION_LABELS,
  SIX_SECTIONS,
  countDialogueTags,
  countPictureRefs,
  hasDialogueIntent,
  joinPrompt,
  mergeSkeleton,
  presentSections,
  splitPrompt,
  type SixSection,
} from "../../lib/spec";
import { Badge, Button, Tooltip } from "../ui";
import { useWorkbench } from "../../stores/workbench";

type Mode = "text" | "sections";

export function PromptEditor({
  spec,
  onChange,
  notice = null,
}: {
  spec: Spec;
  onChange: (spec: Spec) => void;
  /** 分窗渲染时提示词段数与窗口数不匹配（后端 V28），直接显示在编辑器里。 */
  notice?: SpecIssue | null;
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

  return (
    <section className="wb-card" aria-label="提示词">
      <header className="wb-card-head">
        <FileText size={15} />
        <h3>提示词</h3>
        <div className="segmented" role="tablist" aria-label="提示词编辑方式">
          <button
            type="button"
            role="tab"
            aria-selected={mode === "text"}
            className={clsx(mode === "text" && "is-active")}
            onClick={() => setMode("text")}
          >
            纯文本
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "sections"}
            className={clsx(mode === "sections" && "is-active")}
            onClick={() => setMode("sections")}
          >
            六段式
          </button>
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
        {mode === "text" ? (
          <textarea
            className="input textarea prompt-textarea mono"
            data-field="prompt.text"
            value={text}
            onChange={(event) => setText(event.target.value)}
            placeholder="描述镜头、主体、动作、镜头语言与声音…"
            spellCheck={false}
            rows={14}
          />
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

