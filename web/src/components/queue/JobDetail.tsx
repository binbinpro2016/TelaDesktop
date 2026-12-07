import clsx from "clsx";
import { Clock, Cpu, FileText, Gauge } from "lucide-react";
import type { Job } from "../../lib/types";
import { Badge, Button, KeyValue, Progress } from "../ui";
import { dateTime } from "../../lib/format";
import { STATUS_LABEL, STATUS_TONE, formatDuration, statusIcon } from "./JobList";
import { ArtifactList, CommandBlock, ErrorCard, LogPanel } from "./LogPanel";
import type { JobLogLine } from "../../lib/types";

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
  const pct = progress?.pct;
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

      {job.status === "running" && (
        <div className="job-progress-card">
          <div className="row gap-2">
            <Gauge size={14} />
            <span className="muted small">{progress?.phase || "运行中"}</span>
            <span className="spacer" />
            <span className="mono small">
              {pct !== null && pct !== undefined ? `${pct.toFixed(1)}%` : "进度未知"}
            </span>
          </div>
          {pct !== null && pct !== undefined ? (
            <Progress value={pct} height={6} />
          ) : (
            <Progress indeterminate height={6} />
          )}
          <p className="muted small">
            {pct === null || pct === undefined
              ? "引擎没有输出可解析的进度，只显示运行时长。"
              : progress?.step !== null && progress?.total !== null
                ? `第 ${progress?.step} / ${progress?.total} 步`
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
            <CommandBlock argv={job.argv ?? []} display={job.display} />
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
