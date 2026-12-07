import { AlertTriangle, ArrowRight, Boxes, Cpu, FolderCog, Images, ListVideo, Rocket, Server, Sparkles, Wrench } from "lucide-react";
import type { ReactNode } from "react";
import { settingsHash } from "../lib/router";
import { Badge, Button, Card, CardBody, InlineAlert, usePageMeta } from "../components/ui";

type SoonKey = "generate" | "queue" | "library" | "assets" | "tools" | "serve";

const CONTENT: Record<
  SoonKey,
  {
    title: string;
    subtitle: string;
    milestone: string;
    icon: ReactNode;
    summary: string;
    items: string[];
    settingsTab?: string;
  }
> = {
  generate: {
    title: "生成工作台",
    subtitle: "模式、素材、提示词与参数在同一条流水线上",
    milestone: "M1",
    icon: <Sparkles size={26} />,
    summary: "M0 已打通引擎与本地 API；下一步接入 Spec 模型、参数校验与命令预览。",
    items: [
      "13 种生成模式与兼容字段保留",
      "有序素材槽（Picture / Video / Audio）与引用检查",
      "六段式提示词编辑器与 H3 语法高亮",
      "27 条硬约束校验 + 实时命令预览",
      "显存预估与推荐参数",
    ],
    settingsTab: "engine",
  },
  queue: {
    title: "任务队列",
    subtitle: "可取消、可恢复、可追溯的渲染任务",
    milestone: "M2",
    icon: <ListVideo size={26} />,
    summary: "后台 JobRunner 将通过 Windows Job Object 管理进程树，进度与日志经 SSE 推送。",
    items: [
      "单任务与批量矩阵",
      "取消进程树与显存释放检测",
      "实时日志、进度与峰值显存",
      "失败诊断与一键复现",
      "崩溃后中断任务标记",
    ],
  },
  library: {
    title: "作品库",
    subtitle: "索引、检索与一键复现",
    milestone: "M2",
    icon: <Images size={26} />,
    summary: "每个产物都会携带完整的 job.json 快照，可按提示词、模型、seed 与引擎版本检索。",
    items: [
      "视频/图片缩略图与虚拟滚动",
      "提示词全文检索",
      "从作品还原参数与命令行",
      "对比视图与批量导出",
      "引擎版本差异提示",
    ],
  },
  assets: {
    title: "模型资产",
    subtitle: "扫描、校验、下载与缓存",
    milestone: "M3",
    icon: <Boxes size={26} />,
    summary: "模型根是唯一写入目标；ComfyUI 目录只读复用。下载器支持断点续传与 SHA256 校验。",
    items: [
      "按角色分组扫描 DiT / 文本编码器 / VAE / LoRA / RefMod",
      "缺失文件检测与推荐包",
      "Range 断点续传、镜像与离线导入",
      "缓存目录占用与清理",
      "架构兼容性提示（sm_86/89/120/121）",
    ],
    settingsTab: "paths",
  },
  tools: {
    title: "创作工具",
    subtitle: "RefMod、故事板、局部重绘与量化",
    milestone: "M5",
    icon: <Wrench size={26} />,
    summary: "围绕实际创作流程的增强工具，复用同一套任务与资产管线。",
    items: [
      "RefMod 三步向导",
      "故事板镜头编辑器与整体渲染",
      "遮罩局部重绘与 FaceFix",
      "INT4 / NVFP4 量化向导",
      "左右对比与标签收藏",
    ],
  },
  serve: {
    title: "本地服务",
    subtitle: "把 tela serve 暴露给 ComfyUI、脚本与 Agent",
    milestone: "M6",
    icon: <Server size={26} />,
    summary: "服务控制台将负责启动参数、/health 轮询、显存释放与端点文档。",
    items: [
      "启动 / 停止 / 释放显存",
      "端点说明与 curl 示例",
      "在线试调",
      "与本地生成任务的互斥检查",
      "仅监听 127.0.0.1（局域网需显式开启）",
    ],
  },
};

export function SoonPage({
  pageKey,
  onNavigate,
}: {
  pageKey: string;
  onNavigate: (hash: string) => void;
}) {
  const content = CONTENT[(pageKey as SoonKey) in CONTENT ? (pageKey as SoonKey) : "generate"];
  usePageMeta(content.title, `${content.milestone} · 规划中`);

  return (
    <div className="page soon-page">
      <Card className="soon-hero">
        <CardBody>
          <div className="soon-head">
            <span className="soon-icon">{content.icon}</span>
            <div>
              <div className="row gap-2">
                <h2>{content.title}</h2>
                <Badge tone="accent">{content.milestone}</Badge>
              </div>
              <p className="muted">{content.subtitle}</p>
            </div>
            <span className="spacer" />
            <Button variant="secondary" icon={<ArrowRight size={14} />} onClick={() => onNavigate("#/")}>
              返回总览
            </Button>
          </div>
          <p className="soon-summary">{content.summary}</p>

          <div className="soon-grid">
            {content.items.map((item) => (
              <div key={item} className="soon-item">
                <Rocket size={14} />
                <span>{item}</span>
              </div>
            ))}
          </div>

          <InlineAlert tone="info" title="当前可用">
            M0 已提供 WebView2 外壳、硬件与 doctor 检测、引擎更新/回滚/导入、路径设置、诊断包与日志。
          </InlineAlert>

          <div className="soon-actions">
            <Button variant="primary" icon={<Cpu size={15} />} onClick={() => onNavigate(settingsHash("engine"))}>
              管理引擎
            </Button>
            {content.settingsTab && (
              <Button variant="secondary" icon={<FolderCog size={15} />} onClick={() => onNavigate(settingsHash(content.settingsTab!))}>
                打开相关设置
              </Button>
            )}
            <Button variant="ghost" onClick={() => onNavigate(settingsHash("diagnostics"))}>
              查看诊断
            </Button>
          </div>

          <div className="soon-foot">
            <AlertTriangle size={13} />
            <span className="muted small">当前构建不包含生成功能，不会启动推理任务。</span>
          </div>
        </CardBody>
      </Card>
    </div>
  );
}
