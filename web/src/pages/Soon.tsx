import { AlertTriangle, ArrowRight, Cpu, FolderCog, Rocket, Server, Wrench } from "lucide-react";
import type { ReactNode } from "react";
import { settingsHash } from "../lib/router";
import { Badge, Button, Card, CardBody, InlineAlert, usePageMeta } from "../components/ui";

type SoonKey = "tools" | "serve";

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
  const content = CONTENT[(pageKey as SoonKey) in CONTENT ? (pageKey as SoonKey) : "tools"];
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
            生成工作台、任务队列与作品库已经可用；这里列出的是尚未交付的后续里程碑。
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
            <span className="muted small">本页功能尚未实现；现有生成、队列与作品库不受影响。</span>
          </div>
        </CardBody>
      </Card>
    </div>
  );
}
