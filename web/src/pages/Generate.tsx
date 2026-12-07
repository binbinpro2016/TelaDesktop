import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Command, ListChecks, Play, TriangleAlert } from "lucide-react";
import { api, ApiError } from "../lib/api";
import type { Bootstrap, Spec, SpecIssue } from "../lib/types";
import { useCommandPreview, useModes, useValidation } from "../lib/queries";
import { applyFix, isAutoFixable, specKey } from "../lib/spec";
import { queueHash } from "../lib/router";
import { useWorkbench } from "../stores/workbench";
import { toast } from "../stores/toasts";
import { Badge, Button, Card, CardBody, Spinner, Tooltip, usePageMeta } from "../components/ui";
import { ModePicker } from "../components/workbench/ModePicker";
import { AssetSlots } from "../components/workbench/AssetSlots";
import { PromptEditor } from "../components/workbench/PromptEditor";
import { ParamsPanel } from "../components/workbench/ParamsPanel";
import { CommandModal, IssueList, IssueModal, IssueSummary } from "../components/workbench/IssueList";
import { CommandPreviewPanel } from "../components/workbench/CommandPreview";
import { DraftBar } from "../components/workbench/DraftBar";

const DEBOUNCE_MS = 350;

export function GeneratePage({
  bootstrap,
  onNavigate,
}: {
  bootstrap: Bootstrap;
  onNavigate: (hash: string) => void;
}) {
  usePageMeta("生成工作台", "选素材 · 写提示词 · 校验 · 命令预览");

  const modesQuery = useModes();
  const spec = useWorkbench((state) => state.spec);
  const draftId = useWorkbench((state) => state.draftId);
  const dirty = useWorkbench((state) => state.dirty);
  const title = useWorkbench((state) => state.title);
  const setSpec = useWorkbench((state) => state.setSpec);
  const loadDraft = useWorkbench((state) => state.loadDraft);
  const startNew = useWorkbench((state) => state.startNew);
  const markSaved = useWorkbench((state) => state.markSaved);
  const setSaving = useWorkbench((state) => state.setSaving);
  const queryClient = useQueryClient();

  const [initError, setInitError] = useState("");
  const [issueOpen, setIssueOpen] = useState(false);
  const [commandOpen, setCommandOpen] = useState(false);
  const [debounced, setDebounced] = useState<Spec | null>(null);
  const [recommended, setRecommended] = useState<Spec | null>(null);
  const adoptedRef = useRef<string>("");

  // -- bootstrap: load "main" draft, else fall back to mode defaults ----
  useEffect(() => {
    if (spec || !modesQuery.data) return;
    let cancelled = false;
    api
      .draft("main")
      .then((result) => {
        if (!cancelled) loadDraft(result.draft);
      })
      .catch(async () => {
        try {
          const result = await api.defaults("ref2va-swap");
          if (cancelled) return;
          startNew(result.spec);
          // Keep the recommended snapshot so "恢复推荐" works before any edit.
          const rec = await api.defaults(result.spec.mode);
          if (!cancelled) setRecommended(rec.spec);
        } catch (error) {
          if (!cancelled) setInitError(error instanceof ApiError ? error.message : "无法创建草稿");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [loadDraft, modesQuery.data, spec, startNew]);

  // -- debounce spec changes before hitting the backend ----------------
  useEffect(() => {
    if (!spec) return;
    const timer = window.setTimeout(() => setDebounced(spec), DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [spec]);

  const validation = useValidation(debounced);
  const preview = useCommandPreview(debounced, debounced !== null);
  const issues = validation.data?.issues ?? [];
  const summary = validation.data?.summary;

  useEffect(() => {
    if (validation.data) useWorkbench.getState().setIssues(validation.data.issues);
  }, [validation.data]);

  // -- adopt server-side snapping exactly once per distinct result -----
  // Only adopt when the result describes the *current* spec; otherwise a
  // response for the previous debounce window would revert what the user is
  // typing right now. Adopting marks the draft dirty so the snapped values
  // are persisted by autosave.
  useEffect(() => {
    const normalized = validation.data?.spec;
    if (!normalized || !spec || !debounced || specKey(debounced) !== specKey(spec)) return;
    const incoming = specKey(normalized);
    if (incoming === specKey(spec)) return;
    if (adoptedRef.current === incoming) return;
    adoptedRef.current = incoming;
    setSpec(normalized);
  }, [debounced, setSpec, spec, validation.data]);

  // -- autosave: 1.2s after the last edit ------------------------------
  const save = useMutation({
    mutationFn: (payload: { id: string; title: string; spec: Spec }) =>
      api.saveDraft(payload.id, payload.spec, payload.title),
    onMutate: () => setSaving(true),
    onSuccess: (result) => {
      markSaved(result.draft);
      void queryClient.invalidateQueries({ queryKey: ["drafts"] });
    },
    onError: (error) => {
      setSaving(false);
      toast.error("自动保存失败", error instanceof ApiError ? error.message : String(error));
    },
  });

  useEffect(() => {
    if (!spec || !dirty) return;
    const timer = window.setTimeout(() => {
      save.mutate({ id: draftId, title, spec });
    }, 1200);
    return () => window.clearTimeout(timer);
    // `save` is a stable mutation object; only spec/dirty/title should retrigger.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dirty, draftId, spec, title]);

  // -- mode switch: adopt the mode's recommended defaults --------------
  const switchMode = useCallback(
    async (mode: string) => {
      if (!spec || mode === spec.mode) return;
      try {
        const result = await api.defaults(mode);
        setRecommended(result.spec);
        // Keep assets + prompt; take the mode's sampling/output/quant defaults.
        setSpec({
          ...result.spec,
          refs: spec.refs,
          firstFrame: spec.firstFrame,
          lastFrame: spec.lastFrame,
          prompt: spec.prompt,
          model: { ...result.spec.model, checkpoint: spec.model.checkpoint, loras: spec.model.loras },
          output: { ...result.spec.output, dir: spec.output.dir, name: spec.output.name, seed: spec.output.seed },
        });
      } catch (error) {
        toast.error("切换模式失败", error instanceof ApiError ? error.message : String(error));
      }
    },
    [setSpec, spec],
  );

  const restoreRecommended = useCallback(() => {
    if (!spec) return;
    const base = recommended ?? null;
    if (!base) return;
    setSpec({ ...spec, sampling: base.sampling });
    toast.info("已恢复该模式推荐的采样参数");
  }, [recommended, setSpec, spec]);

  const fixIssue = useCallback(
    (issue: SpecIssue) => {
      if (!spec || !isAutoFixable(issue)) return;
      setSpec(applyFix(spec, issue));
      toast.info("已应用修复", issue.fix?.label);
    },
    [setSpec, spec],
  );

  const loadById = useCallback(
    async (id: string) => {
      try {
        const result = await api.draft(id);
        loadDraft(result.draft);
      } catch (error) {
        toast.error("无法读取草稿", error instanceof ApiError ? error.message : String(error));
      }
    },
    [loadDraft],
  );

  const newDraft = useCallback(async () => {
    try {
      const result = await api.defaults(spec?.mode ?? "ref2va-swap");
      startNew(result.spec, "main", "主草稿");
      setRecommended(result.spec);
      void queryClient.invalidateQueries({ queryKey: ["drafts"] });
    } catch (error) {
      toast.error("无法新建草稿", error instanceof ApiError ? error.message : String(error));
    }
  }, [queryClient, spec?.mode, startNew]);

  // -- start a render --------------------------------------------------
  const startJob = useCallback(async () => {
    if (!spec) return;
    if ((summary?.block ?? 0) > 0) {
      setIssueOpen(true);
      toast.warn("还有阻断项", "修掉阻断项后才能开始生成");
      return;
    }
    if (!summary) {
      toast.info("校验尚未完成", "稍等一秒再点开始");
      return;
    }
    try {
      const result = await api.createJob(spec, title);
      toast.success("已加入队列", result.job.id);
      void queryClient.invalidateQueries({ queryKey: ["jobs"] });
      onNavigate(queueHash(result.job.id));
    } catch (error) {
      if (error instanceof ApiError) {
        toast.error("无法开始生成", error.detail ? `${error.message}：${error.detail}` : error.message);
      } else {
        toast.error("无法开始生成", String(error));
      }
    }
  }, [onNavigate, queryClient, spec, summary, title]);

  const startPending = useRef(false);
  const startOnce = useCallback(() => {
    if (startPending.current) return;
    startPending.current = true;
    void startJob().finally(() => {
      startPending.current = false;
    });
  }, [startJob]);

  // -- Ctrl+Enter starts the render ------------------------------------
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
        event.preventDefault();
        if ((summary?.block ?? 0) > 0) {
          setIssueOpen(true);
          toast.warn("还有阻断项", "修掉阻断项后才能开始生成");
          return;
        }
        startOnce();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [startOnce, summary]);

  const modeMeta = modesQuery.data?.modes.find((mode) => mode.id === (spec?.mode ?? ""));
  const blockCount = summary?.block ?? 0;
  const warnCount = summary?.warn ?? 0;
  const infoCount = summary?.info ?? 0;
  const valid = summary?.ok ?? false;
  const checking = validation.isFetching || preview.isFetching;

  const issueGroups = useMemo(() => summarizeLevels(issues), [issues]);

  if (initError) {
    return (
      <div className="page">
        <Card>
          <CardBody>
            <h2>工作台无法初始化</h2>
            <p className="muted">{initError}</p>
            <div className="row gap-2">
              <Button variant="primary" onClick={() => window.location.reload()}>
                重新加载
              </Button>
              <Button variant="ghost" onClick={() => onNavigate("#/settings/engine")}>
                检查引擎
              </Button>
            </div>
          </CardBody>
        </Card>
      </div>
    );
  }

  if (!spec || !modesQuery.data) {
    return (
      <div className="page workbench-loading">
        <Spinner size={18} /> 正在读取模式与草稿…
      </div>
    );
  }

  return (
    <div className="page workbench-page">
      <div className="workbench-head">
        <div>
          <h2>{modeMeta?.label ?? spec.mode}</h2>
          <p className="muted small">{modeMeta?.description ?? "未识别的模式"}</p>
        </div>
        <div className="row gap-2 wrap">
          <Badge tone="accent">{spec.mode}</Badge>
          <Badge tone="neutral">{modeMeta?.output ?? "mp4"}</Badge>
          {bootstrap.app.dev && <Badge tone="warn">DEV</Badge>}
        </div>
      </div>

      <DraftBar spec={spec} onLoad={(id) => void loadById(id)} onNew={() => void newDraft()} />

      <div className="workbench-grid">
        <div className="workbench-col">
          <ModePicker modes={modesQuery.data.modes} current={spec.mode} onSelect={(mode) => void switchMode(mode)} />
          <AssetSlots spec={spec} onChange={setSpec} />
          <PromptEditor spec={spec} onChange={setSpec} />
        </div>
        <div className="workbench-col is-side">
          <ParamsPanel spec={spec} onChange={setSpec} recommended={recommended} onRestoreRecommended={restoreRecommended} />
        </div>
      </div>

      <div className={clsx("workbench-footer", blockCount > 0 && "has-block")}>
        <IssueSummary
          block={blockCount}
          warn={warnCount}
          info={infoCount}
          ok={valid}
          onOpen={() => setIssueOpen(true)}
        />
        {checking && <Spinner size={13} />}
        <span className="muted small">
          {issueGroups.block > 0 ? `${issueGroups.block} 阻断项需要修复` : "阻断项为 0 时才允许出片"}
        </span>
        <span className="spacer" />
        <Button variant="ghost" icon={<ListChecks size={14} />} onClick={() => setIssueOpen(true)}>
          校验详情
        </Button>
        <Button variant="secondary" icon={<Command size={14} />} onClick={() => setCommandOpen(true)}>
          命令预览
        </Button>
        <Tooltip content={blockCount > 0 ? "先修掉阻断项" : "入队并跳到任务队列（Ctrl+Enter）"}>
          <span>
            <Button
              variant="primary"
              icon={<Play size={15} />}
              onClick={startOnce}
              disabled={blockCount > 0 || !valid}
            >
              开始生成
            </Button>
          </span>
        </Tooltip>
      </div>

      {issues.length > 0 && (
        <Card className="workbench-inline-issues">
          <CardBody>
            <IssueList issues={issues.slice(0, 4)} onFix={fixIssue} onNavigate={onNavigate} compact />
            {issues.length > 4 && (
              <Button variant="ghost" size="sm" onClick={() => setIssueOpen(true)}>
                查看全部 {issues.length} 项
              </Button>
            )}
          </CardBody>
        </Card>
      )}

      <p className="muted small row gap-1">
        <TriangleAlert size={12} />
        「开始生成」会用当前 Spec 入队并跳到队列页；取消、日志与失败诊断在队列页查看。结果预览与作品库在 M1-D 提供。
      </p>

      <IssueModal open={issueOpen} onOpenChange={setIssueOpen} issues={issues} onFix={fixIssue} onNavigate={onNavigate} />
      <CommandModal open={commandOpen} onOpenChange={setCommandOpen}>
        <CommandPreviewPanel result={preview.data} loading={preview.isFetching} />
      </CommandModal>
    </div>
  );
}

function summarizeLevels(issues: SpecIssue[]): { block: number; warn: number; info: number } {
  const result = { block: 0, warn: 0, info: 0 };
  for (const issue of issues) {
    if (issue.level === "block") result.block += 1;
    else if (issue.level === "warn") result.warn += 1;
    else result.info += 1;
  }
  return result;
}
