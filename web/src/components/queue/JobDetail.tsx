import clsx from "clsx";
import { Clock, Cpu, FileText, Gauge } from "lucide-react";
import { useEffect, useState } from "react";
import type { Job } from "../../lib/types";
import { Badge, Button, KeyValue, Progress } from "../ui";
import { dateTime } from "../../lib/format";
import { STATUS_LABEL, STATUS_TONE, formatDuration, statusIcon } from "./JobList";
import { ArtifactList, CommandBlock, ErrorCard, LogPanel } from "./LogPanel";
import type { JobLogLine } from "../../lib/types";

/** Human labels for the phases the runner reports from tela's log lines. */
const PHASE_LABEL: Record<string, string> = {
  starting: "启动引擎",
  loading: "加载权重",
  encoding: "编码提示词",
  sampling: "采样中",
  rendering: "渲染中",
  decoding: "解码 / 封装",
  saving: "写入文件",
  done: "已完成",
};

const PHASE_HINT: Record<string, string> = {
  starting: "引擎进程已启动，正在初始化。",
  loading: "正在把模型权重读入显存；这一步通常比采样更久。",
  encoding: "正在编码提示词与参考素材；出现 step n/m 后会切换为百分比。",
  decoding: "采样已完成，正在解码并封装输出。",
  saving: "正在写入输出文件。",
};

/**
 * Label for the progress card.
 *
 * A finished job must never keep describing the phase it was in when the engine
 * exited: the runner stops reporting the moment the process ends, so the last
 * live phase (usually `saving`) would stay on screen and read as "still writing
 * the output file" after the job already succeeded.
 */
function phaseLabel(status: Job["status"], phase: string | undefined): string {
  if (status === "succeeded") return PHASE_LABEL.done;
  return PHASE_LABEL[phase ?? ""] ?? "运行中";
}

/** Ticking "已运行 mm:ss" so a job without a percentage still looks alive. */
function Elapsed({ startedAt }: { startedAt: string | null }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  if (!startedAt) return null;
  const started = Date.parse(startedAt);
  if (!Number.isFinite(started)) return null;
  const seconds = Math.max(0, (now - started) / 1000);
  return <span className="mono small">已运行 {formatDuration(seconds)}</span>;
}

export function JobDetail({
  job,
  logs,
  logsLoading,
  onReveal,
  onOpenLibrary,
}: {
  job: Job;
  logs: JobLogLine[];
  logsLoading: boolean;
  onReveal?: () => void;
  onOpenLibrary?: () => void;
}) {
  const progress = job.progress;
  // A succeeded job is done by definition; trust the status over a progress block
  // that may still carry the phase the engine was in when it exited.
  const succeeded = job.status === "succeeded";
  const pct = succeeded ? 100 : progress?.pct;
  return (
    <div className="job-detail">
      <header className="job-detail-head">
        <div className="job-detail-title">
          <h2>{job.title || job.mode}</h2>
          <p className="muted small mono">{job.id}</p>
        </div>
        <div className="row gap-2 wrap">
          <Badge tone={STATUS_TONE[job.status]} dot>
            {statusIcon(job.status)} {STATUS_LABEL[job.status]}
          </Badge>
          <Badge tone="neutral">{job.mode}</Badge>
          {job.engineVersion && <Badge tone="info">tela {job.engineVersion}</Badge>}
        </div>
      </header>

      {(job.status === "running" || job.status === "succeeded") && (
        <div className="job-progress-card">
          <div className="row gap-2">
            <Gauge size={14} />
            <span className="muted small">{phaseLabel(job.status, progress?.phase)}</span>
            {job.status === "running" && <Elapsed startedAt={job.startedAt} />}
            <span className="spacer" />
            <span className="mono small">
              {pct !== null && pct !== undefined ? `${pct.toFixed(1)}%` : "进行中（无百分比）"}
            </span>
          </div>
          {pct !== null && pct !== undefined ? (
            <Progress value={pct} height={6} />
          ) : (
            <Progress indeterminate height={6} />
          )}
          <p className="muted small">
            {succeeded
              ? typeof progress?.step === "number" && typeof progress?.total === "number"
                ? `已完成，共 ${progress.total} 步`
                : "已完成，产物已写入输出目录。"
              : pct === null || pct === undefined
                ? PHASE_HINT[progress?.phase ?? ""] ??
                  "引擎还没有输出可解析的进度，先显示已运行时长；出现 step n/m 后会切换为百分比。"
                : typeof progress?.step === "number" && typeof progress?.total === "number"
                  ? `第 ${progress.step} / ${progress.total} 步`
                  : "已解析到百分比"}
          </p>
        </div>
      )}

      {job.error && (
        <ErrorCard error={job.error} exitCode={job.exitCode} rawTail={logs.slice(-30).map((item) => item.line).join("\n")} />
      )}

      <section className="wb-card">
        <header className="wb-card-head">
          <Clock size={15} />
          <h3>运行信息</h3>
        </header>
        <div className="wb-card-body">
          <div className="job-kv-grid">
            <KeyValue label="创建">{dateTime(job.createdAt)}</KeyValue>
            <KeyValue label="开始">{job.startedAt ? dateTime(job.startedAt) : "—"}</KeyValue>
            <KeyValue label="结束">{job.finishedAt ? dateTime(job.finishedAt) : "—"}</KeyValue>
            <KeyValue label="耗时">{formatDuration(job.durationS)}</KeyValue>
            <KeyValue label="退出码">{job.exitCode ?? "—"}</KeyValue>
            <KeyValue label="PID">{job.pid ?? "—"}</KeyValue>
          </div>
          <KeyValue label="输出" mono>
            {job.outputPath || "未设置输出目录"}
          </KeyValue>
        </div>
      </section>

      <section className="wb-card">
        <header className="wb-card-head">
          <FileText size={15} />
          <h3>产物</h3>
          {job.artifacts.length > 0 && (
            <Button variant="ghost" size="sm" onClick={() => onOpenLibrary?.()}>
              在作品库查看
            </Button>
          )}
        </header>
        <div className="wb-card-body">
          <ArtifactList artifacts={job.artifacts} onReveal={onReveal} />
          <p className="muted small">图片显示缩略图，视频可直接播放；完整参数与一键复现在作品库。</p>
        </div>
      </section>

      <section className="wb-card">
        <header className="wb-card-head">
          <Cpu size={15} />
          <h3>命令</h3>
        </header>
        <div className="wb-card-body">
          {job.display ? (
            <CommandBlock argv={job.argv ?? []} display={job.display} jobId={job.id} />
          ) : (
            <p className="muted small">没有命令记录。</p>
          )}
        </div>
      </section>

      <section className="wb-card">
        <header className="wb-card-head">
          <span className={clsx("status-dot", job.status === "running" ? "is-ok" : "")} />
          <h3>日志</h3>
          <span className="muted small">stdout + stderr 合并</span>
        </header>
        <div className="wb-card-body">
          <LogPanel lines={logs} loading={logsLoading} />
        </div>
      </section>
    </div>
  );
}

export function EmptyDetail() {
  return (
    <div className="job-detail-empty">
      <Clock size={22} />
      <h3>选择一个任务</h3>
      <p className="muted small">左侧列表里的任务会显示进度、诊断、产物与完整日志。</p>
    </div>
  );
}
