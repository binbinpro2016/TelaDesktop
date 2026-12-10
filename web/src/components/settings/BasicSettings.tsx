import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Accessibility,
  BadgeInfo,
  ExternalLink,
  FileText,
  Info,
  MonitorCheck,
  Palette,
  RotateCcw,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Type,
} from "lucide-react";
import type { ReactNode } from "react";
import { api, ApiError } from "../../lib/api";
import type { Bootstrap } from "../../lib/types";
import { useUiStore } from "../../stores/ui";
import { toast } from "../../stores/toasts";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardFooter,
  CardHeader,
  ConfirmDialog,
  CopyButton,
  KeyValue,
  Kbd,
  Select,
  Switch,
} from "../ui";
import { Logo } from "../Logo";
import { useState } from "react";

const APP_LINKS = [
  { label: "tela 上游仓库", url: "https://github.com/sfumato-ai/tela" },
  { label: "tela Releases", url: "https://github.com/sfumato-ai/tela/releases" },
  { label: "CLI 文档", url: "https://github.com/sfumato-ai/tela/blob/main/docs/cli.md" },
];

export function GeneralSettings({ bootstrap }: { bootstrap: Bootstrap }) {
  const queryClient = useQueryClient();
  const resetWizard = useUiStore((state) => state.resetWizard);
  const [confirmReset, setConfirmReset] = useState(false);
  const settings = bootstrap.settings.settings;
  const engine = bootstrap.engine.active;

  const save = useMutation({
    mutationFn: (patch: Record<string, unknown>) => api.saveSettings(patch),
    onSuccess: () => {
      toast.success("设置已保存");
      void queryClient.invalidateQueries({ queryKey: ["settings"] });
      void queryClient.invalidateQueries({ queryKey: ["bootstrap"] });
    },
    onError: (error) => toast.error("保存失败", error instanceof ApiError ? error.message : String(error)),
  });

  const rerunWizard = useMutation({
    mutationFn: () => api.saveSettings({ ui: { onboarded: false } }),
    onSuccess: () => {
      resetWizard();
      setConfirmReset(false);
      void queryClient.invalidateQueries({ queryKey: ["bootstrap"] });
      void queryClient.invalidateQueries({ queryKey: ["settings"] });
      toast.info("首次启动向导已重新启用");
    },
    onError: (error) => toast.error("无法重置向导", error instanceof ApiError ? error.message : String(error)),
  });

  return (
    <div className="settings-section">
      <Card>
        <CardHeader title="应用" subtitle="界面语言与启动偏好" icon={<SlidersHorizontal size={18} />} />
        <CardBody>
          <div className="form-grid-2">
            <label className="field">
              <span className="field-label">界面语言</span>
              <Select
                value={settings.ui.language}
                onChange={(event) => save.mutate({ ui: { language: event.target.value } })}
              >
                <option value="zh-CN">简体中文</option>
                <option value="en-US" disabled>
                  English（P2）
                </option>
              </Select>
              <span className="field-hint">首版仅提供简体中文，错误文案同步维护英文资源。</span>
            </label>

            <label className="field">
              <span className="field-label">启动页面</span>
              <Select
                value={settings.ui.startPage ?? "overview"}
                onChange={(event) => save.mutate({ ui: { startPage: event.target.value } })}
              >
                <option value="overview">总览</option>
                <option value="last">上次打开的页面</option>
              </Select>
              <span className="field-hint">
                默认进入总览；选择「上次打开的页面」后，重启会回到上次访问的页面（只记页面，不记具体任务或作品）。
              </span>
            </label>
          </div>

          <div className="setting-rows">
            <div className="setting-row is-static">
              <div className="setting-row-text">
                <span className="setting-label">首次启动向导</span>
                <span className="setting-desc">重新检查硬件、引擎与模型目录。</span>
              </div>
              <Button variant="secondary" size="sm" icon={<RotateCcw size={14} />} onClick={() => setConfirmReset(true)}>
                重新运行
              </Button>
            </div>
            <div className="setting-row is-static">
              <div className="setting-row-text">
                <span className="setting-label">启动时检查引擎更新</span>
                <span className="setting-desc">发现新版本时提示，不会自动安装。</span>
              </div>
              <Switch
                checked={settings.ui.checkOnStart !== false}
                onCheckedChange={(value) => save.mutate({ ui: { checkOnStart: value } })}
              />
            </div>
            <div className="setting-row is-static">
              <div className="setting-row-text">
                <span className="setting-label">任务运行时阻止系统休眠</span>
                <span className="setting-desc">仅在渲染期间阻止系统睡眠，显示器仍可熄灭；默认关闭。</span>
              </div>
              <Switch
                checked={settings.ui.preventSleep === true}
                onCheckedChange={(value) => save.mutate({ ui: { preventSleep: value } })}
              />
            </div>
            <div className="setting-row is-static">
              <div className="setting-row-text">
                <span className="setting-label">作品库写入元数据旁车</span>
                <span className="setting-desc">
                  为每个产物写一个同名 .json 旁车（参数、seed、引擎版本）；关闭后只影响之后扫描到的作品，已写出的旁车不会删除。
                </span>
              </div>
              <Switch
                checked={settings.library.sidecar !== false}
                onCheckedChange={(value) => save.mutate({ library: { sidecar: value } })}
              />
            </div>
            <div className="setting-row is-static">
              <div className="setting-row-text">
                <span className="setting-label">任务结束时发送 Windows 通知</span>
                <span className="setting-desc">
                  窗口不在前台时，任务完成 / 失败 / 取消会弹系统通知；前台只显示应用内提示。
                </span>
              </div>
              <Switch
                checked={settings.ui.notify !== false}
                onCheckedChange={(value) => save.mutate({ ui: { notify: value } })}
              />
            </div>
          </div>
        </CardBody>
      </Card>

      <div className="settings-grid">
        <Card>
          <CardHeader title="运行时" subtitle="本地服务信息" icon={<MonitorCheck size={18} />} />
          <CardBody>
            <KeyValue label="应用版本">{bootstrap.app.version}</KeyValue>
            <KeyValue label="引擎版本">{engine ? `tela ${engine.version}` : "未安装"}</KeyValue>
            <KeyValue label="本地地址" mono>
              127.0.0.1:{bootstrap.app.port}
            </KeyValue>
            <KeyValue label="进程 ID" mono>
              {bootstrap.app.pid}
            </KeyValue>
            <KeyValue label="数据目录" mono>
              <span className="path-inline" title={bootstrap.settings.resolved.dataRoot}>
                {bootstrap.settings.resolved.dataRoot}
              </span>
            </KeyValue>
          </CardBody>
          <CardFooter>
            <span className="muted small">本地 API 仅监听 127.0.0.1，并使用会话令牌与来源校验。</span>
          </CardFooter>
        </Card>

        <Card>
          <CardHeader title="快捷键" subtitle="首版固定，可查看" icon={<Kbd>?</Kbd>} />
          <CardBody>
            <div className="shortcut-list">
              <ShortcutRow keys="Ctrl + Enter" label="开始生成" hint="仅工作台" />
              <ShortcutRow keys="Ctrl + S" label="保存当前草稿" hint="仅工作台" />
              <ShortcutRow keys="Ctrl + K" label="命令面板" hint="后续" disabled />
              <ShortcutRow keys="Ctrl + ," label="打开设置" />
              <ShortcutRow keys="Ctrl + Shift + L" label="日志抽屉" hint="后续" disabled />
              <ShortcutRow keys="F5" label="刷新当前数据" hint="不重载界面" />
              <ShortcutRow keys="Ctrl + 1…8" label="切换页面" hint="总览 / 生成 / 队列 / 作品库 / 资产 / 配方 / 工具 / 设置" />
            </div>
          </CardBody>
          <CardFooter>
            <span className="muted small">快捷键不会覆盖系统级组合键。</span>
          </CardFooter>
        </Card>
      </div>

      <ConfirmDialog
        open={confirmReset}
        onOpenChange={setConfirmReset}
        title="重新运行首次启动向导？"
        description="不会修改引擎或模型文件，只会重新显示硬件、引擎与路径检查步骤。"
        confirmLabel="重新运行"
        loading={rerunWizard.isPending}
        onConfirm={() => rerunWizard.mutate()}
      />
    </div>
  );
}

function ShortcutRow({ keys, label, hint, disabled = false }: { keys: string; label: string; hint?: string; disabled?: boolean }) {
  return (
    <div className="shortcut-row">
      <span className="shortcut-keys">
        {keys.split(" + ").map((key) => (
          <Kbd key={key}>{key}</Kbd>
        ))}
      </span>
      <span className={disabled ? "muted" : ""}>{label}</span>
      <span className="spacer" />
      {hint && <Badge tone="neutral">{hint}</Badge>}
    </div>
  );
}

export function AppearanceSettings() {
  const reduceMotion = useUiStore((state) => state.reduceMotion);
  const setReduceMotion = useUiStore((state) => state.setReduceMotion);
  const logFontSize = useUiStore((state) => state.logFontSize);
  const setLogFontSize = useUiStore((state) => state.setLogFontSize);
  const collapsed = useUiStore((state) => state.sidebarCollapsed);
  const setCollapsed = useUiStore((state) => state.setSidebarCollapsed);

  return (
    <div className="settings-section">
      <div className="settings-grid">
        <Card>
          <CardHeader title="显示" subtitle="界面偏好保存在本机" icon={<Palette size={18} />} />
          <CardBody>
            <div className="form-grid-2">
              <label className="field">
                <span className="field-label">主题</span>
                <Select value="dark" disabled>
                  <option value="dark">深色（电影感工作台）</option>
                </Select>
                <span className="field-hint">浅色主题在 P2 提供，语义令牌已就绪。</span>
              </label>
              <label className="field">
                <span className="field-label">日志字号</span>
                <div className="segmented">
                  {[11, 12, 13, 14].map((size) => (
                    <button
                      key={size}
                      type="button"
                      className={logFontSize === size ? "is-active" : ""}
                      onClick={() => setLogFontSize(size)}
                    >
                      {size}px
                    </button>
                  ))}
                </div>
                <span className="field-hint">等宽日志；只影响日志与命令预览。</span>
              </label>
            </div>

            <div className="setting-rows">
              <div className="setting-row">
                <div className="setting-row-text">
                  <span className="setting-label">减弱动效</span>
                  <span className="setting-desc">关闭非必要过渡，适合远程桌面与低性能设备。</span>
                </div>
                <Switch checked={reduceMotion} onCheckedChange={setReduceMotion} />
              </div>
              <div className="setting-row">
                <div className="setting-row-text">
                  <span className="setting-label">折叠侧边栏</span>
                  <span className="setting-desc">仅保留图标，悬停显示名称。</span>
                </div>
                <Switch checked={collapsed} onCheckedChange={setCollapsed} />
              </div>
              <div className="setting-row is-static">
                <div className="setting-row-text">
                  <span className="setting-label">界面密度</span>
                  <span className="setting-desc">高密度（8/10）：13px 字号、32px 控件与紧凑表格。</span>
                </div>
                <Badge tone="accent">紧凑</Badge>
              </div>
            </div>
          </CardBody>
          <CardFooter>
            <Accessibility size={14} />
            <span className="muted small">所有功能可键盘操作，焦点环 2px；状态使用图标 + 文案 + 颜色三重编码。</span>
          </CardFooter>
        </Card>

        <Card>
          <CardHeader title="调色板" subtitle="深色主题令牌与实测对比度" icon={<Type size={18} />} />
          <CardBody>
            <div className="token-swatches">
              <TokenSwatch color="#0B0E14" name="bg" label="应用底色" dark />
              <TokenSwatch color="#11151D" name="surface-1" label="面板" dark />
              <TokenSwatch color="#161B24" name="surface-2" label="卡片" dark />
              <TokenSwatch color="#F0B45E" name="accent" label="主操作" />
              <TokenSwatch color="#3FB950" name="success" label="成功" />
              <TokenSwatch color="#F85149" name="danger" label="错误" />
              <TokenSwatch color="#7FA6FF" name="focus" label="焦点" />
              <TokenSwatch color="#9AA6B8" name="muted" label="次要文本" />
            </div>
          </CardBody>
          <CardFooter>
            <span className="muted small">正文 16.4:1 · 次要 7.8:1 · 控件边界 3.1:1 · 焦点 8.1:1（WCAG AA/AAA）</span>
          </CardFooter>
        </Card>
      </div>

      <Card>
        <CardHeader title="预览" subtitle="面板、按钮与状态样式" icon={<Sparkles size={18} />} />
        <CardBody>
          <div className="preview-row">
            <Button variant="primary">主操作</Button>
            <Button variant="secondary">次要操作</Button>
            <Button variant="ghost">幽灵按钮</Button>
            <Button variant="danger">危险操作</Button>
            <Badge tone="success" dot>
              就绪
            </Badge>
            <Badge tone="warn">警告</Badge>
            <Badge tone="danger">错误</Badge>
            <Badge tone="info">信息</Badge>
            <span className="mono muted">mono 1234567890</span>
          </div>
        </CardBody>
      </Card>
    </div>
  );
}

function TokenSwatch({ color, name, label, dark = false }: { color: string; name: string; label: string; dark?: boolean }) {
  return (
    <div className="token-swatch">
      <span className="token-color" style={{ background: color, border: dark ? "1px solid var(--border)" : undefined }} />
      <span className="token-name mono">{name}</span>
      <span className="token-label">{label}</span>
      <span className="token-value mono">{color}</span>
    </div>
  );
}

export function AboutSettings({ bootstrap }: { bootstrap: Bootstrap }) {
  const engine = bootstrap.engine.active;
  return (
    <div className="settings-section">
      <Card className="about-card">
        <CardBody>
          <div className="about-head">
            <Logo size={52} />
            <div>
              <h2>Tela Desktop</h2>
              <p className="muted">
                面向 <span className="mono">tela</span> 的 Windows 本地推理工作台 · 版本 {bootstrap.app.version}
              </p>
              <div className="row gap-2 wrap">
                <Badge tone="accent">WebView2</Badge>
                <Badge tone="neutral">React + FastAPI</Badge>
                <Badge tone="neutral">{engine ? `tela ${engine.version}` : "未安装引擎"}</Badge>
                {bootstrap.app.dev && <Badge tone="warn">DEV</Badge>}
              </div>
            </div>
          </div>

          <div className="about-grid">
            <AboutItem icon={<ShieldCheck size={16} />} title="隐私优先">
              无遥测、无账号、无统计上报。网络请求仅用于检查更新、下载引擎/模型与本地服务。
            </AboutItem>
            <AboutItem icon={<FileText size={16} />} title="可复现">
              每个任务记录引擎版本、参数与命令行；作品库的「一键复现」可把参数还原回工作台。
            </AboutItem>
            <AboutItem icon={<Info size={16} />} title="引擎与模型分离">
              应用只驱动引擎，不内置模型权重；模型文件由你自己的模型根提供，「资产」页的下载中心可从 Hugging Face 下载到该目录。
            </AboutItem>
            <AboutItem icon={<BadgeInfo size={16} />} title="第三方组件">
              tela（上游）、FFmpeg（LGPL 构建，仅用于缩略图与媒体探测）、React、FastAPI、pywebview。
            </AboutItem>
          </div>
        </CardBody>
        <CardFooter>
          <span className="muted small">© 2026 Tela Desktop · 未与上游品牌方从属；名称仅为说明用途。</span>
          <span className="spacer" />
          <span className="muted small mono">pid {bootstrap.app.pid}</span>
        </CardFooter>
      </Card>

      <div className="settings-grid">
        <Card>
          <CardHeader title="上游与文档" subtitle="在系统浏览器中打开" icon={<ExternalLink size={18} />} />
          <CardBody className="is-flush">
            {APP_LINKS.map((link) => (
              <button key={link.url} type="button" className="link-row" onClick={() => void api.openExternal(link.url)}>
                <span>{link.label}</span>
                <span className="mono muted">{link.url}</span>
                <ExternalLink size={14} />
              </button>
            ))}
          </CardBody>
          <CardFooter>
            <span className="muted small">外部链接会离开应用，请确认来源可信。</span>
          </CardFooter>
        </Card>

        <Card>
          <CardHeader title="本机信息" subtitle="用于问题反馈" icon={<Info size={18} />} />
          <CardBody>
            <KeyValue label="操作系统">{bootstrap.hardware.platform.os}</KeyValue>
            <KeyValue label="GPU">{bootstrap.hardware.gpu.name || "未检测到"}</KeyValue>
            <KeyValue label="驱动">{bootstrap.hardware.gpu.driver || "—"}</KeyValue>
            <KeyValue label="数据目录" mono>
              <span className="path-inline" title={bootstrap.app.dataRoot}>
                {bootstrap.app.dataRoot}
              </span>
            </KeyValue>
          </CardBody>
          <CardFooter>
            <CopyButton
              value={`Tela Desktop ${bootstrap.app.version}\nEngine ${engine?.version ?? "none"}\n${bootstrap.hardware.platform.os}\n${bootstrap.hardware.gpu.name} ${bootstrap.hardware.gpu.driver}\nData ${bootstrap.app.dataRoot}`}
              label="复制支持信息"
            />
          </CardFooter>
        </Card>
      </div>
    </div>
  );
}

function AboutItem({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <div className="about-item">
      <span className="about-item-icon">{icon}</span>
      <div>
        <h4>{title}</h4>
        <p>{children}</p>
      </div>
    </div>
  );
}
