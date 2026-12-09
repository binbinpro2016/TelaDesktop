# tela GUI 功能列表（features.md）

> 项目代号：**Tela Desktop**（暂定名）
> 基座：`../win-demo-app`（Windows 安装器 + PyInstaller onedir + tkinter + 硬件探测）
> 上游引擎：[sfumato-ai/tela](https://github.com/sfumato-ai/tela) · 文档核对版本 `v0.4.34`（2026-12-06）；**真机验证以 `v0.4.27` 为准**（2026-12-08，见 AGENTS.md）
> 文档版本：v0.1（功能梳理，待评审）· 编写日期：2026-12-06
>
> **2026-12-06 决策更新**：① 安装包内置构建时的最新稳定版 tela，设置页支持检查更新、切换版本，并保留最近一个备份用于回滚；② UI 采用 WebView2（不使用 tkinter）；③ 视频预览使用内嵌 WebView2 原生播放。架构与交互详见 [design.md](./design.md)。

---

## 1. 产品定位

**把 tela 的 CLI 能力翻译成一套面向创作者与工程师的 Windows 桌面工作台。**

tela 是零 Python、单二进制的 C++20/CUDA 推理引擎，能力都挂在命令行上（`render / refmod / serve / doctor / quantize`），参数多、硬约束多、模型大、任务长。GUI 的价值不是"再包一层按钮"，而是：

1. **降门槛**：检测显卡 → 装引擎 → 下模型 → 选模式 → 出片，全程不用记 flag。
2. **防出错**：把 H3 的硬约束（帧数网格、32 倍数、首尾帧互斥、量化兼容性、显存预算）做成表单校验，运行前拦截。
3. **可复现**：每个产物都能还原成"一条命令 + 参数快照 + 环境快照"。
4. **管长任务**：队列、日志、进度、取消、显存监控、崩溃恢复。
5. **本地资产**：模型、RefMod、作品、配方、故事板统一管理。

**不做**：节点图/连线工作流、模型训练、视频剪辑时间线、云端推理。tela 的哲学是 "Agents do not connect nodes with wires. They run code."，GUI 也应保持"任务式"而不是"节点式"。

**计划中**：集成 llama.cpp 调用本地大模型，完成提示词优化 / 扩写（离线运行，不上传）。

---

## 2. 设计原则

| # | 原则 | 落地方式 |
|---|---|---|
| 1 | **CLI 是唯一事实来源** | GUI 只做参数编排与进程管理，不复制推理逻辑；命令预览随时可复制 |
| 2 | **可复现优先** | 任务落盘 `job.json`：完整 argv、参数、素材路径、seed、tela 版本、GPU/驱动、耗时、峰值显存 |
| 3 | **先校验，再开跑** | 规则引擎分级（阻断/警告/提示），错误定位到具体控件并给"一键修复" |
| 4 | **硬件自适应** | 按 sm 架构 / 显存 / 驱动推荐 checkpoint、量化、分辨率、窗口与预算档位 |
| 5 | **长任务友好** | 可取消（杀进程树）、日志不丢、进度不伪造、崩溃后可恢复 |
| 6 | **离线友好** | 安装包内置引擎与 ffmpeg；模型下载支持断点续传、镜像、离线导入 |
| 7 | **不接管系统** | 环境变量只注入子进程；默认 127.0.0.1；无遥测；不写系统级注册表 |
| 8 | **中文优先 + 与上游文档一致** | 术语保留英文原名（Ref2VA / FL2VA / RefMod），中文解释 |

---

## 3. 技术基座与复用（win-demo-app → Tela Desktop）

### 3.1 直接复用

| win-demo-app 资产 | 原用途 | 在 Tela Desktop 的用法 |
|---|---|---|
| `build.ps1` | 准备 payload → PyInstaller → NSIS | 保留三段式构建；去掉 torch/pip payload 阶段 |
| `installer/installer.nsi` + `assets/` + `lang/` | 自定义目录、快捷方式、卸载、微软雅黑 | 改品牌/文案/图标；组件改为"核心 + 开始菜单"；卸载询问是否保留配置/任务记录 |
| `app/paths.py` | 安装根目录、内置 Python、清单解析 | 扩展为：引擎目录、ffmpeg 目录、配置目录、任务目录、日志目录 |
| `app/hardware.py` | nvidia-smi/注册表检测、驱动→CUDA 上限、通道推荐 | 改为：GPU 型号/显存/驱动 → sm 架构判定 + 支持性门槛 + 精度/模型推荐 |
| `app/deps.py` 的 `_spawn / run_streaming / env` | 子进程 + 流式日志 + 取消 | 抽成通用 `runner`：参数数组、CREATE_NO_WINDOW、行回调、超时、进程树终止 |
| `app/ui.py` | Notebook 两页 + 后台线程 + 日志队列 | 替换为导航框架 + 页面；保留"后台线程 → UI 队列"模型 |
| `docs/README.md` 的踩坑记录 | NSIS 临时文件、UTF-8 BOM、打包 | 作为构建约束继承 |

### 3.2 需要替换/删除

| 原能力 | 处理 |
|---|---|
| 内置 Python（`payload/python`） | **删除**。GUI 由 PyInstaller 自带解释器；tela 是原生 exe，不需要运行时 Python |
| pip / torch / CUDA 通道安装 | **删除**。tela 自带 CUDA 内核，只依赖驱动与 ffmpeg |
| PyPI / torch 镜像 | **替换**为：GitHub Release 下载源、Hugging Face 镜像、代理设置 |

### 3.3 新增核心模块

```
app/
├─ main.py            入口 + 单实例
├─ paths.py           目录与配置
├─ hardware.py        GPU / 驱动 / sm 架构 / 显存档位
├─ engine.py          tela 定位、版本、能力探测、doctor 解析
├─ downloader.py      断点续传 + SHA256 + 镜像 + 离线导入
├─ models.py          模型清单、完整性、推荐包、ComfyUI 复用
├─ spec.py            参数数据模型（dataclass）+ flags schema
├─ validate.py        硬约束规则引擎
├─ command.py         argv 构建、命令预览、导出 ps1/bat
├─ runner.py          子进程、日志、取消、显存采样、进度解析
├─ jobs.py            队列、任务持久化、崩溃恢复
├─ library.py         作品索引、元数据旁车、缩略图
├─ ui/                导航、页面、组件（素材槽、提示词编辑器、参数面板…）
└─ diagnostics.py     自检、诊断包
```

### 3.4 必须继承的构建约束

- `.nsi` / `build.ps1` 必须 **UTF-8 with BOM**（PowerShell 5.1 / makensis 按 ANSI 读取会乱码）。
- 安装包 **不能在开发工作区内双击**（沙箱 ACL 导致 NSIS 临时文件失败）——构建后同步到工作区外目录。
- PyInstaller `--windowed`，所有子进程 `CREATE_NO_WINDOW`，否则会闪黑框。
- 子进程参数一律走**参数数组**，不拼 shell 字符串（路径含空格/中文/`&` 都安全）。

---

## 4. 信息架构（页面地图）

### 4.1 导航

| 区域 | 页面 | 说明 |
|---|---|---|
| 顶部栏 | 环境状态条 | GPU/显存/驱动/引擎版本/模型完整性 + 全局"运行/取消" + 通知 |
| 左侧栏 | 生成 · 队列 · 作品库 · 资产 · 工具 · 服务 · 设置 | 一级导航；底部显示磁盘与版本 |
| 底部栏 | 命令预览 + 日志抽屉 | 默认折叠为单行状态，展开为半屏日志 |

| # | 页面 | 核心内容 |
|---|---|---|
| 1 | 生成工作台 | 模式选择 / 素材槽 / 提示词 / 参数 / 预览 / 校验 |
| 2 | 队列 | 运行中、待运行、历史任务、批量矩阵 |
| 3 | 作品库 | 缩略图网格、过滤、详情、复现、对比 |
| 4 | 资产 | 模型（DiT/文本编码器/VAE/LoRA）、RefMod、缓存 |
| 5 | 工具 | 故事板、局部重绘 / FaceFix、量化 |
| 6 | 服务 | tela serve 控制台 + API 端点 |
| 7 | 设置与诊断 | 路径、下载源、代理、ffmpeg、通知、日志、自检、关于 |

### 4.2 工作台线框（文字）

```
┌──────────────────────────────────────────────────────────────────────┐
│ Tela Desktop   RTX 4090 24G · 驱动 621.47 · tela 0.4.34 · 模型 6/8  │
├──────────┬───────────────────────────────────┬───────────────────────┤
│ 生成      │  模式：角色替换 Ref2VA ▾           │  采样                 │
│ 队列      │  ┌ 素材槽 ─────────────────────┐  │  sampler  steps  cfg  │
│ 作品库    │  │ [Picture 1] [Video 1] [Audio]│  │  shift   knots        │
│ 资产      │  └─────────────────────────────┘  │  精度与加速           │
│ 工具      │  ┌ 提示词（六段式 / 纯文本）───┐  │  dit  attn  vae  text │
│ 服务      │  │ subject_definitions: …      │  │  spark  step-cache    │
│ 设置      │  │ summary: …                  │  │  显存与窗口           │
│           │  └─────────────────────────────┘  │  vram  window-blend   │
│           ├───────────────────────────────────┤  输出                 │
│           │  预览画布（结果 / 参考 / 对比）    │  size frames seed     │
│           │                                   │  path name crf        │
├──────────┴───────────────────────────────────┴───────────────────────┤
│ ✔ 3 项检查通过  ⚠ 1 项警告   [命令预览]        [取消]  [开始生成 ⌘↵] │
└──────────────────────────────────────────────────────────────────────┘
```

---

## 5. 功能清单

优先级：**P0 = MVP 必须** · **P1 = 首个正式版** · **P2 = 后续增强**

### A. 安装、环境与引擎

| ID | 功能 | 优先级 | 说明 / 验收要点 |
|---|---|---|---|
| A01 | NSIS 安装与卸载 | P0 | 自定义目录、开始菜单、桌面快捷方式默认勾选可取消、卸载清理注册表；模型/输出/缓存在安装目录外，卸载默认保留并明确提示 |
| A02 | 首次启动向导 | P0 | 5 步：硬件检测 → 安装/选择引擎 → 选模型根 → 下载推荐包 → 跑示例；每步可跳过，可重入 |
| A03 | GPU / 驱动 / CUDA 检测 | P0 | 复用 `hardware.py`：nvidia-smi → 注册表兜底；展示型号、显存、驱动、驱动支持的 CUDA 上限、设备数 |
| A04 | 架构判定与支持性门槛 | P0 | 由算力判定 `sm_86/89/120/121`；Turing（20 系）/ A100 / H100 等**直接阻断**并说明原因；驱动需支持 CUDA 12.8+ |
| A05 | tela 引擎定位 | P0 | 顺序：设置路径 → 安装目录 `bin\tela\<ver>\` → PATH；`tela --version` 解析版本/ABI；不兼容版本给出警告与升级入口 |
| A06 | 引擎安装 / 升级 / 回滚 | P1 | 从 GitHub Releases 下载 `tela-windows-x86_64.zip`（约 595 MB），用 `SHA256SUMS.txt` 校验；解压到版本化目录并原子切换；保留上一版可回滚；支持离线 zip 导入与代理 |
| A07 | 版本能力探测 | P1 | 解析 `tela --help` / 子命令帮助生成 capability map；上游新增/删除 flag 时自动禁用或灰显对应控件；锁定支持区间（v0.4.x） |
| A08 | ffmpeg / ffprobe | P0 | 优先级：内置 → PATH → 自定义；缺失时阻断 mp4 输出并给一键获取；子进程 PATH 注入内置目录 |
| A09 | `tela doctor` 面板 | P0 | 调 `tela doctor --json`，解析 GPU、sm_arch、显存、6–24 GB residency plan、模型根、缓存、ffmpeg、codec_gazer；问题项直接给"去修复"按钮 |
| A10 | 路径与模型根管理 | P0 | `TELA_MODELS`、`TELA_CACHE`、`TELA_OUTPUT_DIR`；打开目录、容量统计；模型根 + 可选只读 ComfyUI 目录（引擎不认 `COMFYUI_MODELS`，由应用自己合并扫描） |
| A11 | 环境变量与代理 | P1 | `HF_ENDPOINT`、`HF_TOKEN`、`HTTP(S)_PROXY`、`NO_PROXY`、`TELA_*`；只注入子进程；可查看"本次生效环境" |
| A12 | 自检与诊断包 | P1 | 一键体检（doctor + 权限 + 磁盘 + 端口 + 路径）；导出 zip（版本、doctor、脱敏配置、最近日志） |

### B. 模型与资产

| ID | 功能 | 优先级 | 说明 / 验收要点 |
|---|---|---|---|
| B01 | 模型清单与状态 | P0 | 扫描 `diffusion_models/`、`text_encoders/`、`vae/`、`loras/`、`refmods/`；按角色分组；显示体积、来源根、是否被当前方案引用 |
| B02 | 缺失检测 | P0 | 按当前模式 + 精度计算所需文件；缺失列表含文件、体积、目标路径、磁盘空间校验；一键下载 |
| B03 | 下载中心 | P1 | 内置清单（仓库/子路径/大小/SHA256/适用架构）；队列、并发上限、断点续传、速度/剩余时间、暂停/恢复/取消、失败重试、镜像切换 |
| B04 | 推荐方案包 | P1 | 「极简包 / 标准包 / 全能包 / Blackwell NVFP4 包」；按 GPU 自动选中；显示总量与预计首次出图时间 |
| B05 | 手动导入 | P1 | 拖入 `.safetensors`、选择目录、从 ComfyUI 复制/引用（不移动原文件）；文件头与大小校验；同名冲突处理 |
| B06 | 完整性校验 | P1 | 大小校验默认开启；SHA256 支持抽样/全量；中断残留识别为"未完成"，不参与渲染 |
| B07 | ComfyUI 目录复用 | P1 | 自动发现 `~/ComfyUI/models`、`%USERPROFILE%\Documents\ComfyUI\models`，也可手动指定；仅在用户显式配置后合并，DiT / LoRA 以绝对路径传给引擎并标记「外部目录」；文本编码器与视频 VAE 例外，引擎按固定文件名只从模型根读取 |
| B08 | 模型详情卡 | P1 | 精度（INT4 / NVFP4 / INT8 / BF16）、适用 sm、显存参考、配套文本编码器/VAE、推荐 quant、来源链接、许可提示 |
| B09 | LoRA 管理 | P1 | 列表、默认强度/模式推断（INT4→branch，INT8→fold）、精度兼容性检查、启用/禁用、生成页快速挂载 |
| B10 | 删除 / 移动模型 | P2 | 删除到回收站；跨盘移动带进度；完成后重建索引 |
| B11 | 缓存管理 | P1 | `TELA_CACHE`（w4a4 / nvfp4 / text-w4a16）占用、查看、清理；说明重建代价 |
| B12 | 存储体检 | P2 | 模型 + 输出 + 缓存总量、按盘分布、低空间预警 |

**核心模型体积（用于文案与磁盘校验，实际以清单为准）**：DiT INT4 单文件 ≈ 11.8 GB，NVFP4 ≈ 12.8 GB；Qwen3-VL 32B 文本编码器 ≈ 14.7 / 15.7 GB；图像 VAE ≈ 1.1 GB；极简可用一套 ≈ 30 GB，全量 80 GB+。模型**不随安装包分发**。

### C. 生成工作台（核心）

| ID | 功能 | 优先级 | 说明 / 验收要点 |
|---|---|---|---|
| C01 | 模式选择器 | P0 | 卡片式模式：角色替换 / 多参考 / 单图动画 / 文生视频+语音 / 首尾帧 / 16MP 静图 / 4–8MP 静图 / pi-H3 快速 / Viggle Remake / 长视频 / 故事板 / 局部重绘；每种带推荐参数 |
| C02 | 参考素材槽 | P0 | 图片/视频/音频拖放；顺序即 `<Picture 1..N>`、`<Video 1>`、`<Audio 1>`；缩略图、时长、分辨率；拖拽排序；每项尺寸修饰（`:0.92mp` / `:512x512` / `:0.28mp`）；类型错误提示 |
| C03 | 引用一致性检查 | P0 | 提示词出现 `<Picture N>` 超出槽位数 → 阻断；存在未被引用的槽位 → 警告 |
| C04 | 提示词编辑器 | P0 | 等宽字体、行号、草稿自动保存、字数统计；运行前落盘为 `prompt.txt` 并以 `@file` 传入，避免命令行转义问题 |
| C05 | H3 六段式模板 | P0 | `subject_definitions` / `summary` / `retention_analysis` / `detailed_description` / `overall_soundscape` / `non_diegetic_music` 分区编辑；一键插入骨架；纯文本与分区双向同步 |
| C06 | 台词语法辅助 | P1 | `<d>[English] …</d>` 高亮；语言代码下拉；逐句列表；未闭合标签或缺少 `(S1)` 时警告 |
| C07 | 提示词库 | P1 | 片段/整段保存、标签、搜索、插入、导入导出；内置官方模板与示例 |
| C08 | 负面提示词 | P1 | 仅 `cfg > 1.0` 可用；否则灰显并注明原因 |
| C09 | 基础参数 | P0 | checkpoint / preset；size 预设 + 自定义（强制 32 倍数、宽高比锁定）；frames 网格吸附（`1` 或 `17k+5`，显示秒数 @24fps）；seed（0 / -1 / 自定义 / 随机）；输出路径、格式、命名模板、CRF、pix-fmt |
| C10 | 采样参数 | P0 | sampler（lcm / euler / piflow）、steps、cfg、shift（V/A）、knots；按 checkpoint 自动填推荐值；一键"恢复推荐" |
| C11 | 精度参数 | P0 | 分部件设置 `dit / attn / attn-dense / attn-sparse / vae-video-enc / vae-video-dec / text`；按架构与 checkpoint 过滤非法选项；每项附含义与显存影响 |
| C12 | 加速与缓存 | P1 | `spark`（topk / warmup / min-rows / tau）、`step-cache`（reuse / tea / taylor + thresh）、`cuda-graph`、`ref-cache`、`ref-tokens`、`ref-mask`、`ref-vlm-drop`、`qkv-chunk`、`preload-codecs`、`encode-cache` |
| C13 | LoRA 与适配器 | P1 | 多 LoRA（文件 / 强度 / fold·branch·ref）；INT4/NVFP4 自动加 `:branch`；`none`；`--dwd-adapter`；`--image-vae auto/off/path` |
| C14 | 音频策略 | P1 | `forced / generate / none / 外部音频文件`；有 guide 视频时默认 `forced` 并展示其音轨；无 guide 默认 `generate` |
| C15 | 首尾帧 | P1 | first/last frame 槽位；同一文件 = 无缝循环；省略 last = 首帧 I2V；与 `--ref` 图片/视频互斥；尺寸可从首帧推断 |
| C16 | 长视频与窗口 | P1 | `--vram-budget`、`--window-frames / overlap / blend / rope`；按帧数建议窗口；`warmup:4:5` 作为推荐预设；双竖线分隔的多窗口提示词编辑辅助 |
| C17 | Viggle Remake | P1 | `--preset viggle-remake`、swap/edit checkpoint、`--pins`、`--keyframe-until`、source guide、sheet 参考；pins 与首尾帧互斥校验 |
| C18 | pi-H3 1.5 | P1 | 4/2 步 DWD、shift `12/3`、`--dwd-adapter` 或 Video VAE 适配器；说明"DWD 模式无需 Video VAE" |
| C19 | 显存与耗时预估 | P1 | 输入 GPU / 分辨率 / 帧数 / 精度 / 窗口 → 估算峰值显存与耗时；超预算时建议 6/8/12/16 GB 档、降分辨率或开 spark；显示同配置历史实测 |
| C20 | 硬约束校验器 | P0 | 见 §6；三级结果；定位到控件；提供一键修复 |
| C21 | 命令预览与导出 | P0 | 实时生成完整 argv（可视化转义）；复制、导出 `.ps1` / `.bat`、保存为配方 JSON |
| C22 | 专家模式 | P1 | 原始 flags 文本区（每行一个），解析回填表单；未知/冲突 flag 警告 |
| C23 | 运行控制 | P0 | 开始 / 取消（终止进程树）/ 强制结束；GPU 独占锁；运行中锁定关键参数，可"复制为新任务" |
| C24 | 日志面板 | P0 | stdout+stderr 合并、分级着色、过滤/搜索、暂停滚动、复制、导出；环形缓冲 + 批量刷新（避免 Tk 卡顿）；完整日志落盘 `run.log` |
| C25 | 进度显示 | P1 | 解析 HUD/日志中的 step/frame 行 → 进度、速度、ETA；解析失败时只显示"已运行 mm:ss + 最近活动时间"，**不伪造百分比**。子进程非 TTY，遵循上游约定不显式传 `--preview off`（保持 `auto`） |
| C26 | 资源监控 | P1 | 运行中轮询 nvidia-smi：显存、利用率、温度、功耗；结束后保留峰值并与预估对比 |
| C27 | 失败诊断 | P0 | 常见错误映射为中文可行动建议：OOM、模型缺失、GPU 不支持、驱动过旧、ffmpeg 缺失、权重损坏、参数非法、路径权限、磁盘满；原始错误可折叠 |
| C28 | 结果预览 | P0 | 图片：缩放 / 平移 / 适应 / 1:1 / 像素信息；视频：WebView2 内嵌原生播放（进度、倍速、逐帧），异常时回退系统播放器；新结果自动聚焦 |
| C29 | 一键复现与变体 | P0 | 从结果反填全部参数；改 seed / 提示词 / 尺寸后另存为新任务；参数 diff |
| C30 | 会话恢复 | P1 | 关闭时保存草稿与队列；重启后未完成任务标记"中断"并可重跑 |
| C31 | 内置示例工程 | P1 | 官方 canonical 场景（La Dama `crush`、`night car` 等）作为示例配方；素材按许可提示单独下载 |
| C32 | 配方（Recipe）管理 | P1 | 整套参数保存/命名/分类/导入导出；内置推荐配方（角色替换、15s 语音、16MP 静图、6GB 流式、长视频 warmup） |

### D. 队列与批量

| ID | 功能 | 优先级 | 说明 / 验收要点 |
|---|---|---|---|
| D01 | 队列基础 | P0 | 待运行 / 运行中 / 完成 / 失败 / 已取消；耗时、产物、取消、重试、复制、删除 |
| D02 | 串行调度 | P0 | GPU 独占，同一时刻只跑一个 render；启动前检测 serve 是否运行并提示 |
| D03 | 队列持久化 | P1 | JSON 落盘；重启恢复；重复启动幂等 |
| D04 | 批量矩阵 | P1 | 维度：seed（值列表/区间/数量）、尺寸、步数、cfg、精度、提示词列表、参考图列表；笛卡尔积预览、去重、总任务数/时长/磁盘估算 |
| D05 | 批量命名 | P1 | 模板变量 `%seed%` `%index%` `%prompt%` `%date%`…；冲突自动加序号 |
| D06 | 批量失败策略 | P2 | 继续 / 暂停 / 重试 N 次；失败汇总表 |
| D07 | 任务依赖 | P2 | 首尾帧串接：上一任务产物作为下一任务 `first_frame` |
| D08 | 队列导入导出 | P2 | JSON/CSV；批量生成命令行脚本 |
| D09 | 定时开始 | P2 | 指定时间开跑（夜间），结束可关机/休眠 |
| D10 | 系统通知 | P1 | 完成/失败发 Windows 通知 + 提示音，可关闭 |

### E. 作品库

| ID | 功能 | 优先级 | 说明 / 验收要点 |
|---|---|---|---|
| E01 | 自动索引 | P0 | 扫描输出目录（含自定义目录），增量索引，忽略临时/隐藏文件 |
| E02 | 网格 / 列表 | P0 | 缩略图、类型徽标、时长/分辨率、日期、模型、seed；虚拟滚动 |
| E03 | 过滤与搜索 | P0 | 类型、模式、日期、模型、seed、标签、收藏；提示词全文搜索 |
| E04 | 详情面板 | P1 | 大图/播放、完整参数、命令行、引用素材、tela 版本、耗时、峰值显存、路径 |
| E05 | 元数据旁车 | P0 | 每个产物写 `<name>.json`（或统一索引）：argv、参数、seed、版本、环境摘要；可关闭 |
| E06 | 一键复现 | P0 | 从库回到工作台，参数完整还原 |
| E07 | 对比视图 | P1 | 图片并排/叠加；视频同步播放；参数 diff 高亮 |
| E08 | 收藏 / 标签 / 评分 | P2 | 本地元数据，可过滤 |
| E09 | 文件操作 | P1 | 打开所在文件夹、默认程序打开、复制路径、重命名、删除到回收站（二次确认） |
| E10 | 作为输入 | P1 | 把作品拖到"参考 / 画布 / 首尾帧"槽位，跨任务复用 |
| E11 | 导出 / 分享 | P2 | 带参数的图卡/JSON、转 GIF/缩略图、批量复制 |

### F. RefMod（可复用参考潜变量）

| ID | 功能 | 优先级 | 说明 / 验收要点 |
|---|---|---|---|
| F01 | 创建向导 | P1 | 参考（可多个）、尺寸、concept、description、retention、mask、max-seconds、frames、dtype、输出名 |
| F02 | 预检 | P1 | 展示将写入 `refmods/<name>.safetensors`；重名确认；预计大小/耗时；与 `tela refmod` argv 一致 |
| F03 | 列表管理 | P1 | 缩略图、来源、概念、描述、大小；重命名/删除/打开目录 |
| F04 | 生成页挂载 | P1 | 选择 refmod + strength（0–1）+ copies（1–10）；多选叠加；`none` 清除；Viggle Remake 下说明可替代 sheet |
| F05 | 批量与迁移 | P2 | 从一组图片批量创建；导入外部 RefMod 文件 |

### G. 故事板（`--shots`）

| ID | 功能 | 优先级 | 说明 / 验收要点 |
|---|---|---|---|
| G01 | 镜头列表 | P1 | 增删、拖拽排序、复制；编号 S01…；总时长与总帧数汇总 |
| G02 | 每镜字段 | P1 | `prompt / prompt_neg / frames 或 seconds / seed / cfg / ref / refmod / first_frame / last_frame / chain`；帧数网格校验 |
| G03 | 视觉时间轴 | P1 | 横向卡片：时长、首帧缩略图、引用素材；点击定位 |
| G04 | 首尾帧串接 | P1 | "沿用上一镜最后一帧"（`prev` / `chain`）；链条断裂/引用缺失警告 |
| G05 | 导入导出 | P1 | `storyboard.json` 双向；兼容数组或 `{"shots":[…]}`；内置示例 |
| G06 | 整体渲染 | P1 | 生成 `--shots @storyboard.json`；单实例热引擎；按镜头聚合进度；失败定位到具体镜头 |

### H. 局部重绘 / FaceFix

| ID | 功能 | 优先级 | 说明 / 验收要点 |
|---|---|---|---|
| H01 | Canvas 载入 | P1 | 图片/视频；显示尺寸/时长；视频抓帧预览 |
| H02 | 遮罩导入 | P1 | PNG/JPG/WebP/MP4；说明"白=编辑、黑=保留、灰=羽化"；警告 alpha 通道无效 |
| H03 | 遮罩微调 | P1 | `invert` / `grow` / `feather` 参数与实时预览；`denoise` 滑杆；`diff-diffusion auto/on/off` |
| H04 | 遮罩绘制 | P2 | 内置画刷/橡皮/矩形/填充；逐帧或关键帧；导出 PNG/MP4 |
| H05 | FaceFix | P1 | 开关；要求 canvas + mask；说明自动裁剪回贴；建议 denoise 0.55–0.75；尺寸下限提示 |
| H06 | 保留原音轨 | P1 | 视频重绘默认 `--audio <canvas.mp4>`，可关闭 |
| H07 | 结果对比 | P1 | 原图/结果滑动对比；视频同步播放 |

### I. 服务端（`tela serve`）

| ID | 功能 | 优先级 | 说明 / 验收要点 |
|---|---|---|---|
| I01 | 启动 / 停止 | P1 | checkpoint、quant、lora、`--listen`、`--preload-codecs`、crf/pix-fmt；端口占用检测；启动后轮询 `/health` 到 ready |
| I02 | 状态面板 | P1 | 运行时长、VRAM、渲染/视频队列计数、当前请求；实时日志 |
| I03 | 释放显存 | P1 | `POST /free`，显示回收量；不停止进程 |
| I04 | 端点浏览 | P1 | `/health`、`/v1/models`、`/v1/images/generations`、`/v1/images/edits`、`/v1/videos` 生命周期、`/free`；含参数说明与示例 |
| I05 | 在线试调 | P2 | 表单发请求，显示响应/耗时；base64 图片预览；视频轮询；生成 curl / Python 片段 |
| I06 | 客户端接入 | P1 | 本机地址、ComfyUI 节点接入说明；默认仅 127.0.0.1，局域网监听需显式确认 |
| I07 | 与本地生成互斥 | P1 | serve 运行时点"生成"→ 提示走 API 或先停服务，避免抢显存 |

### J. 量化（`tela quantize`）

| ID | 功能 | 优先级 | 说明 / 验收要点 |
|---|---|---|---|
| J01 | 向导 | P2 | `--in`（显式 int8 路径）、`--format int4/nvfp4`、`--lora` 折叠、`--act-scales`、`--hessians`、`--hadamard`、输出路径 |
| J02 | 适用性检查 | P2 | NVFP4 仅 Blackwell；INT4 通用；自动识别 DiT / 文本编码器；显存/耗时预估 |
| J03 | 执行与日志 | P2 | 长任务进度、取消；完成后加入模型列表并标记"自制" |
| J04 | 结果验证 | P2 | 可选最小样例试跑 |

### K. 设置、诊断与更新

| ID | 功能 | 优先级 | 说明 / 验收要点 |
|---|---|---|---|
| K01 | 设置中心 | P0 | 路径、引擎版本、下载源、代理、ffmpeg、通知、日志级别、默认输出/命名、默认参数 |
| K02 | 配置导入导出 | P1 | JSON；支持迁移机器（不含 token 明文） |
| K03 | 日志管理 | P0 | 应用日志 + 按任务日志；大小上限、轮转、清理、打开目录 |
| K04 | 一键体检 | P1 | doctor + 文件系统 + 权限 + 端口 + 磁盘；分级结果与修复建议 |
| K05 | 导出诊断包 | P1 | zip：版本、doctor JSON、脱敏配置、最近日志 |
| K06 | 更新检查 | P1 | GUI 自更新提示（可选）、引擎更新（release notes + 校验 + 回滚）、模型清单更新 |
| K07 | 关于 / 许可 | P1 | 版本、上游链接、第三方许可（tela 与各权重仓库）、无遥测声明 |
| K08 | 高 DPI 与字体 | P1 | PerMonitorV2；微软雅黑 UI；100–200% 缩放检查 |
| K09 | 主题 | P2 | 深色工作台（默认）/浅色 |
| K10 | 快捷键 | P1 | `Ctrl+Enter` 运行、`Ctrl+S` 保存配方、`Ctrl+O` 导入素材、`Ctrl+L` 清屏、`F5` 刷新、`F1` 帮助 |
| K11 | 多语言 | P2 | 中文默认；英文资源预留（i18n 文件，不硬编码） |
| K12 | 便携模式 | P2 | 配置/日志放 exe 旁；模型/输出仍可指向任意目录 |

### L. 系统集成

| ID | 功能 | 优先级 | 说明 / 验收要点 |
|---|---|---|---|
| L01 | 单实例 | P0 | 互斥锁；二次启动唤起已有窗口，避免双任务抢显存 |
| L02 | 全局拖放 | P0 | 素材→槽位；`.safetensors`→模型导入；作品→输入 |
| L03 | 剪贴板 | P1 | 复制命令/路径/seed/提示词；粘贴路径 |
| L04 | 通知 | P1 | 同 D10 |
| L05 | 打开方式 | P1 | 资源管理器定位、默认播放器、复制路径 |
| L06 | 任务栏进度 | P2 | 任务栏进度条/角标 |
| L07 | 阻止休眠 | P1 | 长任务运行时阻止系统睡眠，可关 |
| L08 | 文件关联 | P2 | `.telajob` / `.telarecipe` 双击打开 |

---

## 6. 硬约束校验规则（规则引擎清单）

> 依据：tela CLI 文档 + 官方 `skills/tela/SKILL.md`。GUI 必须在启动前拦截，而不是等引擎报错。

| # | 规则 | 级别 | 处理 |
|---|---|---|---|
| 1 | GPU 架构不在 `sm_86/89/120/121` | 阻断 | 说明支持范围（RTX 30/40/50），禁止安装/运行 |
| 2 | 驱动不支持 CUDA 12.8+ | 阻断 | 给出驱动升级入口 |
| 3 | 视频 `frames` 不等于 `1` 且不是 `17k+5` | 自动 | 吸附到最近合法值并提示（如 73 / 124 / 209 / 243 / 362） |
| 4 | `width/height` 不是 32 的倍数 | 阻断/自动 | 取整并提示 |
| 5 | 输出为图片扩展名但 `frames > 1`（或反之） | 警告 | 提示 tela 会自动按扩展名设 `frames=1` |
| 6 | `--first-frame` / `--last-frame` 与 `--ref` 图片/视频同时使用 | 阻断 | 二者互斥（音频 ref 不受影响） |
| 7 | 使用首/尾帧但 `frames < 5` | 阻断 | 提示最小帧数 |
| 8 | 使用 `--mask` 但没有 `--canvas` | 阻断 | 定位到 canvas 槽 |
| 9 | 使用 `--facefix` 但没有 canvas 或 mask | 阻断 | 同上 |
| 10 | `--denoise < 1.0` 但没有 canvas | 阻断 | 说明只有局部重绘才降噪 |
| 11 | `--pins` 与首/尾帧同时使用 | 阻断 | Viggle Remake 分支内提示 |
| 12 | `cfg <= 1.0` 却填写了负面提示词 | 警告 | 负面提示词不生效，可一键清空 |
| 13 | INT4 / NVFP4 checkpoint 的 LoRA 未使用 `:branch` | 自动 | 强制 `branch` 并说明原因 |
| 14 | 6 步 `lcm` 且 `--lora none` | 警告 | 质量/失败风险，建议改 25 步 euler 或挂 LoRA |
| 15 | Blackwell 上 `dit=w4a4` 或 `vae-video-dec=int4` | 阻断 | 仅 `sm_86/89` 支持 |
| 16 | 非 Blackwell 使用 `nvfp4*` / `attn=fp4` | 阻断 | 仅 `sm_120/121` |
| 17 | `vram-budget 6gb/8gb` 但 checkpoint 不是 INT4 `w4a8` | 警告 | 可能 OOM，建议换 INT4 或提高预算 |
| 18 | `--shift` 不是 `V/A` 格式 | 阻断 | 如 `12/3`、`6/3`、`3/3` |
| 19 | 提示词引用 `<Picture N>` 超出素材槽数量 | 阻断 | 定位到提示词与素材槽 |
| 20 | Ref2VA 提示词过短或缺少六段结构 | 警告 | 提示短提示词容易被 guide 覆盖，建议六段式 |
| 21 | 说话/唱歌但无 `<d>[语言] …</d>` 台词 | 警告 | 可能生成乱码音频 |
| 22 | 当前模式所需模型文件缺失 | 阻断 | 显示文件、体积、目标路径、下载按钮 |
| 23 | 输出目录不可写 / 磁盘空间不足 | 阻断 | 预估产物大小，给换目录入口 |
| 24 | `window-frames > 0` 且 `window-overlap >= window-frames` | 阻断 | 修正 overlap |
| 25 | 长视频估算超显存但未开窗口/未设预算 | 警告 | 建议 `warmup:4:5` 或 6–12 GB 档 |
| 26 | serve 运行中又启动本地 render | 警告 | 说明显存争抢，建议二选一 |
| 27 | 引擎版本不支持所选 flag | 阻断 | 能力探测结果 + 升级/替换建议 |

---

## 7. 生成模式矩阵

| 模式 | 关键输入 | 核心 flags | 输出 | 优先级 |
|---|---|---|---|---|
| 角色替换 Ref2VA | Picture 1..N + guide 视频 + 音频 | `--checkpoint ref2va-int4` `--lora …:branch` `--ref` `--audio forced` | mp4 | P0 |
| 多参考合成 | 人物/道具/场景图 | 多个 `--ref :0.92mp` / `:512x512` | mp4 | P1 |
| 单图动画 I2V | 首帧图 | `--ref start.png` `--size` `--frames 73` `--audio generate` | mp4 | P0 |
| 文生视频 + 语音 | 六段式提示词 + 台词 | FL2VA checkpoint、`--sampler euler --steps 25 --shift 6/3`、`--audio generate` | mp4 | P1 |
| 首尾帧 FL2VA | first / last 图 | `--first-frame` `--last-frame` `--frames 124` | mp4 | P1 |
| 16.82 MP 静图 | 提示词 + 可选参考 | `--checkpoint image-int4` `--image-vae auto` `--size 3552x4736` | png | P0 |
| 4–8 MP 静图 | 提示词 + 参考 | Ref2VA INT8/INT4、`--frames 1 --sampler euler --steps 25 --shift 3/3` | png | P1 |
| pi-H3 1.5 快速 | 提示词 | `--sampler piflow --steps 4 --shift 12/3` `--dwd-adapter` | mp4 | P1 |
| Viggle Remake | 源视频 + sheet/RefMod | `--preset viggle-remake` `--pins` `--keyframe-until` | mp4 | P1 |
| 长视频 | 提示词（可分窗） | `--window-frames 141 --window-overlap 39 --window-blend warmup:4:5` | mp4 | P1 |
| 故事板 | 多镜头 JSON | `--shots @storyboard.json` | mp4 | P1 |
| 局部重绘 / FaceFix | canvas + mask（+ ref） | `--canvas` `--mask` `--denoise` `--facefix` `--audio` | mp4/png | P1 |
| RefMod 构建 | 参考素材 | `tela refmod … -o name` | safetensors | P1 |

---

## 8. 硬件档位推荐（UI 默认值来源）

| 显存 | 推荐 checkpoint | 精度 / 加速 | 典型分辨率 | 帧数 | 预算 | 备注 |
|---|---|---|---|---|---|---|
| 6–8 GB | INT4 `*‑int4` | `dit=w4a8` + spark + 6/8gb | 0.5–0.92 MP | 73 | `6gb` / `8gb` | 需 32 GB+ 主机内存；速度慢 |
| 10–12 GB | INT4 `*‑int4` | `w4a8` + spark | 0.92 MP | 73–124 | `12gb` | 部分长片需开窗 |
| 16 GB | INT4 `*‑int4` | `w4a8` + spark | 0.92–1.2 MP | 124 | `auto` / `16gb` | 15 s 以内多可单窗 |
| 24 GB | INT4 / NVFP4 | `w4a8` 或 `nvfp4` | 0.92 MP | 124–362 | `auto` | 长视频用窗口；16 MP 静图 |
| 48–96 GB | NVFP4 / INT4 | `nvfp4`，质量优先加 `dit=nvfp4a8` | 0.92–2 MP | 362+ | `auto` | 60 s 窗口、16 MP 批量 |
| Blackwell（`sm_120/121`） | NVFP4 `*‑nvfp4` | `dit=nvfp4`（速度）/ `nvfp4a8`（质量），可选 `attn=fp4` | 同上 | 同上 | 同上 | 禁用 `w4a4` / `int4` 解码 |

UI 行为：首次检测后自动选中一档，所有参数面板显示"推荐值"徽标；用户改动后标记"自定义"，可一键恢复。

---

## 9. 数据与文件布局

```
%LOCALAPPDATA%\TelaStudio\              # 安装根目录（NSIS 默认）
├─ TelaDesktop.exe
├─ _internal\                           # PyInstaller onedir
├─ bin\
│  ├─ tela\0.4.34\tela.exe              # 版本化，可回滚
│  ├─ tela\0.4.33\tela.exe
│  └─ ffmpeg\ffmpeg.exe, ffprobe.exe
├─ config\settings.json                 # 配置（UTF-8 BOM 兼容）
├─ jobs\<job-id>\job.json               # 任务快照（argv、参数、素材、环境）
│                run.log
│                assets\                # 落盘的 prompt.txt、遮罩副本等
├─ library\index.json                   # 作品索引
│           thumbs\                     # 缩略图缓存
└─ logs\app-2026-12-06.log

%USERPROFILE%\.tela\models\             # TELA_MODELS（可改）
├─ diffusion_models\
├─ text_encoders\
├─ vae\
├─ loras\
└─ refmods\

%USERPROFILE%\tela-output\              # TELA_OUTPUT_DIR（可改）
%USERPROFILE%\.cache\h3\                # TELA_CACHE（可改）
```

- **模型、输出、缓存均在安装目录之外**：卸载不删除；卸载时只询问是否保留 `config/jobs/library/logs`。
- 所有配置写入采用"临时文件 + 原子替换"，兼容带/不带 BOM 的 UTF-8。
- 作品索引 < 1 万条用 JSON 即可；超过再考虑 SQLite（见待确认项）。

---

## 10. 非功能性需求

| 类别 | 要求 |
|---|---|
| 平台 | Windows 10 1903+ / Windows 11 x64；仅 NVIDIA RTX 30/40/50；无 CPU 模式 |
| 依赖 | NVIDIA 驱动（CUDA 12.8+）、ffmpeg/ffprobe（内置或 PATH）；tela 引擎 |
| 安装包 | 含 tela 约 650–750 MB；不含模型；模型另需 30–80 GB+ |
| 启动性能 | 冷启动 < 2 s（不含 doctor）；doctor 缓存命中 < 1 s、未命中 < 3 s |
| UI 响应 | 主线程零磁盘/网络/子进程阻塞；日志批量刷新；1000 行日志插入 < 50 ms；缩略图后台生成 |
| 长任务 | 取消 3 s 内终止进程树并释放显存；日志不丢；崩溃后队列可恢复 |
| 下载 | 断点续传、SHA256、并发 2–3、失败重试 3 次、镜像切换、可选限速 |
| 安全 | 无 shell 拼接；默认仅 127.0.0.1；token 用 DPAPI 加密存储；无遥测；自定义 http 源需显式确认 |
| 可维护 | flags schema 版本化 + 能力探测；命令构建器单元测试覆盖每条校验规则；runner 可 mock |
| 可用性 | 键盘可达、对比度达标、字体缩放 100–200% 不破版；错误信息"可行动" |
| 本地化 | 中文默认，英文资源预留；术语中英对照 |

---

## 11. 里程碑

### M0 · 骨架（约 1–2 周）
- 安装器改品牌，移除 torch/pip 链路
- 导航框架 + 环境页 + 设置页
- GPU / 驱动 / sm 架构 / 支持性门槛
- tela 定位、版本解析、`doctor --json` 展示
- 路径与日志基础设施

**出口**：干净机器能装、能起、能正确判断"这台机器能不能跑"。

### M1 · MVP（核心可用）
- 参数模型 + 命令构建器 + 校验规则引擎（§6 全量）
- 两个 P0 模式：Ref2VA 角色替换、16.82 MP 静图（+ I2V）
- 素材槽、六段式提示词编辑器、命令预览
- 运行/日志/取消/失败诊断
- 结果预览（图片 + 视频抓帧）
- 作品库索引 + 一键复现
- 基础队列、单实例、拖放

**出口**：不碰命令行完成"选素材 → 写提示词 → 出片 → 复现"闭环。

> **状态（2026-12-07）：M1 已交付（`0.2.0`）；M2 已完结（`0.3.0`）** —— 资产页、引擎互斥、显存/耗时预估、批量 seed、任务通知、启动检查更新已交付；**下载中心（M2-C）推后**，界面入口标注为「后续里程碑」。 工作台、队列、作品库与一键复现可用；验收场景 §12-1 与 §12-2 因本机缺少模型、且只有 RTX 5090 而未能验证（见 `docs/superpowers/plans/2026-12-07-m1-mvp-master.md` 的 Phase E 记录）。
>
> **状态更新（2026-12-09）：M3 下载中心交付（`0.3.3`）** —— B03 的主体已落地：内置清单（仓库 / 子路径 / 大小 / 可选 SHA256 / 适用架构）、并发 2 的队列、整文件断点续传、暂停 / 恢复 / 取消、失败退避重试、官方与 hf-mirror 镜像切换、推荐包（`minimal` / `standard` / `nvfp4`），并接进资产页与工作台校验的「去下载」入口。仍未做：离线 zip 导入、每文件多连接分段下载。真机单文件下载已验证（`ostris_h3_image_vae_fp16` 1.1 GB，`verified=size`）。
>
> **状态更新（2026-12-08）：P1 收尾 + 真实验证** —— A11（部分）、C21（导出 .ps1/.bat）、K10（部分）、L04、L07 与「记住上次页面」已交付；用 `F:\Workspace\tela-models` 的真实模型与 `tela 0.4.27` 跑通 §12-1 首次闭环（t2v 320×320 / 73 帧），并校准了真实进度输出（管道下需 `--preview on` 才有 `step n/m`）。§12-2 仍需非 RTX 30/40/50 的机器。

### M2 · 资产与全模式
- 下载中心（断点续传/校验/镜像/离线导入）+ 推荐包
- ComfyUI 目录复用
- FL2VA / T2V / 首尾帧 / pi-H3 / Viggle Remake
- 显存与耗时预估、批量 seed、通知、更新检查

### M3 · 创作增强
- RefMod 向导与管理
- 故事板可视化编辑
- 长视频窗口 + 分窗提示词
- 局部重绘（遮罩导入/微调）+ FaceFix
- 对比视图、配方库、示例工程

### M4 · 平台化
- `tela serve` 控制台 + API 试调
- `tela quantize`
- 诊断包、主题、快捷键、多语言
- 性能与稳定性打磨

---

## 12. MVP 验收场景

1. **首次闭环**：干净 Win11 + RTX 4090，无 tela、无模型 → 安装 → 向导 → 下载引擎与极简包 → 跑默认 Ref2VA 示例 73 帧 → 产出 mp4 可播放，日志/参数/耗时完整。
2. **不支持硬件**：RTX 2080 → 启动即明确阻断并解释支持范围，不出现裸 CUDA 报错。
3. **6 GB 档**：`vram-budget 6gb` + INT4 `w4a8` 跑 73 帧不 OOM，显存曲线可见。
4. **取消**：30 s 任务中途取消 → 进程树退出、显存回落、队列状态正确、无残留临时文件。
5. **非法组合**：首帧 + `--ref` 图片 → 被阻断并定位到具体控件。
6. **缺模型**：给出缺失文件名、体积、目标路径与下载按钮，下载完成后可直接开跑。
7. **复现**：从作品库还原参数、同 seed、同版本重跑 → 结果一致（允许非确定性差异说明）。
8. **断网**：下载失败可恢复；离线导入引擎 zip 与模型文件可正常使用。
9. **serve**：启动 → `/health` ready → `/free` 回收显存 → 停止后端口释放。
10. **崩溃恢复**：任务运行中杀进程 → 重启后队列标记"中断"，不把半个产物标成完成。

---

## 13. 明确不做（本期边界）

- ❌ 节点图 / 连线工作流编辑器（ComfyUI 已覆盖）
- ❌ 模型训练、LoRA 训练、数据集管理
- ❌ 云端账号、计费、远程 GPU 调度
- ❌ 视频剪辑时间线 / NLE
- ❌ CPU 推理；Turing / A100 / H100 支持
- ❌ Linux / macOS GUI
- ❌ 自带 ComfyUI 运行时

---

## 14. 待确认问题

| # | 问题 | 建议 |
|---|---|---|
| 1 | 安装包是否内置 tela 二进制？ | **已定**：内置最新稳定版；另提供轻量包（首次启动下载引擎） |
| 2 | UI 技术栈：继续 tkinter，还是 WebView2/Electron？ | **已定**：WebView2 + pywebview + React，见 design.md ADR-001/003 |
| 3 | 视频预览方案 | **已定**：内嵌 WebView2 原生 `<video>`；ffmpeg 只用于缩略图抽取 |
| 4 | tela 是否有结构化进度输出？ | 若无，接受"日志启发式 + 不伪造百分比"；后续可向上游提 `--json` 事件 |
| 5 | 模型下载默认源 | `huggingface.co` 为主，`hf-mirror.com` 可切换；首次下载前测速 |
| 6 | 是否内置 ffmpeg？ | 建议内置（约 80 MB），避免 PATH 问题 |
| 7 | 是否需要英文 UI？ | 先中文，资源文件预留 i18n |
| 8 | 品牌名与图标 | `Tela Desktop` / `Sfumato Studio`；需与上游品牌使用许可确认 |
| 9 | 最低 Windows 版本与驱动版本 | 建议 Win10 1903+（WebView2/DPI 兼容） |
| 10 | 作品库存储 | < 1 万条用 JSON 索引；更大再上 SQLite |
| 11 | 是否记录模型哈希用于严格复现 | 建议记录大小 + 可选 SHA256，避免每次全量哈希拖慢启动 |
| 12 | 是否支持与 ComfyUI 同时运行 | 允许，但明确显存争抢与 OOM 风险提示 |

---

## 附录 A：CLI → GUI 映射速查

| tela 能力 | GUI 位置 | 说明 |
|---|---|---|
| `tela doctor --json` | 环境页 / 设置·自检 | 解析为卡片，不展示原始 JSON（可折叠） |
| `tela --version` | 顶部状态条 / 设置 | 引擎版本与 ABI |
| `tela render --checkpoint` | 参数·模型 | 下拉选择已安装 DiT，显示精度/适用架构 |
| `--preset` | 参数·模型 | 预设 + Viggle Remake 开关 |
| `--ref` | 素材槽 | 顺序即 `<Picture N>` / `<Video 1>` / `<Audio 1>` |
| `--refmod` | 素材槽 / RefMod 页 | strength / copies |
| `--shots @json` | 故事板页 | 可视化编辑后导出 |
| `--canvas` `--mask` `--denoise` `--facefix` | 局部重绘页 | 遮罩语义可视化 |
| `--first-frame` `--last-frame` | 素材槽·首尾帧 | 与 ref 互斥 |
| `--prompt @file` | 提示词编辑器 | 自动落盘，避免转义 |
| `--prompt-neg` `--cfg` | 参数·采样 | cfg ≤ 1 时禁用 neg |
| `--size` / `--width` / `--height` | 参数·输出 | 预设 + 自定义，32 倍数 |
| `--frames` | 参数·输出 | 网格吸附 + 时长预览 |
| `--seed` | 参数·输出 | 0 / -1 / 自定义 / 骰子 |
| `--sampler` `--steps` `--cfg` `--shift` `--knots` | 参数·采样 | 按模型给推荐值 |
| `--quant …` | 参数·精度 | 分部件下拉，非法项禁用 |
| `--spark` `--step-cache` `--cuda-graph` | 参数·加速 | 开关 + 高级数值 |
| `--lora` `--dwd-adapter` `--image-vae` | 参数·模型 | 多 LoRA 列表 |
| `--audio` | 参数·音频 | forced / generate / none / 文件 |
| `--vram-budget` `--window-*` | 参数·显存 | 档位 + 窗口参数 |
| `--crf` `--pix-fmt` `--name` | 参数·输出 | 质量与命名 |
| `tela refmod` | 工具·RefMod | 向导生成 |
| `tela serve` | 服务页 | 进程管理 + API 面板 |
| `tela quantize` | 工具·量化 | 向导 + 长任务 |
| `TELA_MODELS` 等 | 设置·路径 | 只注入子进程 |
