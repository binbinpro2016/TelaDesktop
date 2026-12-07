import clsx from "clsx";
import { Bell, Cpu, HardDrive, Settings2, Waypoints } from "lucide-react";
import type { Bootstrap } from "../lib/types";
import { gb, bytes } from "../lib/format";
import { settingsHash } from "../lib/router";
import { useLiveStore } from "../stores/live";
import { usePageMetaValue, Badge, Tooltip } from "./ui";

export function TopStatusBar({
  bootstrap,
  onNavigate,
}: {
  bootstrap: Bootstrap;
  onNavigate: (hash: string) => void;
}) {
  const meta = usePageMetaValue();
  const connected = useLiveStore((state) => state.connected);
  const update = bootstrap.engine.lastCheck;
  const gpu = bootstrap.hardware.gpu;
  const engine = bootstrap.engine.active;
  const free = bootstrap.engine.disk.freeBytes;

  return (
    <header className="topbar">
      <div className="topbar-title">
        <h1>{meta.title || "Tela Desktop"}</h1>
        {meta.subtitle && <p>{meta.subtitle}</p>}
      </div>
      <div className="topbar-right">
        <Tooltip content={connected ? "事件流已连接（本地 SSE）" : "事件流未连接，正在重试…"}>
          <span className={clsx("live-pill", connected ? "is-on" : "is-off")}>
            <span className="status-dot" />
            {connected ? "实时" : "离线"}
          </span>
        </Tooltip>

        {update?.updateAvailable && (
          <button
            type="button"
            className="update-pill"
            onClick={() => onNavigate(settingsHash("engine"))}
            title={`发现新版本 ${update.latest}`}
          >
            <Bell size={13} />
            引擎 {update.latest} 可更新
          </button>
        )}

        <span className="topbar-divider" />

        <Tooltip content={`${gpu.name || "未检测到 GPU"} · 驱动 ${gpu.driver || "—"}`}>
          <button type="button" className="chip" onClick={() => onNavigate("#/")}>
            <Cpu size={14} />
            <span className="truncate chip-strong">{shortGpu(gpu.name)}</span>
            <span className="chip-muted">{gb(gpu.memoryMb)}</span>
          </button>
        </Tooltip>

        <Tooltip content={engine ? `引擎路径：${engine.path}` : "尚未安装引擎"}>
          <button type="button" className="chip" onClick={() => onNavigate(settingsHash("engine"))}>
            <Waypoints size={14} />
            <span className="chip-strong">{engine ? `tela ${engine.version}` : "无引擎"}</span>
            {engine?.abi && <span className="chip-muted">ABI {engine.abi}</span>}
          </button>
        </Tooltip>

        <Tooltip content={`安装盘可用 ${bytes(free)}`}>
          <span className="chip is-static">
            <HardDrive size={14} />
            <span className="chip-muted">{bytes(free)}</span>
          </span>
        </Tooltip>

        <Tooltip content="设置（Ctrl+,）">
          <button type="button" className="icon-btn" aria-label="设置" onClick={() => onNavigate(settingsHash("general"))}>
            <Settings2 size={17} />
          </button>
        </Tooltip>

        {bootstrap.app.dev && <Badge tone="warn">DEV</Badge>}
      </div>
    </header>
  );
}

function shortGpu(name?: string): string {
  if (!name) return "无 GPU";
  return name
    .replace(/^NVIDIA\s+/i, "")
    .replace(/^GeForce\s+/i, "")
    .replace(/\s+SUPER$/i, " SUPER");
}
