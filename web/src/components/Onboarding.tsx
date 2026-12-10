import { useMutation, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  CircleAlert,
  Cpu,
  FolderCog,
  PackageCheck,
  Rocket,
  ShieldCheck,
  Sparkles,
  Waypoints,
} from "lucide-react";
import { useMemo, useState } from "react";
import { api, ApiError } from "../lib/api";
import type { Bootstrap } from "../lib/types";
import { gb } from "../lib/format";
import { toast } from "../stores/toasts";
import { useUiStore } from "../stores/ui";
import { PathPicker } from "./PathPicker";
import { Badge, Button, InlineAlert, Modal, Spinner, StatusPill } from "./ui";

const STEPS = [
  { key: "hardware", label: "硬件" },
  { key: "engine", label: "引擎" },
  { key: "paths", label: "路径" },
  { key: "done", label: "完成" },
] as const;

export function Onboarding({
  open,
  bootstrap,
  onClose,
}: {
  open: boolean;
  bootstrap: Bootstrap;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const dismissWizard = useUiStore((state) => state.dismissWizard);
  const [step, setStep] = useState(0);
  const [models, setModels] = useState(bootstrap.settings.settings.paths.models || "");
  const [output, setOutput] = useState(bootstrap.settings.settings.paths.output || "");
  const [verifyResult, setVerifyResult] = useState<null | { ok: boolean; message: string }>(null);

  const hardware = bootstrap.hardware;
  const engine = bootstrap.engine.active;
  const current = STEPS[step];

  const verify = useMutation({
    mutationFn: () => api.verify(engine?.version),
    onSuccess: (result) => {
      setVerifyResult({
        ok: result.verify.ok,
        message: result.verify.ok ? `tela ${result.verify.version} · ${result.verify.output}` : "版本号不一致",
      });
      void queryClient.invalidateQueries({ queryKey: ["engine"] });
    },
    onError: (error) => {
      setVerifyResult({ ok: false, message: error instanceof ApiError ? error.message : String(error) });
    },
  });

  const save = useMutation({
    mutationFn: () =>
      api.saveSettings({
        ui: { onboarded: true },
        paths: {
          models: models.trim(),
          output: output.trim(),
        },
      }),
    onSuccess: () => {
      toast.success("设置完成", "可以从总览进入引擎与诊断工具");
      void queryClient.invalidateQueries({ queryKey: ["bootstrap"] });
      void queryClient.invalidateQueries({ queryKey: ["settings"] });
      onClose();
    },
    onError: (error) => toast.error("保存失败", error instanceof ApiError ? error.message : String(error)),
  });

  const skip = () => {
    dismissWizard();
    onClose();
  };

  const stepBody = useMemo(() => {
    switch (current.key) {
      case "hardware":
        return <HardwareStep bootstrap={bootstrap} />;
      case "engine":
        return (
          <div className="wizard-body">
            <div className="wizard-hero">
              <span className={clsx("wizard-icon", engine ? "is-ok" : "is-warn")}>
                <Waypoints size={22} />
              </span>
              <div>
                <h3>{engine ? `tela ${engine.version} 已就绪` : "尚未安装引擎"}</h3>
                <p className="muted">
                  {engine
                    ? `${engine.abi ? `ABI ${engine.abi} · ` : ""}${engine.path}`
                    : "可以稍后在 设置 → 引擎 中在线安装或导入 Windows 发布包。"}
                </p>
              </div>
            </div>
            {engine ? (
              <>
                <div className="wizard-check-row">
                  <Button
                    variant="secondary"
                    size="sm"
                    icon={verify.isPending ? <Spinner size={13} /> : <ShieldCheck size={14} />}
                    onClick={() => verify.mutate()}
                    loading={verify.isPending}
                  >
                    验证引擎
                  </Button>
                  {verifyResult && (
                    <StatusPill tone={verifyResult.ok ? "ok" : "error"}>
                      {verifyResult.message}
                    </StatusPill>
                  )}
                </div>
                <InlineAlert tone="info">
                  安装包内置构建时的最新稳定版。可在设置中检查更新；更新时旧版本会保留为备份，支持一键回滚。
                </InlineAlert>
              </>
            ) : bootstrap.hardware.readiness.supported ? (
              <InlineAlert tone="warn" title="可以继续完成向导">
                引擎缺失不影响路径设置与诊断。进入主界面后可在 设置 → 引擎 安装。
              </InlineAlert>
            ) : (
              <InlineAlert tone="danger" title="当前硬件不支持 tela，安装引擎也无法出片">
                {bootstrap.hardware.readiness.reasons[0] || bootstrap.hardware.readiness.detail} 设置 → 引擎 的下载与导入已停用；
                更换到 RTX 30/40/50 后可重新安装。
              </InlineAlert>
            )}
          </div>
        );
      case "paths":
        return (
          <div className="wizard-body">
            <div className="wizard-hero">
              <span className="wizard-icon is-ok">
                <FolderCog size={22} />
              </span>
              <div>
                <h3>配置模型与输出目录</h3>
                <p className="muted">模型根是唯一写入目标；输出目录用于存放生成结果（M1 起使用）。</p>
              </div>
            </div>
            <div className="form-stack">
              <label className="field">
                <span className="field-label">模型根目录（TELA_MODELS）</span>
                <PathPicker
                  value={models}
                  onChange={setModels}
                  title="选择模型根目录"
                  placeholder={bootstrap.settings.resolved.models}
                  hint="可留空使用默认 ~/.tela/models"
                />
              </label>
              <label className="field">
                <span className="field-label">输出目录（TELA_OUTPUT_DIR）</span>
                <PathPicker
                  value={output}
                  onChange={setOutput}
                  title="选择输出目录"
                  placeholder={bootstrap.settings.resolved.output}
                  hint="可留空使用默认 ~/tela-output"
                />
              </label>
            </div>
            <InlineAlert tone="info">
              已检测到 ComfyUI 模型目录时，应用会只读复用已有模型；不会修改该目录。
            </InlineAlert>
          </div>
        );
      default:
        return (
          <div className="wizard-body">
            <div className="wizard-complete">
              <span className="wizard-complete-icon">
                <Rocket size={30} />
              </span>
              <h3>准备就绪</h3>
              <p className="muted">生成工作台、任务队列与作品库已可用；下一步可以到「资产」查看模型扫描结果。</p>
            </div>
            <div className="wizard-summary">
              <SummaryRow label="GPU" value={`${hardware.gpu.name || "未检测到"} · ${gb(hardware.gpu.memoryMb)}`} ok={hardware.readiness.supported} />
              <SummaryRow label="引擎" value={engine ? `tela ${engine.version}` : "未安装"} ok={Boolean(engine)} />
              <SummaryRow label="模型根" value={models || bootstrap.settings.resolved.models} ok />
              <SummaryRow label="输出目录" value={output || bootstrap.settings.resolved.output} ok />
            </div>
            <InlineAlert tone="info">
              进入主界面后建议运行一次“环境体检”，并确认模型文件是否完整。
            </InlineAlert>
          </div>
        );
    }
  }, [bootstrap, current.key, engine, hardware, models, output, verify, verifyResult]);

  return (
    <Modal
      open={open}
      onOpenChange={(next) => {
        if (!next) skip();
      }}
      title={
        <span className="wizard-title">
          <Sparkles size={18} /> 欢迎使用 Tela Desktop
        </span>
      }
      description="三步完成环境确认。之后可随时在设置中重新运行。"
      size="lg"
      preventClose
      footer={
        <>
          <Button variant="ghost" onClick={skip}>
            稍后再说
          </Button>
          <span className="spacer" />
          {step > 0 && (
            <Button variant="secondary" icon={<ArrowLeft size={14} />} onClick={() => setStep((value) => Math.max(0, value - 1))}>
              上一步
            </Button>
          )}
          {step < STEPS.length - 1 ? (
            <Button variant="primary" trailing={<ArrowRight size={14} />} onClick={() => setStep((value) => Math.min(STEPS.length - 1, value + 1))}>
              下一步
            </Button>
          ) : (
            <Button variant="primary" icon={<Check size={15} />} onClick={() => save.mutate()} loading={save.isPending}>
              完成设置
            </Button>
          )}
        </>
      }
    >
      <div className="wizard-steps">
        {STEPS.map((item, index) => (
          <div key={item.key} className={clsx("wizard-step", index === step && "is-active", index < step && "is-done")}>
            <span className="wizard-step-dot">{index < step ? <Check size={11} /> : index + 1}</span>
            <span>{item.label}</span>
            {index < STEPS.length - 1 && <span className="wizard-step-line" />}
          </div>
        ))}
      </div>
      {stepBody}
    </Modal>
  );
}

function HardwareStep({ bootstrap }: { bootstrap: Bootstrap }) {
  const hardware = bootstrap.hardware;
  const readiness = hardware.readiness;
  return (
    <div className="wizard-body">
      <div className="wizard-hero">
        <span className={clsx("wizard-icon", readiness.supported ? "is-ok" : "is-error")}>
          <Cpu size={22} />
        </span>
        <div>
          <h3>{hardware.gpu.name || "未检测到 NVIDIA GPU"}</h3>
          <p className="muted">
            {hardware.gpu.smArch ? `${hardware.gpu.smArch} · 计算能力 ${hardware.gpu.computeCap} · ` : ""}
            {gb(hardware.gpu.memoryMb)} 显存 · 驱动 {hardware.gpu.driver || "—"}
          </p>
        </div>
        <span className="spacer" />
        <Badge tone={readiness.supported ? "success" : "danger"}>{readiness.level === "ok" ? "就绪" : readiness.level === "warn" ? "受限" : "不支持"}</Badge>
      </div>

      <div className="wizard-facts">
        <div className="wizard-fact">
          <span className="muted small">CUDA 上限</span>
          <strong>{hardware.driverCudaCeiling || "—"}</strong>
        </div>
        <div className="wizard-fact">
          <span className="muted small">主机内存</span>
          <strong>{gb(hardware.host.totalMb)}</strong>
        </div>
        <div className="wizard-fact">
          <span className="muted small">操作系统</span>
          <strong className="small">{hardware.platform.os}</strong>
        </div>
      </div>

      {readiness.supported ? (
        <InlineAlert tone="success" title="硬件满足 tela 要求">
          {readiness.detail}
        </InlineAlert>
      ) : (
        <InlineAlert tone="danger" title={readiness.title}>
          <ul className="plain-list">
            {readiness.reasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        </InlineAlert>
      )}

      <div className="wizard-note">
        <PackageCheck size={15} />
        <span>tela 需要 CUDA 12.8+ 驱动与受支持的 GPU（sm_86 / 89 / 120 / 121）。</span>
      </div>
    </div>
  );
}

function SummaryRow({ label, value, ok }: { label: string; value: string; ok: boolean }) {
  return (
    <div className="wizard-summary-row">
      <span className="wizard-summary-label">{label}</span>
      <span className="wizard-summary-value mono" title={value}>
        {value}
      </span>
      {ok ? <CheckCircle2 size={15} className="ok-text" /> : <CircleAlert size={15} className="warn-text" />}
    </div>
  );
}
