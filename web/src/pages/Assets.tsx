import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Boxes, Copy, FolderOpen, FolderSearch, RefreshCw, TriangleAlert } from "lucide-react";
import { useMemo } from "react";
import { api, ApiError } from "../lib/api";
import type { Bootstrap, ModelEntry } from "../lib/types";
import { settingsHash } from "../lib/router";
import { toast } from "../stores/toasts";
import { bytes, dateTime } from "../lib/format";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardFooter,
  CardHeader,
  CopyButton,
  EmptyState,
  InlineAlert,
  Spinner,
  usePageMeta,
} from "../components/ui";

const ROLE_ORDER = ["diffusion", "text_encoder", "vae", "lora", "refmod"];
const CRITICAL_ROLES = ["diffusion", "vae"];

export function AssetsPage({
  bootstrap,
  onNavigate,
}: {
  bootstrap: Bootstrap;
  onNavigate: (hash: string) => void;
}) {
  usePageMeta("模型资产", "扫描模型根，按角色查看文件与精度");
  const queryClient = useQueryClient();

  const modelsQuery = useQuery({ queryKey: ["models"], queryFn: api.models, staleTime: 10_000 });
  const catalog = modelsQuery.data?.models;

  const rescan = useMutation({
    mutationFn: () => api.modelsScan(),
    onSuccess: (result) => {
      queryClient.setQueryData(["models"], { models: result.models });
      // A rescan is how a user says "I just added the file". Anything derived
      // from the old model state (doctor, readiness, validation) must refetch,
      // otherwise the workbench keeps showing the pre-fix error.
      queryClient.invalidateQueries({ queryKey: ["doctor"] });
      queryClient.invalidateQueries({ queryKey: ["bootstrap"] });
      queryClient.invalidateQueries({ queryKey: ["validate"] });
      toast.success("扫描完成", `${result.models.count} 个模型文件`);
    },
    onError: (error) => toast.error("扫描失败", error instanceof ApiError ? error.message : String(error)),
  });

  const reveal = useMutation({
    mutationFn: (path: string) => api.reveal(path),
    onError: (error) => toast.error("无法定位文件", error instanceof ApiError ? error.message : String(error)),
  });

  const openRoot = useMutation({
    mutationFn: (path: string) => api.openPath(path),
    onError: (error) => toast.error("无法打开目录", error instanceof ApiError ? error.message : String(error)),
  });

  const roleKeys = useMemo(() => {
    const labels = catalog?.roleLabels ?? {};
    const known = ROLE_ORDER.filter((role) => role in labels);
    const extra = Object.keys(labels).filter((role) => !ROLE_ORDER.includes(role));
    return [...known, ...extra];
  }, [catalog]);

  const emptyCritical = useMemo(() => {
    if (!catalog) return [];
    const labels = catalog.roleLabels ?? {};
    return CRITICAL_ROLES.filter((role) => (catalog.roles[role] ?? []).length === 0).map(
      (role) => labels[role] ?? role,
    );
  }, [catalog]);

  // Report the root that is actually merged into the scan. Auto-detection only
  // offers a suggestion in the settings page; it does not silently join the
  // catalog, so showing a detected-but-unused path here would be misleading.
  const configuredComfy = (bootstrap.settings.settings.paths.comfyui || "").trim();
  const mergedComfy = catalog?.roots[1] ?? "";

  return (
    <div className="page assets-page">
      <div className="assets-head">
        <div>
          <h2>模型资产</h2>
          <p className="muted small">
            {catalog
              ? `模型根 ${catalog.root}${catalog.roots.length > 1 ? ` · 另合并 ${catalog.roots.length - 1} 个只读目录` : ""} · ${catalog.count} 个文件 · ${bytes(catalog.totalBytes)}`
              : "正在扫描模型根…"}
          </p>
        </div>
        <div className="row gap-2">
          <Button
            variant="secondary"
            icon={rescan.isPending ? <Spinner size={14} /> : <RefreshCw size={14} />}
            onClick={() => rescan.mutate()}
            loading={rescan.isPending}
          >
            重新扫描
          </Button>
          <Button
            variant="ghost"
            icon={<FolderOpen size={14} />}
            onClick={() => catalog && openRoot.mutate(catalog.root)}
            disabled={!catalog}
          >
            打开模型根
          </Button>
          <Button variant="ghost" icon={<FolderSearch size={14} />} onClick={() => onNavigate(settingsHash("paths"))}>
            路径设置
          </Button>
        </div>
      </div>

      {catalog && !catalog.exists && (
        <InlineAlert
          tone="danger"
          title="模型根不存在"
          actions={
            <Button size="sm" variant="secondary" onClick={() => onNavigate(settingsHash("paths"))}>
              去设置
            </Button>
          }
        >
          <span className="mono">{catalog.root}</span> 不是有效目录，工作台里不会有可选的 checkpoint。
        </InlineAlert>
      )}

      {catalog?.exists && catalog.count === 0 && (
        <InlineAlert tone="warn" title="模型根里没有模型文件">
          把 DiT / VAE / LoRA 放进对应子目录后点「重新扫描」。下载中心在后续里程碑提供。
        </InlineAlert>
      )}

      {emptyCritical.length > 0 && catalog?.count !== 0 && (
        <InlineAlert tone="warn" title={`缺少关键角色：${emptyCritical.join("、")}`}>
          生成至少需要 DiT（diffusion_models）与 VAE；缺失时校验会给出阻断项。
        </InlineAlert>
      )}

      {modelsQuery.isLoading ? (
        <div className="assets-loading">
          <Spinner size={16} /> 正在扫描…
        </div>
      ) : catalog && catalog.count === 0 ? (
        <EmptyState
          icon={<Boxes size={26} />}
          title="还没有模型"
          description="模型根按角色分子目录：diffusion_models / text_encoders / vae / loras / refmods。放好文件后重新扫描即可在工作台选用。"
          actions={
            <Button variant="primary" onClick={() => onNavigate(settingsHash("paths"))}>
              设置模型根
            </Button>
          }
        />
      ) : (
        <div className="assets-roles">
          {roleKeys.map((role) => {
            const items = catalog?.roles[role] ?? [];
            const label = catalog?.roleLabels[role] ?? role;
            return (
              <Card key={role}>
                <CardHeader
                  title={label}
                  subtitle={`${items.length} 个文件`}
                  icon={<Boxes size={18} />}
                  actions={
                    items.length === 0 ? (
                      <Badge tone={CRITICAL_ROLES.includes(role) ? "warn" : "neutral"}>空</Badge>
                    ) : (
                      <Badge tone="neutral">{role}</Badge>
                    )
                  }
                />
                <CardBody>
                  {items.length === 0 ? (
                    <p className="muted small">
                      {catalog?.roleLabels[role] ? `该目录下没有可用文件。` : ""}
                    </p>
                  ) : (
                    <div className="assets-table">
                      <div className="assets-row assets-row-head">
                        <span>文件</span>
                        <span>精度 / 量化</span>
                        <span>体积</span>
                        <span>修改时间</span>
                        <span />
                      </div>
                      {items.map((item: ModelEntry) => (
                        <div key={item.path} className="assets-row">
                          <span className="mono truncate" title={item.path}>
                            {item.relPath}
                            {!item.isPrimary && <Badge tone="neutral">外部目录</Badge>}
                            {!item.engineResolvable && item.isPrimary && (
                              <Badge tone="warn">子目录，引擎取不到</Badge>
                            )}
                            {item.engineLoadable === false && (
                              <Badge tone="danger">引擎无法加载</Badge>
                            )}
                          </span>
                          <span className="row gap-1 wrap">
                            {item.precision && <Badge tone="neutral">{item.precision}</Badge>}
                            {item.quant && <Badge tone="accent">{item.quant}</Badge>}
                            {!item.precision && !item.quant && <span className="muted small">—</span>}
                          </span>
                          <span className="muted small">{bytes(item.sizeBytes)}</span>
                          <span className="muted small">{item.modifiedAt ? dateTime(item.modifiedAt) : "—"}</span>
                          <span className="row gap-1">
                            <CopyButton value={item.path} label="路径" />
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => reveal.mutate(item.path)}
                              aria-label={`定位 ${item.name}`}
                              icon={<Copy size={12} />}
                            >
                              定位
                            </Button>
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </CardBody>
              </Card>
            );
          })}
        </div>
      )}

      <Card>
        <CardHeader title="ComfyUI 目录复用" subtitle="只读，不复制文件" icon={<FolderOpen size={18} />} />
        <CardBody>
          {mergedComfy ? (
            <div className="form-stack">
              <p className="small">
                已合并 <span className="mono">{mergedComfy}</span>，其中的 DiT 与 LoRA 出现在上面的列表里并标记为「外部目录」，
                选中后以绝对路径传给引擎。工作台不会写入该目录。
              </p>
              <p className="muted small">
                文本编码器与 VAE 例外：引擎按固定文件名从模型根读取，不会跨目录查找。
                这两类文件必须存在于模型根（可复制或硬链接），否则任务会在加载权重阶段失败。
              </p>
            </div>
          ) : configuredComfy ? (
            <p className="muted small">
              已配置 <span className="mono">{configuredComfy}</span>，但该目录下没有扫描到可用文件
              （需要 diffusion_models / loras 等角色子目录）。
            </p>
          ) : (
            <p className="muted small">未配置 ComfyUI 目录。可在路径设置里指定，指定后其 DiT / LoRA 会并入上面的列表。</p>
          )}
        </CardBody>
        <CardFooter>
          <TriangleAlert size={13} className="muted" />
          <span className="muted small">模型文件不随应用分发；下载器与断点续传在后续里程碑提供。</span>
        </CardFooter>
      </Card>
    </div>
  );
}
