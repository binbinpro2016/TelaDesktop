# Tela Desktop · 项目设计文档

> 项目代号：**Tela Desktop**（暂定）
> 文档版本：v1.0 · 2026-12-06
> 关联文档：[features.md](./features.md)（功能清单，本文的需求基线）
> 上游引擎：[sfumato-ai/tela](https://github.com/sfumato-ai/tela) · 基线版本 `v0.4.34`
> 基座项目：`../win-demo-app`（Windows 安装器 + PyInstaller + 硬件探测）
> 状态：设计评审中，**未开始编码**

---

## 0. 决策摘要（相对 features.md 的变化）

| 议题 | features.md 待确认项 | 本设计结论 |
|---|---|---|
| 引擎分发 | 是否内置 tela | **内置构建时的最新稳定版**；设置页可检查更新、安装、切换、回滚 |
| 引擎回滚 | 未定义 | 始终保留**最近一个**旧版本作为备份；回滚即与当前版本互换 |
| UI 技术栈 | tkinter 还是 WebView2 | **WebView2**（EdgeChromium 内核），Python 侧用 pywebview 承载 |
| 前后端通信 | 未定义 | 本地 HTTP + SSE 事件流（不用 `js_api` 传大消息） |
| 视频预览 | ffmpeg 抓帧或内嵌 WebView2 | **WebView2 内嵌 `<video>` 原生播放**；抓帧仅用于缩略图 |
| 前端框架 | 未定义 | React 18 + TypeScript + Vite + Tailwind + Radix 原语 |
| 应用状态存储 | JSON 或 SQLite | **SQLite（stdlib）+ 每任务 `job.json` 快照** |
| 视觉风格 | 未定义 | Modern Dark / 电影感深色 + 琥珀色强调，密度档 8/10 |

---

## 目录

1. [项目概述](#1-项目概述)
2. [需求基线](#2-需求基线)
3. [架构决策记录（ADR）](#3-架构决策记录adr)
4. [总体架构](#4-总体架构)
5. [目录与文件布局](#5-目录与文件布局)
6. [后端设计](#6-后端设计)
7. [前端设计](#7-前端设计)
8. [打包与分发](#8-打包与分发)
9. [安全与隐私](#9-安全与隐私)
10. [可观测性与诊断](#10-可观测性与诊断)
11. [测试策略](#11-测试策略)
12. [里程碑与工作分解](#12-里程碑与工作分解)
13. [风险与缓解](#13-风险与缓解)
14. [附录](#14-附录)

---

## 1. 项目概述

### 1.1 一句话定义

**把 tela 的命令行能力，封装成一个"选素材 → 写提示词 → 校验 → 出片 → 复现"的 Windows 桌面工作台，并让引擎与模型像应用内组件一样可安装、可更新、可回滚。**

### 1.2 目标

| # | 目标 | 可衡量标准 |
|---|---|---|
| G1 | 零命令行完成一次生成 | 新用户 10 分钟内跑出第一个 mp4 |
| G2 | 运行前拦截硬约束 | features.md §6 的 27 条规则 100% 有 UI 反馈，阻断项不进入子进程 |
| G3 | 产物可复现 | 每个产物可由 `job.json` 还原为一条可直接执行的命令 |
| G4 | 长任务可控 | 取消 3 秒内结束进程树；崩溃后队列状态可恢复且不误判完成 |
| G5 | 引擎可运维 | 内置即用；检查更新 → 校验 → 原子切换 → 一键回滚，全程不碰命令行 |
| G6 | 原生体验 | 内嵌视频播放、拖放、系统通知、任务栏进度、深色标题栏，不跳浏览器 |

### 1.3 非目标（本期边界）

- 节点图 / 连线工作流编辑器
- 模型训练、LoRA 训练、数据集管理
- 云端账号、计费、远程 GPU
- 视频剪辑时间线 / NLE
- CPU 推理；Turing / A100 / H100 支持
- Linux / macOS 客户端

计划中（不在本期边界内）：集成 llama.cpp 调用本地大模型，完成提示词优化 / 扩写（离线运行，不上传）。

### 1.4 目标用户

| 角色 | 关注点 | 设计含义 |
|---|---|---|
| AI 视频创作者 | 出片速度、参考一致性、批量 seed | 工作台要快，参数有推荐值，队列要稳 |
| 技术型用户 / Agent 开发者 | 命令可复制、参数完整、API 可调 | 命令预览、配方导出、serve 控制台 |
| 小型工作室 | 多项目、素材复用、团队交接 | 作品库、标签、`job.json` 可移植 |
| 排障者 | 为什么失败、显存够不够 | 分级诊断、显存曲线、日志与诊断包 |

---

## 2. 需求基线

功能全集见 [features.md](./features.md) §5（约 110 条，P0/P1/P2 分级）。本文只固定**范围与优先级边界**，不重复逐条验收标准。

### 2.1 MVP（M1）必须包含

| 域 | 内容 |
|---|---|
| 环境 | GPU/驱动/sm 架构判定与阻断、`doctor --json` 可视化、ffmpeg 检测 |
| 引擎 | 内置引擎、版本展示、检查更新、安装/切换/回滚（含备份） |
| 模型 | 扫描（主根 + 可选只读 ComfyUI 目录）、缺失检测、可解析性校验、推荐包下载（断点续传 + 校验）、ComfyUI 复用（DiT / LoRA 走绝对路径） |
| 生成 | Ref2VA 角色替换、I2V 单图动画、16.82 MP 静图、六段式提示词编辑器 |
| 校验 | §6 全量规则 + 字段定位 + 一键修复 |
| 运行 | 队列、日志、取消、失败诊断、显存采样 |
| 结果 | 图片查看、视频内嵌播放、一键复现、作品库索引 |
| 外壳 | 单实例、拖放、设置、日志、安装/卸载 |

### 2.2 迭代增量

- **M2**：FL2VA / T2V / 首尾帧 / pi-H3 / Viggle Remake、批量矩阵、通知、更新检查自动化
- **M3**：RefMod、故事板、长视频窗口、局部重绘 / FaceFix、对比视图、配方库
- **M4**：`serve` 控制台、`quantize`、诊断包、主题、i18n、便携模式

### 2.3 关键约束（来自上游，不可协商）

| 约束 | 内容 |
|---|---|
| 硬件 | 仅 `sm_86 / sm_89 / sm_120 / sm_121`；驱动支持 CUDA 12.8+ |
| 输出 | 视频帧数 `1` 或 `17k+5`；宽高为 32 的倍数 |
| 互斥 | 首/尾帧 与 `--ref` 图片/视频互斥；`--pins` 与首/尾帧互斥 |
| 量化 | `w4a4` 与 `vae-video-dec=int4` 仅 Ada/Ampere；`nvfp4*`、`attn=fp4` 仅 Blackwell |
| 提示词 | 含对白/演唱建议使用 `<d>[语言] …</d>`；引用 `<Picture N>` 不得超出素材槽 |
| 引擎 | 不自带模型；不自动下载权重；模型根只写 `$TELA_MODELS` |

---

## 3. 架构决策记录（ADR）

### ADR-001 · UI 采用 WebView2，Python 通过 pywebview 承载

- **背景**：基座是 tkinter；但本项目需要视频播放、富文本编辑器、复杂拖拽与高密度布局，tkinter 实现成本高、观感差。
- **决策**：使用 **WebView2（EdgeChromium）** 渲染前端；Python 侧用 [pywebview](https://pywebview.flowrl.com/) 的 `edgechromium` 后端创建原生窗口并加载本地 HTTP 地址。
- **理由**：
  - Win10 1903+ / Win11 普遍已带 Evergreen WebView2 Runtime（随 Edge 分发），安装成本低。
  - 原生 `<video>` 直接播放 tela 输出的 H.264 mp4，可拖动进度、逐帧、倍速，**替代 ffmpeg 抓帧预览**。
  - Chromium 的 DevTools 可调试（开发态 F12），前端可用现代工具链。
  - 窗口仍是原生 Win32 窗口，可设深色标题栏、任务栏进度、系统通知。
- **代价**：依赖 WebView2 Runtime；pywebview 引入 pythonnet/.NET 依赖；打包需带前端产物。
- **备选与否决**：
  - Electron：多一套 Node/Chromium 运行时，安装包 +150 MB，且与 Python 后端跨进程通信更绕 → 否决。
  - 纯 WebView2 COM 直连（comtypes）：控制力最强，但要自己实现窗口、消息循环、DPI、生命周期 → 成本过高。
  - tkinter：无法满足视频与编辑器体验 → 否决。
- **兜底**：检测不到 WebView2 Runtime 时，安装器提供离线 Evergreen 安装；用户拒绝则应用以 `--browser` 模式用 Edge `--app` 打开同一前端（功能可用，窗口集成降级）。

### ADR-002 · 本地 HTTP + SSE，而不是 pywebview `js_api`

- **背景**：`js_api` 适合零散调用，但日志流、进度、批量事件需要持续推送；且大量消息走 JS 桥会阻塞 UI 线程。
- **决策**：启动一个**仅绑定 127.0.0.1 的 FastAPI/uvicorn 服务**，前端由同一服务托管；REST 负责命令，SSE 负责事件流。
- **收益**：
  - 前后端彻底解耦，前端可在普通浏览器开发调试；E2E 测试可直接跑 Playwright。
  - 大文件（视频/图片）走 HTTP Range，天然支持拖动播放。
  - SSE 断线自动重连，配合 `Last-Event-ID` 补发日志。
- **安全**：随机端口 + 同源会话 Cookie + Origin 校验 + 变更请求自定义头（见 §9）。

### ADR-003 · 前端：React + TypeScript + Vite + Tailwind + Radix

- **决策**：
  - React 18 + TypeScript（严格模式）
  - Vite 构建，产物为纯静态文件，由后端托管
  - Tailwind CSS v4 + CSS 变量设计令牌
  - Radix Primitives（Dialog / Popover / Tooltip / Tabs / Select / Toast）保证键盘与 ARIA
  - Zustand（UI 态）+ TanStack Query（服务端态）+ SSE reducer（实时态）
  - CodeMirror 6（提示词编辑器）、react-virtuoso（日志/列表虚拟化）、uPlot（显存曲线）
  - lucide-react（统一描边图标，**不使用 emoji 作为结构图标**）
- **理由**：生态成熟、包体可控、无需在运行时引入 Node；Radix 直接满足可访问性要求。
- **约束**：不引入重型 UI 套件（MUI/AntD），避免主题被绑架与包体膨胀。

### ADR-004 · 状态存储：SQLite + 任务快照

- **决策**：应用状态用 SQLite（Python 标准库 `sqlite3`，WAL 模式）；每个任务额外写一份人类可读的 `job.json`。
- **理由**：
  - 作品库需要过滤、全文搜索、增量索引，JSON 在数千条后会退化。
  - `job.json` 作为**可移植的复现凭据**，可导出、可提交 issue、可被 CLI 直接消费。
- **约定**：数据库是索引与运行时状态，`job.json` 是事实快照；两者不一致时以磁盘产物 + `job.json` 为准并可重建索引。

### ADR-005 · 引擎目录：版本化安装 + 单备份槽

- **决策**：引擎不放在应用目录内，独立为 `engines/tela/versions/<ver>/`；`state.json` 记录 `active` 与 `backup`；**最多保留两个版本**。
- **理由**：满足"更新后可回滚，仅保留最近一个备份"；应用升级不会覆盖引擎；切换是目录指针变更，无需复制大文件。
- **代价**：磁盘占用约为单版本的 2 倍（详见 §6.4.6）。

### ADR-006 · 不内嵌推理，只编排 CLI

- **决策**：GUI 永不加载 tela 的动态库（`libtela_w4a4`），只通过子进程与 HTTP 调用。
- **理由**：崩溃隔离、显存可回收、版本可切换、与 CLI 行为一致；避免 ABI 绑定。

### ADR-007 · 桌面密度排版（偏离 Web 的 16px 基准）

- **决策**：正文 13px / 行高 20px，控件高 30–32px，间距 4/8px 体系。
- **理由**：桌面工具一屏信息量大，16px 会导致面板拥挤与滚动疲劳；这是对 ui-ux-pro-max "移动端 16px" 规则的有意偏离，桌面端以 13px + 1.5 行高满足可读性。
- **补偿**：提供 100%–200% 缩放适配；所有正文对比度 ≥ 4.5:1（见 §7.2.3 实测值）。

---

## 4. 总体架构

### 4.1 分层图

```
┌───────────────────────────────────────────────────────────────────────────┐
│ 原生窗口层（Win32 / WinForms via pywebview）                                │
│  · 深色标题栏 · 单实例唤起 · 任务栏进度 · 系统通知 · 阻止休眠               │
├───────────────────────────────────────────────────────────────────────────┤
│ 前端（WebView2 · Chromium）                                                │
│  React SPA ── 设计系统 ── 页面 ── 组件                                     │
│  REST(命令) ↓        ↑ SSE(日志/进度/下载/引擎状态)                         │
├───────────────────────────────────────────────────────────────────────────┤
│ 本地 API 层（FastAPI + uvicorn · 127.0.0.1:随机端口 · 同源会话）             │
│  路由 / 校验 / 规格解析 / 事件总线 / 静态资源 / 媒体 Range                   │
├───────────────────────────────────────────────────────────────────────────┤
│ 领域服务层                                                                 │
│  EngineManager  ModelManager  Downloader  JobRunner  ServeManager          │
│  SpecService    Validator     Library     Thumbnailer  Diagnostics          │
├───────────────────────────────────────────────────────────────────────────┤
│ 基础设施                                                                   │
│  SQLite · 文件原子写 · 日志 · 子进程/Job Object · nvidia-smi 采样 · DPAPI    │
├───────────────────────────────────────────────────────────────────────────┤
│ 外部进程                                                                   │
│  tela.exe（render / refmod / serve / doctor / quantize） · ffmpeg/ffprobe  │
└───────────────────────────────────────────────────────────────────────────┘
```

### 4.2 进程与线程模型

| 执行体 | 归属 | 职责 | 关键约束 |
|---|---|---|---|
| 主线程 | pywebview | 创建窗口、运行 WinForms 消息循环 | 不做任何 I/O |
| uvicorn 线程 | 后端 | 处理 REST / SSE | 单 worker；asyncio 事件循环 |
| JobRunner 线程 | 每任务 1 个 | 启动子进程、读管道、解析进度、写日志 | 全局串行（GPU 独占） |
| Downloader 线程池 | 2–3 并发 | 分块下载、校验、落盘 | 与渲染互不阻塞 |
| Sampler 线程 | 1 个 | 每 1s 调 `nvidia-smi` | 仅在有任务/serve 时运行 |
| Thumbnailer 线程池 | 2 并发 | ffmpeg 抓帧、生成 webp | 低优先级，可取消 |
| tela 子进程 | 每任务 1 个 | 推理 | 通过 Job Object 管理进程树 |
| tela serve 子进程 | 0/1 个 | 常驻服务 | 与本地渲染互斥提示 |

**跨线程通信**：工作线程通过 `loop.call_soon_threadsafe()` 把事件投递到 asyncio 队列；SSE 生成器从队列消费。日志行不直接触碰 Tk/窗口。

### 4.3 启动时序

```
用户双击 TelaDesktop.exe
  ├─ 0. 设置 DPI 感知（PerMonitorV2）、加载配置（UTF-8 BOM 容错）
  ├─ 1. 获取单实例锁
  │      └─ 已存在 → 读取 instance.json → POST /window/focus（带会话令牌）→ 退出
  ├─ 2. 启动后端：绑定 127.0.0.1:0 → 得到端口 → 生成会话密钥
  ├─ 3. 打开 SQLite（迁移）→ 启动事件总线 → 恢复未完成任务标记
  ├─ 4. 快速自检（缓存优先）：引擎版本、GPU、模型根、ffmpeg
  │      └─ 缓存 > 24h 或硬件变化 → 后台刷新，不阻塞首屏
  ├─ 5. 创建 pywebview 窗口，加载 http://127.0.0.1:<port>/?v=<appver>
  ├─ 6. 前端首屏渲染（骨架屏）→ 拉取 /api/bootstrap
  └─ 7. 后台任务：检查引擎更新（每日一次）、扫描作品库增量、预热缩略图
```

**首屏预算**：进程启动 → 可交互 ≤ 2.5s（不含 `doctor` 全量探测）。

### 4.4 一次生成的完整链路

```
[UI] 修改表单
  └─(防抖 250ms)→ POST /api/validate {spec}
        └─ 返回 issues[]（阻断/警告/提示 + field 路径 + 修复动作）
[UI] 点击「开始生成」
  ├─ POST /api/jobs {spec} → 201 {jobId}
  ├─ 服务端：落盘 job.json / prompt.txt → 构建 argv → 再次校验 → 入队
  ├─ JobRunner：Popen(argv) → 分配 Job Object → 读 stdout/stderr
  ├─ SSE: job.started → job.progress* → job.log* → job.finished
  └─ 完成后：探测产物（ffprobe）→ 生成缩略图 → 写 artifacts → library 更新
[UI] 结果出现 → 自动聚焦 → 可播放 / 一键复现 / 打开目录
```

### 4.5 关键设计原则落地

| 原则 | 实现 |
|---|---|
| CLI 唯一事实来源 | 所有推理参数由 `Spec → argv` 单向生成；不存在第二套逻辑 |
| 可复现 | `job.json` 固化 argv、spec、引擎版本、GPU/驱动、seed、耗时、峰值显存 |
| 校验先行 | 前端即时校验（体验）+ 后端权威校验（安全），同一规则集双端共享 JSON |
| 硬件自适应 | `hardware.py` 扩展为 `sm_arch` 判定 + 档位推荐，UI 显示"推荐值"徽标 |
| 长任务友好 | 进程树可控、日志落盘、进度不伪造、崩溃可恢复 |
| 离线友好 | 引擎与 ffmpeg 内置；模型支持离线导入与镜像 |
| 不接管系统 | 环境变量仅注入子进程；默认 127.0.0.1；无遥测 |

---

## 5. 目录与文件布局

### 5.1 代码仓库

```
tela-gui/
├─ app/                         # Python 后端 + 启动器
│  ├─ main.py                   # 入口、单实例、窗口、生命周期
│  ├─ paths.py                  # 目录解析、原子写、BOM 兼容
│  ├─ config.py                 # 设置模型（pydantic）
│  ├─ hardware.py               # GPU/驱动/sm 架构/显存档位
│  ├─ engine.py                 # 定位、版本、能力、安装/切换/回滚
│  ├─ downloader.py             # HTTP Range、多连接、校验、镜像
│  ├─ models.py                 # 模型清单、扫描、缺失、推荐包
│  ├─ spec.py                   # 生成规格 dataclass + JSON Schema
│  ├─ command.py                # Spec → argv
│  ├─ validate.py               # 27 条规则
│  ├─ runner.py                 # 子进程、Job Object、日志、进度、显存
│  ├─ jobs.py                   # 队列、持久化、恢复
│  ├─ serve_manager.py          # tela serve 生命周期
│  ├─ library.py                # 索引、缩略图、元数据
│  ├─ media.py                  # ffprobe、Range、缩略图
│  ├─ events.py                 # 事件总线 + SSE
│  ├─ db.py                     # SQLite 迁移与访问
│  ├─ api/                      # FastAPI 路由
│  │  ├─ system.py  engine.py  models.py  jobs.py
│  │  ├─ library.py  serve.py  tools.py  fs.py  settings.py
│  └─ util/                     # 子进程、哈希、DPAPI、通知
├─ web/                         # 前端
│  ├─ src/
│  │  ├─ app/                   # 路由、外壳、Providers
│  │  ├─ pages/                 # 7 个页面
│  │  ├─ components/            # 通用组件（见 §7.3）
│  │  ├─ features/              # generate / queue / library / assets / serve / settings
│  │  ├─ lib/                   # api client、sse、format、spec 类型
│  │  ├─ styles/                # tokens.css、globals.css
│  │  └─ i18n/                  # zh-CN、en-US
│  ├─ vite.config.ts
│  └─ package.json
├─ resources/
│  ├─ models/manifest.json      # 模型清单（仓库、文件、大小、SHA256、适用架构）
│  ├─ capabilities/flags.json   # GUI 认识的 flag 与版本区间
│  ├─ presets/                  # 推荐配方（角色替换、16MP、长视频…）
│  ├─ prompts/                  # 六段式骨架、官方示例
│  └─ icons/                    # 应用图标（ico/png）
├─ installer/                   # NSIS 脚本、语言文件、图片
├─ build.ps1                    # 构建流水线
├─ tests/                       # pytest + fixtures/fake_tela.py
├─ docs/                        # 设计、构建、排障
├─ features.md
└─ design.md
```

### 5.2 安装后目录

```
%LOCALAPPDATA%\TelaStudio\
├─ TelaDesktop.exe
├─ _internal\                         # PyInstaller onedir
├─ engines\
│  ├─ tela\
│  │  ├─ state.json                   # active / backup / installed / lastCheck
│  │  ├─ versions\0.4.34\             # tela.exe + 同包文件
│  │  ├─ versions\0.4.33\
│  │  ├─ .staging\                    # 解压中的临时目录（启动时清理）
│  │  └─ .downloads\                  # zip 与 .part
│  └─ ffmpeg\                         # ffmpeg.exe, ffprobe.exe, LICENSE
├─ config\
│  ├─ settings.json                   # 用户设置（无明文密钥）
│  ├─ secrets.dat                      # DPAPI 加密的 token
│  ├─ capabilities\<ver>.json         # 能力探测缓存
│  └─ instance.json                   # 运行中实例：端口 + 短期令牌
├─ jobs\<job-id>\
│  ├─ job.json                        # 规格 + argv + 环境快照
│  ├─ run.log
│  ├─ prompt.txt
│  └─ assets\                          # 遮罩副本、分窗提示词等
├─ library\
│  ├─ library.db                      # SQLite（jobs / artifacts / recipes / downloads）
│  └─ thumbs\<sha1>.webp
├─ logs\
│  ├─ app-2026-12-06.log
│  └─ crash-*.log
└─ webview\                            # WebView2 用户数据目录
```

**外部目录（共享，不随卸载删除）**

```
%USERPROFILE%\.tela\models\            # TELA_MODELS（可改）
├─ diffusion_models\  text_encoders\  vae\  loras\  refmods\
%USERPROFILE%\tela-output\             # TELA_OUTPUT_DIR（可改）
%USERPROFILE%\.cache\h3\               # TELA_CACHE（可改）
```

**卸载策略**：只删应用目录中的 `TelaDesktop.exe`、`_internal`、`engines`、`webview`；询问是否保留 `config / jobs / library / logs`；模型、输出、缓存永不删除。

---

## 6. 后端设计

### 6.1 启动器与单实例

**入口参数**

| 参数 | 用途 |
|---|---|
| 无 | 正常启动 |
| `--browser` | 不创建 WebView2 窗口，启动后端并用 Edge `--app` 打开（兜底/调试） |
| `--dev` | 打开 DevTools、放宽 CORS 到 `http://localhost:5173`、不启用单实例 |
| `--engine <ver>` | 本次会话临时指定引擎版本（排障用） |
| `--reset-window` | 重置窗口尺寸与位置 |

**单实例**

1. 使用命名互斥量（`Global\TelaStudio-<用户SID哈希>`）判断是否已有实例。
2. 已存在 → 读 `config/instance.json`（含端口、`focusToken`、PID）→ `POST /api/window/focus`；失败则提示"已有实例正在运行"。
3. 文件权限：`instance.json` 仅当前用户可读；`focusToken` 每次启动轮换，5 分钟过期。
4. 正常退出时删除 `instance.json`；启动时发现 PID 不存在则视为陈旧文件并清理。

**关闭流程**

```
窗口 closing 事件
  ├─ 有运行中任务 → 模态确认：取消并退出 / 最小化继续 / 返回
  ├─ 停止 serve 子进程（3s 优雅 → 强杀）
  ├─ 取消下载任务（保留 .part 以便续传）
  ├─ 落盘草稿与队列状态 → 关闭 SSE → 停止 uvicorn → 释放互斥量
  └─ 超时 8s 强制退出，并写 crash 标记供下次诊断
```

### 6.2 本地 API

**通用约定**

- 基址：`http://127.0.0.1:<随机端口>`
- 认证：首次加载页面时服务端下发 `HttpOnly; SameSite=Strict` 会话 Cookie；所有变更请求（POST/PUT/DELETE）必须携带 `X-Tela-Client: studio`，服务端校验 `Origin`。
- 错误格式：

```json
{ "error": { "code": "ENGINE_NOT_FOUND", "message": "未找到 tela 引擎", "detail": "...", "actions": [{"label":"打开设置","route":"/settings/engine"}] } }
```

- 长操作一律"立即返回 + 事件推送"，不在 HTTP 请求里等待渲染完成。

**端点表**

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/bootstrap` | 首屏聚合：应用版本、硬件摘要、引擎状态、设置、任务计数、未完成项 |
| GET | `/api/system/hardware?refresh=1` | GPU、显存、驱动、CUDA 上限、sm 架构、主机内存 |
| GET | `/api/system/doctor?refresh=1` | 解析 `tela doctor --json`，返回结构化结果与问题项 |
| GET | `/api/system/ports?port=8765` | 端口占用检测（serve 用） |
| POST | `/api/system/diagnostics` | 生成诊断 zip，返回路径 |
| GET | `/api/engine` | 当前版本、备份版本、安装列表、最近检查时间 |
| POST | `/api/engine/check` | 请求 GitHub Releases（带 ETag 缓存），返回最新版与 release notes |
| POST | `/api/engine/install` | `{version}` 或 `{zipPath}`；异步，进度走 SSE |
| POST | `/api/engine/activate` | `{version}`；原子切换，成功后可回滚 |
| POST | `/api/engine/rollback` | 切回备份版本 |
| POST | `/api/engine/verify` | 重算哈希/试运行 `--version` |
| DELETE | `/api/engine/versions/{ver}` | 删除非活动、非备份版本（备份需先替换） |
| GET | `/api/engine/capabilities?version=` | 解析后的 flag 能力表 |
| GET | `/api/models` | 已安装模型（角色、精度、大小、来源根、状态） |
| POST | `/api/models/scan` | 重新扫描模型根 |
| GET | `/api/models/missing?mode=&pack=` | 当前模式/推荐包缺失文件与磁盘空间校验 |
| POST | `/api/models/reveal` | 打开模型所在目录 |
| GET | `/api/packs` | 推荐包定义与体积 |
| GET | `/api/downloads` | 下载队列 |
| POST | `/api/downloads` | `{items:[{modelId}]}` 入队 |
| POST | `/api/downloads/{id}/pause` · `/resume` · `/cancel` | 下载控制 |
| POST | `/api/validate` | `{spec}` → issues[]（权威校验） |
| POST | `/api/jobs` | 创建任务并入队 |
| GET | `/api/jobs?status=&limit=&cursor=` | 任务列表 |
| GET | `/api/jobs/{id}` | 任务详情（spec、argv、状态、指标） |
| POST | `/api/jobs/{id}/cancel` | 取消（进程树） |
| POST | `/api/jobs/{id}/retry` | 以同一 spec 新建任务 |
| DELETE | `/api/jobs/{id}` | 删除记录（可选删产物） |
| GET | `/api/events` | SSE：日志、进度、下载、引擎、serve、队列 |
| GET | `/api/library?query=&kind=&cursor=` | 作品列表 |
| GET | `/api/library/{id}` | 作品详情（含 job 关联） |
| POST | `/api/library/{id}/reveal` | 资源管理器定位 |
| POST | `/api/library/{id}/delete` | 删除到回收站（二次确认在前端） |
| POST | `/api/library/reindex` | 重建索引 |
| GET | `/api/thumb/{artifactId}` | 缩略图（webp，带缓存头） |
| GET | `/api/files?scope=&path=` | 媒体文件（支持 Range；仅允许配置根内） |
| POST | `/api/fs/pick` | 调原生文件/目录选择框（`kind` = file / dir / save） |
| POST | `/api/fs/probe` | 路径存在性、大小、可写、媒体信息（ffprobe） |
| GET | `/api/recipes` · POST/PUT/DELETE | 配方 CRUD |
| POST | `/api/refmod` | 创建 RefMod（复用 JobRunner，type=refmod） |
| POST | `/api/quantize` | 量化任务（type=quantize） |
| GET | `/api/serve` | 状态、PID、端口、健康、队列 |
| POST | `/api/serve/start` · `/stop` · `/free` | 服务控制 |
| GET | `/api/settings` · PUT | 读写设置 |
| POST | `/api/window/focus` | 单实例唤起（需令牌） |
| GET | `/api/health` | 后端自身健康（供启动探测） |

### 6.3 事件总线与 SSE 协议

**事件类型（`event:` 字段）**

| 事件 | 载荷要点 | 频率控制 |
|---|---|---|
| `job.queued` | jobId、队列位置 | 立即 |
| `job.started` | jobId、pid、argv | 立即 |
| `job.progress` | jobId、phase、step、total、pct、fps、etaS、window | ≤ 5 次/秒，合并 |
| `job.log` | jobId、seq、stream、line、level、ts | 批量 100ms 或 64 行 |
| `job.finished` | jobId、status、durationS、peakVramMB、artifacts | 立即 |
| `job.cancelled` | jobId、reason | 立即 |
| `download.progress` | id、modelId、bytes、total、speed、eta | ≤ 2 次/秒 |
| `download.state` | id、state、error | 立即 |
| `engine.state` | phase、version、pct、message | 按阶段 |
| `serve.state` | state、pid、port、health | 1 次/秒 |
| `queue.state` | running、pending | 变化时 |
| `notice` | level、title、body、action | 立即 |

**SSE 细节**

- 心跳：每 15s 发送注释行 `: ping`，防止空闲断连。
- 重连：浏览器 `EventSource` 自动重连；服务端保留每个任务的**日志环形缓冲 5000 行**与全局事件 200 条，按 `Last-Event-ID` 补发。
- 顺序：`id:` 使用全局单调递增序号（数据库自增），跨任务可比较。
- 背压：单连接缓冲超过 2 MB 时丢弃 `job.log` 的 debug 级行并发送 `notice`（"日志过快，已抽样"），`run.log` 文件始终完整。

### 6.4 引擎管理（核心）

#### 6.4.1 目录与状态

```
engines/tela/
├─ state.json
├─ versions/
│  ├─ 0.4.34/
│  │  ├─ tela.exe
│  │  ├─ tela_w4a4-windows-x86_64.dll
│  │  └─ ...
│  └─ 0.4.33/            # 备份（最多一个）
├─ .staging/<ver>-<rand>/
└─ .downloads/<ver>.zip  <ver>.zip.part
```

```json
{
  "schema": 1,
  "channel": "stable",
  "active": "0.4.34",
  "backup": "0.4.33",
  "installed": [
    { "version": "0.4.34", "slot": "active", "source": "bundled",
      "installedAt": "2026-12-06T10:00:00Z", "sha256": "…", "sizeBytes": 0,
      "verifiedAt": "2026-12-06T10:00:05Z" },
    { "version": "0.4.33", "slot": "backup", "source": "github",
      "installedAt": "2026-12-05T09:00:00Z", "sha256": "…", "sizeBytes": 0 }
  ],
  "lastCheck": { "at": "2026-12-06T09:00:00Z", "etag": "W/\"abc\"", "latest": "0.4.34" }
}
```

**不变量**

1. `versions/` 下最多两个目录：`active` 与 `backup`。
2. `backup` 可以为空（首次安装）。
3. `active` 必须存在且通过校验，否则应用进入"引擎不可用"状态并引导修复。
4. `state.json` 写入必须原子（临时文件 + `os.replace`）。

#### 6.4.2 内置最新版的打包方式

- 构建时 `build.ps1` 获取最新稳定 release（或读取本地缓存 `payload/engines/`），校验 `SHA256SUMS.txt`，解压到 `payload/engines/tela/versions/<ver>/`。
- NSIS 将整个目录安装到 `$INSTDIR\engines\tela\versions\<ver>\`，并写入初始 `state.json`（`active=<ver>`、`backup=null`）。
- **首次启动不做任何下载**，离线可用（模型除外）。

#### 6.4.3 检查更新

1. 请求 `GET https://api.github.com/repos/sfumato-ai/tela/releases/latest`（可代理），携带 `If-None-Match`。
2. 过滤：仅 stable（`prerelease=false`、`draft=false`）；需要资产 `tela-windows-x86_64.zip` 与 `SHA256SUMS.txt`。
3. 版本比较使用 semver；`latest == active` → "已是最新"；`latest < active` → 标记"当前为较新版本"。
4. 结果缓存 12 小时；用户手动点击"检查更新"可强制刷新。
5. 展示 release notes（Markdown 渲染前做 HTML 消毒），并标注包大小与预计下载时间。

#### 6.4.4 安装与原子切换（关键算法）

```
install(versionOrZip):
  0. 前置检查
     ├─ 无运行中 job、无 serve（否则阻断并说明）
     ├─ 磁盘可用 ≥ zip 大小 + 解压预估 + 现有备份大小
     └─ 版本号合法、未安装
  1. 获取 zip
     ├─ 在线：断点续传下载到 .downloads/<ver>.zip，支持暂停/取消
     └─ 离线：用户选择本地 zip，复制到 .downloads/
  2. 完整性
     ├─ 优先 GitHub asset.digest（sha256:…）；否则解析 SHA256SUMS.txt
     ├─ 流式计算 SHA256 比对；不匹配 → 删除 .part 并报错（可重试）
     └─ 校验 zip 条目：拒绝绝对路径、`..`、符号链接、超长路径
  3. 解压到 .staging/<ver>-<rand>/
     ├─ 逐条写入并统计大小；总量超阈值（1.5 GB）中止
     └─ 结束后递归校验 tela.exe 存在
  4. 冒烟测试（staging 内）
     ├─ `tela.exe --version` → 输出必须包含目标版本
     ├─ `tela.exe --help` → 退出码 0，记录到能力表
     └─ 可选 `tela.exe doctor --json`（超时 60s，失败仅警告不阻断）
  5. 落位
     ├─ 将 staging 重命名为 versions/<ver>（同盘 rename，原子）
     └─ 若重命名失败（杀软占用）→ 重试 3 次，间隔 300ms，仍失败则保留 staging 并报错
  6. 切换（activate）
     ├─ 若 state.active 存在：删除旧 backup 目录 → 将旧 active 重命名为 backup 槽
     ├─ 写入 state.json.tmp（active=ver, backup=旧 active）→ os.replace
     └─ 失败回滚：恢复目录名与 state.json（记录在事务日志）
  7. 清理
     ├─ 删除 zip（除非设置"保留下载包"）
     └─ 刷新能力表与前端状态
```

**关键点**

- **切换只改指针**，不复制大文件，因此毫秒级完成。
- 目录重命名要求目标路径不存在；备份槽必须先删除再替换（先删后移，失败窗口由事务日志兜底）。
- 任何阶段失败都不得破坏当前可用版本。
- 全程事件：`engine.state {phase: download|verify|extract|smoke|activate, pct, message}`。

#### 6.4.5 回滚

- `rollback()`：若 `backup` 为空 → 按钮禁用并说明原因。
- 语义：**当前版本与备份版本互换**（active ↔ backup），因此回滚后仍可"再切回去"，且始终只有一个备份。
- 回滚前同样要求无运行任务与 serve；回滚后弹窗提示"已切换到 0.4.33，可再次回滚"。
- `job.json` 记录创建时的引擎版本；重跑时若 active 版本不同：
  - 默认警告"该任务由 0.4.33 创建，当前为 0.4.34，是否继续？"
  - 提供"切回 0.4.33 再跑"快捷操作。

#### 6.4.6 磁盘与保留策略

| 项 | 估算 | 说明 |
|---|---|---|
| tela zip | ≈ 595 MB | 上游压缩包 |
| tela 解压后 | ≈ 0.8–1.5 GB | 以实测为准 |
| 双版本占用 | ≈ 1.6–3.0 GB | active + backup |
| ffmpeg 内置 | ≈ 80 MB | LGPL 构建 |
| 应用本体 | ≈ 80–120 MB | Python + 前端 + 依赖 |

- 设置页显示"引擎占用 / 可用空间"，低于 3 GB 时更新前警告。
- 提供"清理备份"操作（等价于关闭回滚能力），需二次确认。
- 下载缓存（`.downloads`）默认安装后删除；可在设置中保留以便离线重装。

#### 6.4.7 能力探测与 flag 门控

- 仓库内置 `resources/capabilities/flags.json`，描述 GUI 支持的每个 flag：`name`、`takesValue`、`valueType`、`enum`、`since`、`until`、`group`、`labelZh`。
- 运行时将 `tela --help` / `tela render --help` 解析为 `flagsPresent` 集合，缓存到 `config/capabilities/<ver>.json`。
- 取值：`effective = 内置定义 ∩ flagsPresent`。
- UI 行为：
  - 不存在的 flag → 控件隐藏（专家模式中显示为"当前引擎不支持"）。
  - 新增但 GUI 未定义的 flag → 专家模式可输入，普通模式不显示。
  - 版本低于 `since` → 控件灰显 + 提示"需要 ≥ x.y.z"。
- 解析失败（帮助格式变化）→ 采用保守策略：只启用基线版本已确认的 flag，并提示"引擎能力探测失败，部分功能可能不可用"。

### 6.5 模型管理

#### 6.5.1 清单结构（`resources/models/manifest.json`）

```json
{
  "schema": 1,
  "models": [
    {
      "id": "dit-minimax-h3-int4",
      "role": "diffusion_model",
      "label": "MiniMax-H3 DiT INT4",
      "repo": "sfumato-ai/MiniMax-H3-INT4",
      "revision": "main",
      "file": "minimax_h3_int4.safetensors",
      "dir": "diffusion_models",
      "sizeBytes": 12680000000,
      "sha256": "…",
      "arch": ["sm_86", "sm_89", "sm_120", "sm_121"],
      "quantHint": { "dit": "w4a8" },
      "packs": ["minimal", "standard"],
      "license": "…",
      "homepage": "https://huggingface.co/sfumato-ai/MiniMax-H3-INT4"
    }
  ],
  "packs": {
    "minimal": { "label": "极简包", "modelIds": ["…"], "approxBytes": 30000000000 }
  }
}
```

- 清单随应用更新（可独立于引擎），也可从远端拉取（签名校验，失败则回退内置）。
- 体积以清单为准；UI 显示"约 XX GB"，下载前用实际 `Content-Length` 校正。

#### 6.5.2 扫描与状态

- 扫描 `TELA_MODELS` 主根，外加用户显式配置的一个只读 ComfyUI 目录（`paths.comfyui`；自动探测只提供建议值，不自动并入）。引擎不读 `COMFYUI_MODELS`，这个环境变量对扫描没有作用。
- 角色子目录：`diffusion_models` / `text_encoders` / `vae` / `loras` / `refmods`。
- 状态判定：
  - `complete`：文件存在且大小匹配（默认）；开启严格模式时校验 SHA256。
  - `partial`：存在 `.part` / `.incomplete` 或大小不符。
  - `unknown`：清单外文件（仍可被选择，标记"未收录"）。
- 每个模型显示：名称、精度、大小、来源根（`root` + `isPrimary`：主根 / 只读外部目录）、适用架构、被哪些配方引用。
- 同名多根冲突：主根优先（`isPrimary`），外部同名文件标记为"外部目录"。
- **可解析性**：引擎对 `--checkpoint` / `--lora` / `--image-vae` 接受绝对路径，但对相对值只在 `<模型根>/<角色目录>/` 下查一层、不递归、不跨根。因此外部目录与嵌套子目录里的文件必须以绝对路径传给引擎（下拉里直接给绝对路径），校验侧对应 `V22_MODEL_UNRESOLVABLE`。
- **文本编码器与视频 VAE 不可跨根**：引擎按固定文件名从主根读取，外部目录里的同名文件不会被使用；校验侧对应 `V22_MODEL_ROOT_SCOPE`。主根里有该角色但文件名不是引擎要的固定文件名时，用 `tela doctor` 的 `models`（camelCase）判定为 `V22_MODEL_NAME_MISMATCH`。

#### 6.5.3 下载器

| 能力 | 设计 |
|---|---|
| 协议 | HTTPS，`Range: bytes=` 断点续传；每文件 4 连接（可配 1–8） |
| 地址 | `https://huggingface.co/{repo}/resolve/{rev}/{file}?download=true`；镜像通过 `HF_ENDPOINT` 替换主机 |
| 校验 | 先大小，后 SHA256（LFS oid 可直接作为期望值）；流式计算，不额外占磁盘 |
| 断点 | `.part` + `.part.json`（URL、ETag、已完成区间、时间戳） |
| 恢复 | 启动时扫描 `.part.json`，对 ETag/大小变化的任务重置并提示 |
| 并发 | 全局 2 个文件并发；每文件 4 连接；可暂停/恢复/取消 |
| 限速 | 可选（默认不限），令牌桶实现 |
| 代理 | 读取设置中的代理，仅注入下载器与 tela 子进程 |
| 失败 | 指数退避重试 3 次；403 提示 token；404 提示镜像或版本变更 |
| 落盘 | 下载到目标目录内 `.part`，完成后 `os.replace`；避免跨盘复制 |

#### 6.5.4 缺失检测与推荐包

- 输入：当前 spec（模式 + 精度 + LoRA + 首尾帧/图像 VAE 等）。
- 解析所需文件：DiT、文本编码器、视频 VAE、图像 VAE（`--frames 1`）、LoRA、RefMod。
- 输出：缺失列表（含目标路径、大小、许可链接）、总下载量、磁盘余量判断。
- 推荐包按 GPU 自动选择（见 features.md §8）：
  - 6–12 GB → 极简包（INT4 + 文本 INT4）
  - 16–24 GB → 标准包
  - 48 GB+ / Blackwell → NVFP4 包
- 用户可切换；切换时展示体积差与预计首次出片时间。

### 6.6 规格模型与命令构建

#### 6.6.1 Spec 结构（权威定义）

```ts
type RefSlot = {
  id: string;                 // 稳定 id，用于 UI 排序与 diff
  kind: "image" | "video" | "audio";
  path: string;
  sizeExpr?: string;          // "0.92mp" | "512x512" | "0.28mp"
  pinnedIndex?: number;       // 来自 --pins 的顺序映射（UI 只读展示）
};

type Spec = {
  specVersion: 1;
  mode:
    | "ref2va-swap" | "ref2va-multi" | "i2v" | "t2v"
    | "fl2va-keyframes" | "image-16mp" | "image-4-8mp"
    | "pih3-fast" | "viggle-remake" | "long-video"
    | "storyboard" | "inpaint" | "refmod" | "quantize";

  engine: { version?: string };            // 空 = active
  model: {
    checkpoint?: string;
    preset?: string;
    loras: { path: string; strength?: number; mode?: "fold" | "branch" | "ref" | "none" }[];
    dwdAdapter?: string;
    imageVae?: "auto" | "off" | string;
  };

  refs: RefSlot[];
  firstFrame?: string;
  lastFrame?: string;
  refmods: { ref: string; strength?: number; copies?: number }[];

  prompt: { text: string; negative?: string; fileMode: true };
  output: {
    dir?: string; name?: string;
    size?: string; width?: number; height?: number;
    frames?: number; seed: number;
    crf?: number; pixFmt?: "yuv420p" | "yuv444p";
  };

  sampling: {
    sampler?: "lcm" | "euler" | "piflow";
    steps?: number; cfg?: number; shift?: string; knots?: string;
  };

  quant: Partial<Record<
    "dit" | "attn" | "attn-dense" | "attn-sparse" |
    "vae-video-enc" | "vae-video-dec" | "text",
    string
  >>;

  accel: {
    spark?: "on" | "off";
    sparkTopk?: number; sparkWarmup?: number; sparkMinRows?: number;
    stepCache?: "off" | "reuse" | "tea" | "taylor"; stepCacheThresh?: number;
    cudaGraph?: "off" | "on" | "auto";
    refCache?: string; refTokens?: string; refMask?: string; refVlmDrop?: "on" | "off";
    qkvChunk?: string; preloadCodecs?: boolean; encodeCache?: string;
  };

  memory: {
    vramBudget?: string;                      // auto | 6gb | 8gb | ...
    windowFrames?: number; windowOverlap?: number;
    windowBlend?: string; windowRope?: "local" | "global";
  };

  audio: { mode: "forced" | "generate" | "none" | "file"; path?: string };

  inpaint?: {
    canvas?: string; mask?: string;
    invert?: boolean; grow?: number; feather?: number;
    denoise?: number; diffDiffusion?: "auto" | "on" | "off"; facefix?: boolean;
  };

  storyboard?: {
    source: "inline" | "file";
    filePath?: string;
    shots: Shot[];
  };

  refmod?: {
    refs: RefSlot[]; size?: string; concept?: string;
    description?: string; retention?: string;
    mask?: string; maxSeconds?: number; frames?: number;
    dtype?: string; outName: string;
  };

  quantize?: {
    input: string; format: "int4" | "nvfp4";
    actScales?: string; hessians?: string;
    hadamard?: "none" | "16"; lora?: string; out: string;
  };

  advanced: { extraArgs?: string[] };          // 专家模式
};
```

#### 6.6.2 构建规则

- 输入：`Spec` + 引擎能力表 + 模型解析结果。
- 输出：`argv: string[]`（**绝不拼 shell 字符串**）。
- 规则：
  - 固定顺序：`render` → 模型 → 输入（refs / frames / canvas / shots）→ 提示词 → 采样 → 精度/加速 → 内存 → 输出 → 高级。
  - 路径保留原始值，不做引号处理；由 `subprocess` 负责。
  - `prompt` 与 `prompt-neg` 总以 `@<jobDir>/prompt.txt` 传入，避免换行、引号、`%` 转义问题；`prompt.txt` 使用 UTF-8 无 BOM。
  - `--lora` 的 `strength` 仅在非默认时输出；`mode` 缺省时按 checkpoint 精度自动补（INT4/NVFP4 → `branch`）。
  - `frames` 合法性在 spec 层已吸附，builder 不再修正。
  - `mask` 修饰组合为 `<path>:invert:grow=8:feather=12`（顺序固定）。
  - `size` 与 `width/height` 互斥：有显式宽高时输出宽高。
  - `extraArgs` 仅在专家模式启用，且不能覆盖已生成的同名 flag（冲突在 UI 阻断）。
- **命令预览**：前端展示 `tela.exe` + 参数的可视化转义版本（每行一个参数，长路径可折行），并提供复制、导出 `.ps1` / `.bat`。

#### 6.6.3 示例（Ref2VA 角色替换）

```json
{
  "specVersion": 1,
  "mode": "ref2va-swap",
  "model": {
    "checkpoint": "minimax_h3_ref2va_int4.safetensors",
    "loras": [{ "path": "h3_swap_int4.safetensors", "strength": 0.9, "mode": "branch" }]
  },
  "refs": [
    { "id": "r1", "kind": "image", "path": "D:/assets/dama.png", "sizeExpr": "0.92mp" },
    { "id": "r2", "kind": "video", "path": "D:/assets/crush.mp4", "sizeExpr": "0.28mp" },
    { "id": "r3", "kind": "audio", "path": "D:/assets/crush.wav" }
  ],
  "prompt": { "text": "subject_definitions: …\nsummary: …", "fileMode": true },
  "sampling": { "sampler": "lcm", "steps": 6, "cfg": 1.0, "shift": "12/3" },
  "output": { "dir": "D:/out", "size": "0.92mp", "frames": 73, "seed": 42 },
  "audio": { "mode": "forced" },
  "quant": { "dit": "w4a8" }
}
```

### 6.7 校验规则引擎

#### 6.7.1 双端共享

- 规则以 JSON 定义（`resources/validation/rules.json`）描述元数据，复杂逻辑用同名 TypeScript/Python 函数实现，**规则编号与 features.md §6 一一对应**。
- 前端校验用于即时反馈（不阻塞输入）；后端在 `/api/jobs` 前做权威校验，命中阻断即拒绝入队。
- 同一 spec 在两端应产生相同 issue 集合；CI 用共享样例做一致性测试。

#### 6.7.2 Issue 结构

```ts
type Issue = {
  code: string;                 // "V03_FRAMES_GRID"
  ruleId: number;               // features.md §6 的编号
  level: "block" | "warn" | "info";
  field?: string;               // "output.frames" / "refs.2.kind" / "inpaint.mask"
  message: string;              // 一句话说明现象
  hint?: string;                // 为什么
  fix?: {
    kind: "set" | "clear" | "download" | "openSettings" | "switchMode";
    label: string;
    value?: unknown;
    route?: string;
  };
};
```

**字段定位约定**：`field` 是 spec 的点路径；DOM 元素 id 为 `f:<field>`（数组用 `f.refs.2`）。点击问题 → `document.getElementById()` → `scrollIntoView({block:'center'})` → `focus()` → 高亮 1.2s。

#### 6.7.3 分级与展示

| 级别 | 底部校验条 | 生成按钮 | 处理 |
|---|---|---|---|
| block | 红色计数 | 禁用（tooltip 说明） | 必须修复 |
| warn | 黄色计数 | 可用 | 确认弹窗可继续（可勾选"本次不再提醒"） |
| info | 灰色计数 | 可用 | 仅提示 |

**多错误**：底部展开为列表（按字段顺序），顶部提供"第一个问题"跳转；表单内联显示红色边框 + 字段下方文案。

**自动修复**：对可确定的规则（帧数吸附、32 倍数取整、LoRA 补 `branch`、cfg≤1 清空负面提示词）提供"修复"按钮；修复后重新校验并聚焦。

### 6.8 任务运行器

#### 6.8.1 队列与调度

- 全局单 GPU 锁：同一时刻最多 1 个 `render` / `refmod` / `quantize` 任务。
- `serve` 运行时：新建本地渲染任务 → 警告"serve 正在占用显存"，提供"停止 serve 并继续 / 改为调用 API / 取消"。
- 队列状态机：

```
queued → running → succeeded
                 ├→ failed
                 └→ cancelled
queued → cancelled
running → interrupted（应用崩溃/被杀，重启后标记）
```

- 重启恢复：`running` 状态且无对应存活 PID → 标记 `interrupted`，不自动重跑；UI 提供"重跑"。
- 幂等：任务 id 为 UUID；重复提交同一 `clientRequestId` 返回原任务。

#### 6.8.2 子进程启动

```python
argv = [tela_exe, *built_args]
env = os.environ.copy()
env.update(selected_env)          # TELA_*, HF_*, 代理；仅注入子进程
env["NO_COLOR"] = "1"             # 日志去 ANSI，保留纯文本
proc = subprocess.Popen(
    argv,
    cwd=job_dir,
    env=env,
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    creationflags=CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP,
    bufsize=0,
)
assign_to_job_object(proc)        # 失败仅告警，降级为 taskkill
```

- 不传 `--preview off`：非 TTY 下 `auto` 自然关闭 HUD；显式关闭可能与未来版本行为冲突。
- 输出按字节读取 → `utf-8` 解码（`errors="replace"`）→ 去 ANSI → 按 `\r` / `\n` 切行（支持进度行回车刷新）。
- 日志同时写 `run.log`（带时间戳与 stream 标记）与环形缓冲。

#### 6.8.3 取消与进程树

1. `TerminateJobObject(job)` → 覆盖 tela 及其 ffmpeg 子进程。
2. 等待 3s；未退出 → `taskkill /PID <pid> /T /F`。
3. 再等 2s；仍未退出 → 报告"取消失败"并保留 PID 供手动处理。
4. 清理：删除 `jobDir/tmp`；若产物存在但无完成标记 → 重命名为 `.partial.mp4`，不进入作品库。
5. 显存释放检查：读取 nvidia-smi，若 10s 内未回落则提示"显存可能未释放，可重启 serve 或应用"。

#### 6.8.4 进度解析

| 来源 | 解析方式 | 展示 |
|---|---|---|
| `tela serve` | `GET /v1/videos/{id}` 的 `progress`（0–100） | 确定进度条 |
| `tela render` 日志 | 版本化正则配置 `resources/progress/<ver>.json`：step、window、decode 等 | 有匹配 → 阶段 + 百分比；无匹配 → 不确定进度条 + 已用时长 + 最近活动时间 |
| 文件增长 | 监控输出文件大小 | 仅作为"仍在写入"的辅助信号，不换算百分比 |

**原则：不伪造百分比。** 无法解析时明确显示"进行中（无结构化进度）"。

`progress/<ver>.json` 示例：

```json
{
  "patterns": [
    { "re": "\\[step\\s+(\\d+)/(\\d+)\\]", "phase": "denoise", "step": 1, "total": 2 },
    { "re": "window\\s+(\\d+)/(\\d+)", "phase": "window", "step": 1, "total": 2 },
    { "re": "(\\d+(?:\\.\\d+)?)\\s*(?:it/s|s/it)", "phase": "denoise", "rate": 1 }
  ],
  "phases": ["load", "encode", "denoise", "decode", "mux"]
}
```

#### 6.8.5 资源采样

- 每 1s 执行 `nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu,temperature.gpu,power.draw --format=csv,noheader,nounits --id=<idx>`。
- 采样序列存入任务指标（SQLite），完成后在详情页绘制 uPlot 折线；保留峰值。
- 采样失败（驱动异常）→ 降级为仅显示"不可用"，不阻塞任务。

#### 6.8.6 失败诊断映射

| 特征 | 诊断 | 建议动作 |
|---|---|---|
| `out of memory` / `cudaErrorMemoryAllocation` | 显存不足 | 降低分辨率/帧数、切 6–12 GB 档、开 spark、减窗口 |
| `no such file` + `diffusion_models` | 模型缺失 | 打开缺失模型下载 |
| `no kernel image is available` | 架构不支持 | 检查 GPU 与量化组合 |
| `CUDA driver version is insufficient` | 驱动过旧 | 打开 NVIDIA 驱动下载页 |
| `ffmpeg` / `ffprobe` not found | 编码器缺失 | 内置 ffmpeg 修复 |
| `safetensors` / `header` / `checksum` | 权重损坏 | 重新校验/下载 |
| `invalid value` / `unknown argument` | 参数不被当前引擎支持 | 打开能力表与命令预览 |
| `Access is denied` / `PermissionError` | 路径权限 | 换输出目录/以当前用户目录输出 |
| `No space left` | 磁盘满 | 清理缓存/换盘 |
| 退出码非 0 且无匹配 | 未知错误 | 展示原始末尾 50 行 + 导出诊断包 |

### 6.9 服务管理器（`tela serve`）

- 启动参数：`serve --listen 127.0.0.1:<port>` + checkpoint/quant/LoRA/`--preload-codecs` + CRF/pix-fmt。
- 启动流程：端口检测 → 拉取日志 → 轮询 `GET /health`（500ms 间隔，最长 120s）→ `ready`。
- 状态：`stopped` / `starting` / `ready` / `degraded` / `stopping` / `failed`。
- 面板展示：PID、端口、运行时长、VRAM、模型、`/health` 原始字段（折叠）、最近日志。
- 释放显存：`POST /free`，展示回收前后数值。
- 与本地渲染互斥：serve 运行时，工作台的"开始生成"变为提示入口；选择"停止 serve 并继续"会先优雅停止再入队。
- 局域网监听：需在设置中显式开启并二次确认，提示安全风险；默认仅 127.0.0.1。
- 退出应用：先 `POST /free` 再终止进程（3s 优雅 → 强杀）。

### 6.10 媒体与文件服务

- `/api/files` 仅允许 `TELA_OUTPUT_DIR`、`TELA_MODELS`、任务 `assets`、用户显式选择的只读目录。
  - 解析 `realpath` 后必须位于允许根内；拒绝 `..`、符号链接逃逸、Windows 设备路径（`\\?\`、`\\.\`）。
- 支持 `Range`（206），用于视频拖动；响应头包含 `Accept-Ranges`、`Content-Range`、`Cache-Control: private, max-age=3600`。
- 缩略图：
  - 图片：Pillow 生成 320px webp（质量 78）。
  - 视频：ffmpeg 取 `min(1s, duration*0.1)` 帧 → webp；失败时用首帧或占位图。
  - 缓存键：`sha1(path + mtime + size)`；清理策略 LRU 500 MB。
- ffprobe 结果缓存 24h，用于分辨率、时长、帧率、音轨信息。

### 6.11 数据模型（SQLite）

```sql
-- 任务
CREATE TABLE jobs (
  id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  started_at TEXT, finished_at TEXT,
  type TEXT NOT NULL,              -- render | refmod | quantize
  mode TEXT,
  status TEXT NOT NULL,            -- queued|running|succeeded|failed|cancelled|interrupted
  engine_version TEXT,
  spec_json TEXT NOT NULL,
  argv_json TEXT NOT NULL,
  output_path TEXT,
  seed INTEGER,
  duration_s REAL, peak_vram_mb INTEGER,
  error_code TEXT, error_excerpt TEXT,
  client_request_id TEXT UNIQUE
);
CREATE INDEX jobs_status_time ON jobs(status, created_at DESC);

-- 产物
CREATE TABLE artifacts (
  id TEXT PRIMARY KEY,
  job_id TEXT REFERENCES jobs(id) ON DELETE SET NULL,
  path TEXT NOT NULL UNIQUE,
  kind TEXT NOT NULL,              -- video | image
  width INTEGER, height INTEGER, frames INTEGER,
  duration_s REAL, size_bytes INTEGER,
  created_at TEXT NOT NULL,
  seed INTEGER, prompt TEXT,
  model TEXT, mode TEXT,
  thumb_path TEXT,
  favorite INTEGER DEFAULT 0
);
CREATE INDEX artifacts_time ON artifacts(created_at DESC);
CREATE INDEX artifacts_kind ON artifacts(kind);

-- 配方
CREATE TABLE recipes (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT,
  spec_json TEXT NOT NULL, created_at TEXT, updated_at TEXT
);

-- 下载
CREATE TABLE downloads (
  id TEXT PRIMARY KEY, model_id TEXT NOT NULL,
  url TEXT, target_path TEXT NOT NULL,
  total_bytes INTEGER, done_bytes INTEGER DEFAULT 0,
  state TEXT NOT NULL,             -- queued|running|paused|verifying|done|failed
  error TEXT, updated_at TEXT
);

-- 事件序号（SSE id）
CREATE TABLE event_seq (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, kind TEXT);

-- 搜索（FTS5 不可用时回退 LIKE）
CREATE VIRTUAL TABLE artifacts_fts USING fts5(
  prompt, model, mode, content='artifacts', content_rowid='rowid'
);
```

**迁移**：`PRAGMA user_version` 递增；每次启动在事务内执行迁移；失败则备份 db 并重建索引（提示用户）。

**搜索同步**：`artifacts_fts` 在 `artifacts` 插入/更新/删除时由应用层同步（或使用触发器）；若运行环境未编译 FTS5，自动降级为 `prompt LIKE ?` 并提示搜索能力受限。

**写入策略**：WAL + `synchronous=NORMAL`；批量写入合并（下载进度每 2s 一次）；日志不写库（只在文件与内存环形缓冲）。

### 6.12 设置与密钥

**settings.json（节选）**

```json
{
  "schema": 1,
  "paths": {
    "models": "", "comfyui": "", "cache": "", "output": "",
    "strictModelsRoot": false
  },
  "engine": { "channel": "stable", "autoCheck": true, "keepZip": false },
  "download": { "mirror": "huggingface", "connections": 4, "concurrency": 2, "limitMbps": 0 },
  "network": { "proxy": "", "noProxy": "127.0.0.1,localhost" },
  "ui": { "theme": "dark", "density": "compact", "language": "zh-CN", "reduceMotion": false },
  "run": { "defaultVramBudget": "auto", "blockSleep": true, "notify": true, "autoOpenResult": true },
  "advanced": { "devtools": false, "logLevel": "info" }
}
```

- 原子写：`settings.json.tmp` → `os.replace`；读取兼容 UTF-8 BOM。
- 密钥：`HF_TOKEN` 使用 Windows DPAPI（`CryptProtectData`，当前用户范围）存入 `secrets.dat`；永不写入日志、导出配置时脱敏。
- 配置导入/导出：导出为 JSON（不含密钥）；导入时校验 schema 并提示将覆盖项。
- 环境变量面板：展示"本次生效环境"（键值表），敏感值显示为 `••••`；仅注入子进程，不修改系统环境。

---

## 7. 前端设计

> 设计依据：ui-ux-pro-max 检索结果（Modern Dark 风格、密度 8/10、Dashboard 字体配对）+ 桌面工具的实际信息密度。所有决定均以"高密度 + 低干扰 + 可键盘操作"为优先。

### 7.1 应用外壳

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ 原生标题栏（深色，DWM immersive dark）                                        │
├──────────┬───────────────────────────────────────────────────────────────────┤
│          │ 顶部状态条 48px                                                  │
│  侧边栏   │  GPU 型号 · 显存 · 驱动 · 引擎版本 · 模型状态 · 通知 · 设置         │
│  208px    ├───────────────────────────────────────────────────────────────────┤
│          │                                                                   │
│  生成     │                        页面内容区                                 │
│  队列     │                                                                   │
│  作品库   │                                                                   │
│  资产     │                                                                   │
│  工具     │                                                                   │
│  服务     │                                                                   │
│  设置     │                                                                   │
│          │                                                                   │
│  ──────   │                                                                   │
│  磁盘/版本 │                                                                   │
├──────────┴───────────────────────────────────────────────────────────────────┤
│ 底部操作条 40px：校验摘要 · 命令预览 · 日志 · 取消 / 开始生成                  │
└──────────────────────────────────────────────────────────────────────────────┘
```

- **最小窗口** 1280×800；默认 1440×900；记住位置但校验落在可见屏幕内。
- 侧边栏可折叠为 56px 图标栏（tooltip + 快捷键）；折叠状态持久化。
- 页面切换使用 `createHashRouter`（WebView2 中无地址栏，hash 最稳，且保留深链）。
- **单一主操作**：底部右侧"开始生成"是唯一主按钮；其他页面同理（队列=暂停、服务=启动）。
- 底部操作条始终可见，校验与运行状态不随页面滚动消失。

### 7.2 设计系统

#### 7.2.1 色彩令牌

| 令牌 | 值 | 用途 | 对比度（实测） |
|---|---|---|---|
| `--bg` | `#0B0E14` | 应用底色 | — |
| `--bg-inset` | `#090C11` | 日志、编辑器、预览黑场 | — |
| `--surface-1` | `#11151D` | 面板、侧边栏 | — |
| `--surface-2` | `#161B24` | 卡片、输入框 | — |
| `--surface-3` | `#1C222D` | 弹层、悬浮、选中行 | — |
| `--border-subtle` | `#232A36` | 分隔线 | 非文本，装饰 |
| `--border` | `#2E3746` | 卡片、分隔线（装饰性） | 非文本，装饰 |
| `--border-strong` | `#3C4757` | 悬停、聚焦前状态 | 非文本 |
| `--border-control` | `#5A6A80` | 输入框、按钮等**可交互控件边界** | 3.13:1（surface-2），满足非文本 3:1 |
| `--text` | `#E8EDF5` | 正文 | 16.43:1（bg）· 14.69:1（surface-2） |
| `--text-muted` | `#9AA6B8` | 次要说明 | 7.84:1 · 7.01:1 |
| `--text-faint` | `#7A8698` | 占位、元信息 | 5.23:1 · 4.68:1 |
| `--accent` | `#F0B45E` | 主操作、活动导航 | 10.48:1 |
| `--accent-hover` | `#F7C377` | 主操作悬停 | 12.0:1 |
| `--accent-press` | `#D99E45` | 主操作按下 | — |
| `--on-accent` | `#1A1206` | 主按钮文字 | 10.06:1 |
| `--focus` | `#7FA6FF` | 焦点环（2px + 2px offset） | 8.10:1 |
| `--success` | `#3FB950` | 成功、就绪 | 6.80:1（surface-2） |
| `--warn` | `#D9A441` | 警告 | 7.68:1 |
| `--danger` | `#F85149` | 错误、危险按钮底 | 5.15:1 |
| `--danger-text` | `#FF7B72` | 错误文本 | 6.85:1 |
| `--info` | `#58A6FF` | 信息、链接 | 6.83:1 |

**用色规则**

- 琥珀色 `accent` 只用于：主按钮、活动导航指示、关键进度、选中强调。**不**用于成功状态（避免与绿色混淆）。
- 状态永远"颜色 + 图标 + 文案"三重编码，不单靠颜色。
- 大面积背景不使用高饱和色；日志中的错误行用左侧 2px 竖线 + 文本色，而非整行红底。
- 渐变仅用于预览空态与引导页（`linear-gradient(180deg, #0B0E14, #11151D)`），工作区保持纯色以防干扰内容判断。
- 浅色主题为 P2：以语义令牌映射，不在组件内写死颜色；浅色下 `--accent` 改为 `#9A5B00` 以满足对比度，`--focus` 改为 `#1D4ED8`。

#### 7.2.2 字体与字号

| 角色 | 字体栈 | 字号/行高 | 字重 | 用途 |
|---|---|---|---|---|
| UI | `"Segoe UI Variable Text", "Segoe UI", "Microsoft YaHei UI", sans-serif` | 13/20 | 400 | 正文、控件 |
| UI 强调 | 同上 | 13/20 | 600 | 分组标题、按钮 |
| 标题 2 | 同上 | 16/24 | 600 | 页面标题、卡片标题 |
| 标题 1 | 同上 | 20/28 | 600 | 向导、空态主标题 |
| 小字 | 同上 | 12/18 | 400 | 辅助说明、时间戳 |
| 微字 | 同上 | 11/16 | 500 | 徽标、表头（仅大写英文） |
| 等宽 | `"Cascadia Mono", "Consolas", "JetBrains Mono", monospace` | 12/18 | 400 | 命令、日志、路径、seed |
| 数字 | UI + `font-variant-numeric: tabular-nums` | 13/20 | 500 | 显存、耗时、帧数 |

- 不内置字体文件（避免 +10 MB 与许可问题），使用系统字体；中英文混排由 `Microsoft YaHei UI` 兜底。
- 日志默认 12px，可调 11/12/13；长行不换行、横向滚动，保留列对齐。
- 正文行宽在说明性面板限制 78ch；表单与日志不受限。

#### 7.2.3 间距、尺寸、圆角、阴影、动效

| 令牌 | 值 | 说明 |
|---|---|---|
| 间距阶 | 2 / 4 / 6 / 8 / 12 / 16 / 20 / 24 / 32 / 40 / 48 | 4 的倍数为主，2 用于图标对齐 |
| 控件高 | 28（sm）/ 32（md）/ 36（lg） | 桌面指针精度，非触摸 44 |
| 行高（表格） | 32（紧凑）/ 40（舒适） | 默认紧凑 |
| 圆角 | 4（徽标）/ 6（输入、按钮）/ 8（卡片）/ 10（弹层）/ 14（对话框） | 统一，不随机 |
| 边框 | 1px | 高 DPI 下使用 `0.5px` 视觉由缩放处理 |
| 阴影 1 | `0 1px 2px rgba(0,0,0,.40)` | 卡片悬浮 |
| 阴影 2 | `0 8px 24px rgba(0,0,0,.45)` | 弹层、命令面板 |
| 动效 快 | 120ms `cubic-bezier(.2,.8,.2,1)` | 悬停、按下 |
| 动效 标准 | 180ms 同上 | 展开、抽屉、切换 |
| 动效 慢 | 240ms 同上 | 对话框进入 |
| 减弱动效 | `prefers-reduced-motion: reduce` → 0ms | 同时提供应用内开关 |

- 只动 `transform` 与 `opacity`；不动宽高与布局。
- 面板展开使用高度过渡会引发布局抖动，改为内容淡入 + 即时占位。
- 骨架屏仅用于首屏与作品库缩略图；任务进度使用真实状态，不用假动画。

#### 7.2.4 图标与插图

- 统一 `lucide-react`，描边 1.5px，尺寸 16/18/20；**不使用 emoji 作为结构图标**。
- 状态图标固定：成功 `CheckCircle2`、警告 `AlertTriangle`、错误 `XCircle`、信息 `Info`、运行中 `Loader2`（旋转）。
- 空态插图使用线性几何图形 + 一句行动指引，不使用拟物插画。

#### 7.2.5 密度与布局规则

- 桌面密度档 8/10：面板内边距 12，卡片间距 8，表单行高 32。
- 三栏工作台可调整：左栏 320–480（默认 380），右栏 280–420（默认 320），中栏自适应最小 560。
- 分隔条可拖动，双击复位；宽度持久化。
- 断点：< 1360 隐藏右栏（改为抽屉）、< 1180 折叠侧边栏；不做移动端布局。

### 7.3 组件清单

| 组 | 组件 | 关键状态 / 说明 |
|---|---|---|
| 外壳 | `AppShell`、`Sidebar`、`TopStatusBar`、`BottomActionBar` | 折叠、通知红点、运行态锁定 |
| 导航 | `NavItem`、`ModePicker`（命令面板式）、`Tabs`、`Breadcrumb` | 键盘上下选择、搜索、最近使用 |
| 基础 | `Button`（primary/secondary/ghost/danger）、`IconButton`、`SplitButton`、`Toggle`、`Checkbox`、`Radio`、`SegmentedControl` | 44px 命中区通过 padding 扩展；禁用态 40% 不透明度 + `aria-disabled` |
| 表单 | `Field`（label + 控件 + 帮助 + 错误）、`TextField`、`NumberField`（步进/吸附）、`Select`、`Combobox`（可搜索）、`Slider`、`PathPicker`、`KeyValueEditor` | 标签始终可见；错误在字段下方；帮助文本常驻 |
| 展示 | `Card`、`Panel`、`PropertyRow`、`Badge`、`StatusPill`、`ProgressBar`（确定/不确定）、`Sparkline`、`Tooltip`、`Kbd` | 数字等宽；进度无百分比时显示条纹动画 + 文案 |
| 媒体 | `DropZone`、`RefTray`、`RefTile`、`MediaStage`、`VideoPlayer`、`ImageZoom`、`CompareSlider`、`Filmstrip` | 拖放高亮、类型校验、加载骨架、错误占位 |
| 编辑器 | `PromptEditor`（CodeMirror）、`SectionEditor`（六段式）、`MaskCanvas`、`JsonEditor` | 行号、折叠、语法高亮、草稿自动保存 |
| 反馈 | `InlineAlert`、`IssueList`、`Toast`、`ConfirmDialog`、`EmptyState`、`ErrorState`、`Skeleton` | `aria-live="polite"`；错误含恢复路径 |
| 浮层 | `Dialog`、`Drawer`、`Popover`、`ContextMenu`、`CommandPalette`（Ctrl+K） | Radix 焦点陷阱；Esc 关闭；焦点归还触发元素 |
| 数据 | `DataTable`（虚拟化）、`VirtualGrid`、`FilterBar`、`Pagination`（游标） | 排序 `aria-sort`；空态与加载态 |
| 专用 | `EngineVersionCard`、`UpdatePanel`、`ModelRow`、`DownloadItem`、`JobRow`、`LogView`、`CommandPreview`、`HardwareCard`、`EndpointDoc` | 见页面规格 |

**组件契约**

- 所有交互元素必须有可见焦点环；禁止 `outline: none` 无替代。
- 所有图标按钮必须有 `aria-label` 与 tooltip。
- 所有异步按钮：点击后进入 loading（禁用 + spinner），失败恢复并就地显示错误。
- 所有破坏性操作：红色语义 + 二次确认 + 明确后果（是否删除文件）。

### 7.4 页面规格

#### 7.4.1 生成工作台（P0）

```
┌────────┬───────────────────────────────┬──────────────────────────────┬────────────────┐
│ 侧边栏  │ 左栏 380                       │ 中栏（预览舞台）               │ 右栏 320        │
│        ├───────────────────────────────┼──────────────────────────────┼────────────────┤
│ 生成 ●  │ [模式：角色替换 Ref2VA  ⌄]      │ 结果 | 参考 | 对比            │ 模型            │
│ 队列   │                               │ ┌──────────────────────────┐ │  checkpoint ▾   │
│ 作品库  │ 素材槽                         │ │                          │ │  LoRA  + 添加   │
│ 资产   │ ┌─ Picture 1 图片 ──────────┐  │ │                          │ ├────────────────┤
│ 工具   │ │ 缩略图  0.92mp  ⋮         │  │ │        预览画面           │ │ 采样            │
│ 服务   │ └───────────────────────────┘  │ │                          │ │  sampler ▾      │
│ 设置   │ ┌─ Video 1 引导视频 ────────┐  │ │                          │ │  steps  cfg     │
│        │ │ 缩略图  0.28mp  ⋮         │  │ │                          │ │  shift  knots   │
│ ─────  │ └───────────────────────────┘  │ └──────────────────────────┘ ├────────────────┤
│ 24G    │ [+ 添加素材]                   │ ▶ ─────●────── 00:03 / 00:03 │ 精度            │
│ 0.4.34 │                               │ 适应 · 1:1 · 循环 · 帧步进   │  dit / attn /   │
│        ├───────────────────────────────┤                              │  text ▾         │
│        │ 提示词  分区 | 源码            │ 元信息：1280×704 · 73 帧     ├────────────────┤
│        │ subject_definitions      0/∞  │ 4.2s · seed 42 · 12.1 GB     │ 加速 / 显存      │
│        │ summary                 0/∞  │                              │  spark 窗口     │
│        │ retention_analysis      0/∞  │                              ├────────────────┤
│        │ detailed_description    0/∞  │                              │ 输出            │
│        │ overall_soundscape      0/∞  │                              │  size frames    │
│        │ non_diegetic_music      0/∞  │                              │  seed 路径 crf  │
├────────┴───────────────────────────────┴──────────────────────────────┴────────────────┤
│ ✔ 通过  ⚠ 2  ⓘ 1     [命令预览] [日志]                          [取消]  [开始生成 Ctrl+↵] │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

**区域说明**

1. **模式选择**
   - 顶部显示当前模式胶囊（图标 + 名称 + 推荐徽标），点击打开 `ModePicker` 命令面板：搜索 + 分组（视频 / 图像 / 编辑）+ 每个模式的一句话说明与关键输入。
   - 切换模式时保留兼容字段（提示词、seed、输出目录、采样），不兼容字段折叠到"未使用参数"并在底部提示"已保留 X 项，切回时恢复"。
   - 最近使用的 3 个模式置顶。

2. **素材槽（RefTray）**
   - 一条有序列表，按 `kind` 自动编号：图片 → `Picture 1..N`，第一个视频 → `Video 1`，第一个音频 → `Audio 1`。
   - 每项显示：缩略图/波形、文件名、尺寸或时长、尺寸修饰 chip（`0.92mp` / `512x512`）、拖拽手柄、更多菜单（替换、移除、在资源管理器显示）。
   - 拖拽排序；从作品库或资源管理器拖入；多选拖入按文件名自然排序。
   - 类型错误（例如把 mp4 拖进只接受图片的模式）→ 拒绝并说明原因。
   - 视频超过 1 个 → 警告"仅第一个视频作为 guide"；音频同理。
   - 槽位下方的"素材引用检查"实时显示提示词中的 `<Picture N>` 是否越界。

3. **提示词编辑器**
   - 两种视图：
     - **分区模式（默认）**：六个折叠区，每区带标题、官方字段名、一句填写提示、字数；可一键"插入骨架"。
     - **源码模式**：CodeMirror 6，等宽、行号、折行开关、H3 语法高亮（`subject_definitions:` 等键名、`<Picture N>`、`<Video 1>`、`<Audio 1>`、`<d>[English] …</d>`）。
   - 两视图通过解析 `key:` 行同步；无法解析时停在源码模式并提示"结构不完整，暂不能切换分区视图"，不丢内容。
   - 顶部工具：插入引用（下拉选择已有槽位）、插入台词、字数、草稿状态（"已自动保存 12:03"）。
   - 草稿 800ms 防抖保存到 localStorage；运行前落盘 `prompt.txt`。
   - `Ctrl+Enter` 运行、`Ctrl+S` 保存配方；编辑器内 `Ctrl+Z` 由 CodeMirror 处理。

4. **预览舞台**
   - 三个标签：**结果**（最近完成/选中的产物）、**参考**（当前素材，图片可缩放，视频可播放）、**对比**（左右同步或滑动对比，M3）。
   - 视频播放器：原生控件 + 自定义快捷键（空格播放/暂停、←/→ 逐帧、Shift+←/→ ±1s、`F` 全屏、`L` 循环）；时间码等宽。
   - 空态：显示"还没有结果" + 当前模式的一句话说明 + "运行示例"按钮（若有示例配方）。
   - 生成中：显示进度、阶段、已用时间；**无结构化进度时不显示假百分比**。
   - 完成后自动切换到"结果"并聚焦播放器（可在设置关闭）。

5. **参数检查器**
   - 折叠分组：模型 / 采样 / 精度 / 加速 / 显存与窗口 / 音频 / 输出 / 高级。
   - 每个分组标题右侧：`推荐` 徽标（当值等于硬件推荐）或 `自定义`（被修改）+ 恢复按钮。
   - 每个控件：label、帮助 tooltip（含 CLI flag 名与官方文档链接）、错误文本。
   - 顶部搜索框：输入 flag 名或中文关键词，过滤并展开匹配项（如"spark"、"窗口"）。
   - 精度下拉按 GPU 与 checkpoint 过滤：非法项不出现（而非灰显），并附一行解释"当前为 Blackwell，仅支持 nvfp4 系列"。
   - `cfg ≤ 1.0` 时负面提示词入口折叠并注明"cfg ≤ 1 时不生效"。
   - 显存预估卡片：显示"预计峰值 / 当前档位 / 历史同配置实测"，超预算时给出 2–3 条具体建议（点击即应用）。

6. **底部操作条与抽屉**
   - 左：校验摘要（通过 / 警告数 / 提示数），点击展开 `IssueList`。
   - 中：`命令预览` 与 `日志` 两个抽屉开关；抽屉高度可拖拽，命令抽屉默认 240px，日志默认 42vh。
   - 命令预览：每行一个参数、可复制、导出 `.ps1` / `.bat`、保存为配方；顶部显示"引擎 0.4.34 · 生效环境 3 项"。
   - 右：主按钮状态机
     - `block` → "无法生成"（禁用 + 点击弹出问题列表）
     - `warn` → "开始生成"（点击先弹确认，列出警告）
     - `ready` → "开始生成"
     - `running` → SplitButton："取消" + "复制为新任务"

7. **交互细节**
   - 所有路径选择使用原生对话框（后端 `POST /api/fs/pick`），同时支持手输与粘贴。
   - 输入框失焦时校验（不是每次按键），错误出现后实时更新直到修复。
   - 长任务运行时锁定影响结果的参数（checkpoint、size、frames、quant），但允许修改"下一次"的草稿：顶部出现"正在运行：本次参数已锁定；修改将用于下一个任务"。
   - 参数变更 250ms 防抖后触发校验与命令预览更新。

#### 7.4.2 队列（P0）

| 区域 | 内容 |
|---|---|
| 工具栏 | 暂停队列 / 恢复 / 全部取消 / 清理已完成 / 筛选（状态、模式） |
| 列表 | 缩略图、状态、模式、提示词摘要（2 行截断）、引擎版本、seed、进度、耗时、峰值显存、操作 |
| 行展开 | 实时日志尾部 200 行、指标折线、命令预览、失败诊断 |
| 批量面板（M2） | 维度选择（seed / 尺寸 / 步数 / cfg / 提示词列表 / 参考图列表）、笛卡尔积预览、总任务数、预计时长与磁盘 |
| 空态 | "队列为空" + "去生成"按钮 + 快捷键提示 |

- 运行中行固定在顶部，显示阶段、step、窗口、ETA（若可解析）。
- 取消：行内按钮 → 二次确认（"将终止进程树并删除未完成产物"）→ 3s 内变灰为"取消中"。
- 失败行：显示错误码与一句话建议，展开可见原始末尾 50 行与"复制诊断信息"。
- 重启后 `interrupted` 行有明确徽标与"重跑"按钮，不自动重跑。

#### 7.4.3 作品库（P0）

| 区域 | 内容 |
|---|---|
| 筛选栏 | 搜索（提示词全文）、类型（视频/图片）、模式、日期范围、模型、收藏；清除全部 |
| 视图 | 网格（缩略图 + 时长/分辨率徽标）/ 列表（表格）；切换持久化 |
| 网格 | 虚拟滚动、懒加载缩略图、悬停显示时长与快速操作（播放、定位、复现） |
| 详情抽屉 | 420px，右侧滑出（非模态）：大图/播放器、参数、命令行、引用素材、耗时、峰值显存、引擎版本、路径、标签 |
| 批量 | 多选 → 删除到回收站（确认）、复制路径、导出元数据 |
| 空态 | "还没有作品" + 输出目录路径 + "打开目录" + "去生成" |

- 从作品拖到素材槽 = 作为输入；拖到"对比" = 加入对比。
- 一键复现：加载 spec 到工作台，顶部横幅"已从作品 #id 还原；引擎 0.4.33 → 当前 0.4.34"，提供切回版本。
- 缩略图缺失时显示类型占位 + "生成缩略图"（后台任务）。

#### 7.4.4 资产（P0）

四个标签：**模型 / RefMod / 缓存 / 下载**。

- 模型：
  - 顶部：模型根选择、打开目录、重新扫描、严格单根开关、容量条（已用/可用）。
  - 列表按角色分组（DiT / 文本编码器 / VAE / LoRA / RefMod），列：名称、精度、大小、架构兼容、来源根、状态、引用数。
  - 不兼容当前 GPU 的模型显示"不适用"徽标与原因（不隐藏，便于理解）。
  - 缺失文件置顶，附下载按钮与总体积、磁盘校验。
  - 详情抽屉：精度、适用 sm、配套文件、推荐 quant、许可链接、SHA256 校验状态。
- RefMod：列表（缩略图、概念、描述、大小、来源）、创建向导入口、删除/重命名、生成页挂载说明。
- 缓存：`TELA_CACHE` 下 `w4a4 / nvfp4 / text-w4a16` 占用、清理（提示重建代价）、打开目录。
- 下载：队列（进度、速度、剩余时间、暂停/恢复/取消）、历史失败、镜像选择、并发与限速设置入口。

#### 7.4.5 服务（P1）

```
┌──────────────────────────────┬──────────────────────────────────────────────┐
│ 状态卡                        │ 端点文档                                      │
│ ● ready   127.0.0.1:8765     │ GET  /health                                 │
│ PID 23144 · 运行 00:12:41     │ GET  /v1/models                              │
│ VRAM 18.4 / 24 GB            │ POST /v1/videos        （202 异步）           │
│ 队列：渲染 0 · 视频 1         │ GET  /v1/videos/{id}                         │
│ [释放显存] [停止服务]         │ GET  /v1/videos/{id}/content                 │
├──────────────────────────────┤ DELETE /v1/videos/{id}                       │
│ 启动参数                      │ POST /free                                   │
│ checkpoint / quant / lora    │                                              │
│ listen / preload-codecs      │ [展开参数说明] [复制 curl] [在线试调]          │
├──────────────────────────────┴──────────────────────────────────────────────┤
│ 服务日志（实时，可暂停/复制/清屏）                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

- 启动前：端口占用检测 + 显存提示；启动后轮询 `/health`，超时给出日志与建议。
- 未启动时显示"启动服务"与用途说明（ComfyUI / 脚本 / Agent 接入）。
- 与本地生成互斥的提示详见 §6.9。
- 局域网监听开关藏在"高级"，开启需输入确认短语并显示风险说明。

#### 7.4.6 工具（P1）

| 工具 | 形态 | 要点 |
|---|---|---|
| RefMod 向导 | 3 步对话框 | 参考素材 → 概念/描述/保留度/尺寸 → 输出名与预检（路径、重名、预计耗时） |
| 故事板 | 全页编辑器 | 镜头卡片列表 + 横向时间轴；每镜字段；`prev` 串接；导入/导出 `storyboard.json`；整体渲染 |
| 局部重绘 | 工作台模式 | canvas 与 mask 槽、遮罩微调（invert/grow/feather）、denoise、facefix、原音轨保留；对比视图 |
| 量化 | 向导 | 输入 INT8、格式（INT4/NVFP4）、Hessian/act-scales、LoRA 折叠、输出；适用性检查；长任务进度 |

#### 7.4.7 设置（P0）

左侧子导航 + 内容区：

| 分区 | 内容 |
|---|---|
| 通用 | 语言、主题、密度、启动页、完成后行为、阻止休眠、通知 |
| 路径 | 模型根、ComfyUI、缓存、输出、严格单根、打开目录、容量 |
| 引擎（核心） | 当前版本卡、备份卡、检查更新、更新面板、版本切换、回滚、导入 zip、校验、磁盘占用、清理备份 |
| 下载 | 镜像、并发/连接数、限速、代理、HF Token（DPAPI）、离线导入说明 |
| 外观 | 主题、字体大小、日志字号、减弱动效、侧边栏折叠 |
| 快捷键 | 可查看（首版不可改），冲突检测 |
| 诊断 | 一键体检、doctor 原始输出（折叠）、导出诊断包、打开日志目录 |
| 关于 | 版本、上游链接、第三方许可、无遥测声明、检查 GUI 更新（P2） |

**引擎分区详细设计**

```
┌ 当前引擎 ────────────────────────────────────────────────┐
│ 0.4.34  stable · 内置 · 1.12 GB          [校验] [打开目录] │
│ 路径 engines\tela\versions\0.4.34\tela.exe                │
│ 能力：render / refmod / serve / doctor / quantize          │
├ 备份 ────────────────────────────────────────────────────┤
│ 0.4.33 · 1.10 GB · 2026-12-05           [回滚到此版本]     │
│ 回滚将把 0.4.34 变为备份（仍可再切回）                      │
├ 更新 ────────────────────────────────────────────────────┤
│ 已是最新（检查于 10:32）                  [检查更新]        │
│ 或：发现 0.4.35 · 612 MB · 预计 3 分钟   [查看说明] [更新]  │
└──────────────────────────────────────────────────────────┘
```

- 更新面板是模态但可后台化：下载/校验/解压/切换四阶段进度、可取消（切换阶段不可取消）、失败就地重试。
- 更新进行中：禁用"开始生成"与 serve 启动，顶部状态条显示引擎阶段。
- 导入 zip：文件选择 → 版本识别（从文件名或 `--version`）→ 走同一安装流水线。
- 版本切换：仅列出 `installed`；切换前检查无运行任务。
- 删除版本：仅允许删除既非 active 也非 backup 的版本（正常不会出现，作为清理残留用）。

### 7.5 关键交互流程

#### 7.5.1 首次启动向导

| 步骤 | 内容 | 行为 |
|---|---|---|
| 1 | 欢迎 + 硬件概览 | 显示 GPU / 显存 / 驱动 / sm 架构；不支持则进入"受限模式"说明页（可看设置与诊断，不能生成） |
| 2 | 引擎 | 显示内置版本与校验结果；可"验证引擎"或"导入其他版本"；失败可重试或打开日志 |
| 3 | 模型根 | 选择 `TELA_MODELS`，自动发现 ComfyUI；显示已有模型数量与容量 |
| 4 | 推荐包 | 按显存预选极简/标准/NVFP4 包，显示体积与预计下载时间；可跳过（稍后下载） |
| 5 | 跑一个示例 | 选择示例配方（无素材则用内置占位图？**否**——素材需用户提供，改为"打开示例配置"并提示放置素材） |

- 每步可跳过、可回到上一步；完成状态写入 settings；"设置 → 通用 → 重新运行向导"可重入。
- 下载模型时可离开向导进入主界面，下载在后台继续。

#### 7.5.2 引擎更新（重点）

1. 设置 → 引擎 → "检查更新"；或启动时后台检查发现新版本 → 顶部铃铛红点 + 设置项徽标。
2. 点击"查看说明"：右侧抽屉展示 release notes（消毒后的 Markdown）、版本号、发布日期、包大小、校验方式。
3. 点击"更新"：
   - 前置检查（无任务、无 serve、磁盘充足）→ 不满足则说明并给出解决入口。
   - 阶段 1 下载：进度、速度、剩余时间、暂停/取消。
   - 阶段 2 校验：SHA256，显示期望与实际前缀；失败 → "重试 / 换镜像 / 取消"。
   - 阶段 3 解压 + 冒烟：显示子步骤（解压、`--version`、`--help`）。
   - 阶段 4 切换：毫秒级；成功 toast"已切换到 0.4.35，旧版 0.4.34 已保留为备份"。
4. 失败处理：任何阶段失败都保持旧版可用；错误面板含原因、日志片段、重试。
5. 回滚：设置 → 备份卡 → "回滚到此版本" → 确认（说明互换语义）→ 成功 toast。
6. 更新后首次生成：若 spec 中显式指定旧版本，提示是否切换；若使用 active，则直接使用新版并在 `job.json` 记录。

#### 7.5.3 生成主流程

```
选择模式 → 添加素材 → 写提示词 → 调整参数（或接受推荐）
   → 实时校验（阻断/警告）
   → 点击开始（warn 时确认）
   → 任务入队 → 运行（日志/进度/显存）
   → 完成：预览 + 自动索引 + 通知
   → 复现：从结果或作品库还原
```

- 若模型缺失：开始按钮变为"下载所需模型（12.4 GB）"，点击进入下载并显示进度；下载完成后自动回到就绪。
- 若显存预估超预算：底部出现琥珀色提示条，提供"应用建议"（降分辨率 / 开 spark / 切 8gb 档）。
- 若 serve 正在运行：对话框三选一（停止 serve / 改用 API / 取消）。

#### 7.5.4 取消

- 点击取消 → 按钮进入"取消中…"（禁用重复点击）→ 后端终止进程树 → SSE `job.cancelled` → 行状态变灰 → toast"已取消，显存已释放"（或"显存可能未释放"警告）。
- 若 5s 未完成 → 显示"仍在停止，可强制结束"，点击调用 force 分支（taskkill /F）。

#### 7.5.5 批量（M2）

- 队列 → "批量" → 选择基准 spec → 勾选维度 → 输入值列表 → 预览笛卡尔积（前 20 条 + 总数）→ 命名模板 → 生成任务。
- 去重：相同 spec 哈希的任务自动跳过并提示。
- 估算：总时长 = 单任务历史均值 × 数量（无历史则显示"未知"），磁盘 = 单产物均值 × 数量。
- 失败策略：继续 / 暂停 / 重试 N 次；结束时汇总表可导出 CSV。

#### 7.5.6 断网与镜像

- 引擎检查更新失败：不打扰，仅状态条显示"离线"；手动检查时给出网络诊断（DNS/代理/证书）。
- 模型下载失败：保留 `.part`，列表显示"已暂停（网络）"，提供"重试 / 切换镜像"。
- 镜像切换只影响后续请求，不重置已完成区间（若 ETag 一致）。

### 7.6 前端状态与数据流

```
                    ┌─────────────────────────────┐
   REST（TanStack）  │  server state cache         │
   GET/POST ────────▶│  bootstrap, models, jobs…   │──▶ 组件
                    └─────────────────────────────┘
   SSE ─────────────▶┌─────────────────────────────┐
   job.log/progress  │  live store（Zustand）       │──▶ 日志/进度组件（隔离渲染）
                     │  Map<jobId, ring buffer>    │
                     └─────────────────────────────┘
   localStorage ────▶┌─────────────────────────────┐
   草稿/布局/偏好     │  ui store（Zustand persist） │──▶ 外壳/表单
                     └─────────────────────────────┘
```

| 状态 | 归属 | 说明 |
|---|---|---|
| 服务端实体 | TanStack Query | `staleTime`：bootstrap 30s、models 5min、jobs 2s（运行中） |
| 实时事件 | Zustand `liveStore` | 日志按 jobId 分片，最多 5000 行；进度只保留最新 |
| 草稿 Spec | Zustand `draftStore` + persist | 带 `version` 迁移；切换模式保留兼容字段 |
| UI 布局 | Zustand `uiStore` | 侧栏/面板宽度、抽屉高度、主题、最近模式 |
| 表单校验 | 派生状态 | 防抖 250ms；不进入全局 store 以避免全树重渲染 |
| 选中项 | 路由参数或局部 state | 作品详情用 `#/library?id=`，可深链 |

**渲染性能约定**

- 日志组件订阅 `jobId` 切片，不订阅整个 live store；新行通过 ref 直接追加 DOM 或使用虚拟列表，避免每行触发 React 树更新。
- 进度环只订阅 `progress[jobId]`。
- 大列表一律虚拟化（作品库 > 200 项、日志 > 500 行、队列 > 100 项）。
- 图片 `loading="lazy"` + 固定宽高比占位，避免布局位移。
- 禁止在渲染路径中做路径解析、日期格式化（预计算或 memo）。

### 7.7 可访问性

| 要求 | 落地 |
|---|---|
| 对比度 | 正文 ≥ 4.5:1（实测见 §7.2.1）；大字 ≥ 3:1；非文本控件边界 ≥ 3:1（聚焦态） |
| 键盘 | 全部功能可键盘到达；Tab 顺序与视觉一致；焦点环 2px `--focus` + 2px offset |
| 焦点管理 | 对话框打开聚焦首个可操作项；关闭归还触发元素；校验失败聚焦第一个错误字段 |
| 表单 | 每个输入有可见 `<label>`；错误 `aria-describedby`；必填标记；帮助文本常驻 |
| 状态播报 | 任务开始/完成/失败用 `aria-live="polite"`；错误摘要用 `role="alert"` |
| 颜色 | 状态三重编码（图标 + 文案 + 颜色） |
| 动效 | 尊重 `prefers-reduced-motion`；应用内开关；旋转 loading 在减弱模式下改为静态文字 |
| 缩放 | 125% / 150% / 200% 无横向滚动（表格允许自身横向滚动） |
| 触控/指针 | 命中区 ≥ 32px（桌面），图标按钮扩展至 32×32 以上 |
| 快捷键 | 不与系统快捷键冲突；`Ctrl+Enter` 等提供菜单等价入口 |

### 7.8 性能预算

| 指标 | 预算 | 测量方式 |
|---|---|---|
| 首屏可交互 | ≤ 2.5s | 启动到 SSE 连接建立 |
| 路由切换 | ≤ 120ms | 页面骨架出现 |
| 表单输入响应 | ≤ 50ms | 按键到字符显示（13px 文本，CodeMirror 除外） |
| 校验 + 命令预览 | ≤ 100ms | 250ms 防抖后 |
| 日志吞吐 | 2000 行/秒不卡顿 | 虚拟列表 + 批量 100ms |
| 作品库滚动 | 55fps+ | 5000 项虚拟网格 |
| 内存 | 空闲 ≤ 350MB | 不含 tela 子进程 |
| 前端包体 | ≤ 4MB（gzip） | 不含字体 |

---

## 8. 打包与分发

### 8.1 构建流水线（`build.ps1`）

| 阶段 | 内容 | 失败处理 |
|---|---|---|
| 0 | 参数解析、清理、检查工具链（Node/pnpm/Python/PyInstaller/NSIS） | 明确缺失项与安装提示 |
| 1 | 前端：`pnpm install --frozen-lockfile` → `pnpm build` → `web/dist` | 中止，保留日志 |
| 2 | 引擎：读取 `payload/engines` 缓存或下载指定版本 → 校验 SHA256 → 解压 | 中止；不生成半成品安装包 |
| 3 | ffmpeg：复制 LGPL 构建的 `ffmpeg.exe` / `ffprobe.exe` + LICENSE | 中止 |
| 4 | PyInstaller：onedir、`--windowed`、图标、版本信息、datas（web/dist、resources、engines、ffmpeg） | 中止 |
| 5 | 冒烟：启动构建产物 `--smoke-test`（起后端、跑 `/api/health`、退出） | 中止 |
| 6 | NSIS：`makensis`（UTF-8 BOM 脚本、外部 TEMP） | 中止 |
| 7 | 发布：复制安装包到工作区外目录、生成 SHA256、写 release notes | — |

**继承自基座的硬约束**

- `.nsi` / `build.ps1` 必须保存为 **UTF-8 with BOM**。
- `makensis` 的 `TEMP`/`TMP` 必须指向**工作区之外**（沙箱 ACL 会导致 "Error writing temporary file"）。
- 安装包不要在开发工作区内双击运行；构建后复制到普通目录再测。
- PyInstaller `--windowed`；所有子进程 `CREATE_NO_WINDOW`，避免黑框。
- 子进程参数一律数组，不拼 shell 字符串。

### 8.2 PyInstaller 要点

```
--name TelaStudio
--onedir
--windowed
--icon resources/icons/app.ico
--add-data "web/dist;web/dist"
--add-data "resources;resources"
--add-data "payload/engines;payload/engines"
--add-data "payload/ffmpeg;payload/ffmpeg"
--hidden-import uvicorn.logging
--hidden-import uvicorn.loops.auto
--hidden-import uvicorn.protocols.http.auto
--hidden-import webview.platforms.edgechromium
--collect-submodules webview
--exclude-module tkinter
--exclude-module pytest
```

- 保留 `pythonnet`/`clr` 相关程序集；pywebview 的 PyInstaller hook 需验证。
- `sys._MEIPASS` 与 onedir 路径统一由 `paths.py` 解析；资源只读，用户数据写 `%LOCALAPPDATA%`。
- 版本信息写入 exe（FileVersion / ProductVersion），与 `package.json`、NSIS `APP_VERSION` 三处一致，构建时断言。

### 8.3 NSIS 安装器

| 项 | 设计 |
|---|---|
| 安装范围 | 当前用户（`$LOCALAPPDATA`），无需管理员；可选"为所有用户安装"（P2，需提权） |
| 组件 | 核心文件（必需）、内置引擎（默认选中，可取消以做轻量包）、ffmpeg（默认选中）、桌面快捷方式、开始菜单 |
| WebView2 | 安装前检测；缺失则提供"安装 WebView2 Runtime（推荐）"，调用离线安装包（静默），失败/拒绝则提示将以浏览器模式运行 |
| 磁盘检查 | 安装前计算所需空间（应用 + 引擎 + ffmpeg + 余量），不足则阻断 |
| 卸载 | 询问是否保留配置/任务/作品索引/日志；引擎与 webview 数据默认删除；模型/输出/缓存不动 |
| 快捷方式 | 开始菜单 + 可选桌面；卸载项写入 HKCU Uninstall |
| 语言 | 简体中文默认，英文可选（安装器语言文件） |
| 签名 | 安装包与主 exe 使用同一 Authenticode 证书签名（EV 优先，减少 SmartScreen 拦截） |

**体积估算**

| 组成 | 压缩后 | 安装后 |
|---|---|---|
| Python 运行时 + 依赖 + 应用 | 45–70 MB | 120–180 MB |
| 前端静态资源 | 1.5–3 MB | 3–5 MB |
| tela 引擎（单版本） | ≈ 595 MB | ≈ 0.8–1.5 GB |
| ffmpeg + ffprobe | ≈ 45 MB | ≈ 80 MB |
| **合计** | **≈ 700–900 MB** | **≈ 1.1–2.0 GB** |
| 双版本（含备份） | — | **≈ 2.0–3.5 GB** |

> 以上为估算，构建后以实测为准；安装器必须在欢迎页与磁盘检查中使用实测值。

### 8.4 发布与版本

- 应用版本遵循 SemVer；引擎版本独立记录。
- 发布产物：`TelaDesktop-Setup-<ver>.exe`、`TelaStudio-Portable-<ver>.zip`、`SHA256SUMS.txt`。
- Release notes 包含：应用变更、内置引擎版本、已知问题、升级注意事项（是否需要重下模型）。
- 自动更新（GUI 自身）为 P2；首版仅提示"有新版本"并打开下载页。

---

## 9. 安全与隐私

### 9.1 威胁模型

| 威胁 | 场景 | 缓解 |
|---|---|---|
| 本机其他程序调用 API | 恶意脚本扫描 localhost 端口 | 随机端口 + 会话 Cookie + `Origin` 校验 + 变更请求自定义头 |
| 跨站请求伪造 | 浏览器访问恶意页面时向 localhost 发请求 | `SameSite=Strict` Cookie；拒绝非 `http://127.0.0.1:<port>` Origin |
| 路径穿越 | `/api/files?path=../../…` 读取任意文件 | 允许根白名单 + `realpath` 校验 + 拒绝设备路径/UNC |
| 命令注入 | 提示词或路径含 shell 元字符 | 从不使用 `shell=True`；argv 数组 |
| 恶意 zip | 引擎包包含 `..` 或绝对路径 | 解压前逐条校验，拒绝符号链接与越界路径 |
| 恶意媒体 | 构造的 mp4/png 触发解码器漏洞 | 媒体解析使用 ffprobe 子进程；预览限制在 WebView2 沙箱；不自动执行 |
| 供应链 | 下载源被篡改 | SHA256（优先 GitHub asset digest）+ 版本号与 `--version` 双重校验；仅允许 github.com / huggingface.co 及其镜像 |
| 令牌泄露 | HF token 出现在日志/导出 | DPAPI 存储；日志脱敏；导出配置剔除 |
| 远程内容 | release notes 注入脚本 | Markdown 渲染后消毒（禁 script/iframe/on*），CSP 兜底 |

### 9.2 WebView2 加固

- 发布模式禁用 DevTools（`--dev` 才开启）；禁用右键"检查"。
- 禁止外部导航：`NavigationStarting` 只允许应用 origin；外链用系统浏览器打开（后端 `webbrowser.open`，需用户确认）。
- 拦截 `window.open` 与下载：媒体"另存为"走应用内保存对话框。
- 权限请求（摄像头/麦克风/地理位置/通知）默认拒绝；仅剪贴板读写允许。
- CSP：`default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'`。
- WebView2 用户数据目录固定在 `%LOCALAPPDATA%\TelaStudio\webview`，退出时不清除（保留会话与缓存）；提供"清除 WebView 数据"按钮（诊断页）。

### 9.3 隐私

- **无遥测、无统计上报、无账号体系**。
- 网络请求仅发生在：检查更新、下载引擎/模型、用户配置的镜像/代理、serve 的本地端口。
- 日志不记录提示词全文（只在 `job.json` 中，属于用户本地数据）；诊断包默认剔除提示词与绝对路径中的用户名（可选包含）。
- 许可证与来源：模型权重不随应用分发；每个模型详情页展示 Hugging Face 链接与许可提示。

---

## 10. 可观测性与诊断

### 10.1 日志

| 类型 | 位置 | 格式 | 轮转 |
|---|---|---|---|
| 应用日志 | `logs/app-YYYY-MM-DD.log` | JSONL（ts、level、event、fields） | 10 MB × 5 |
| 任务日志 | `jobs/<id>/run.log` | 纯文本（时间戳 + stream + 行） | 单任务不轮转 |
| serve 日志 | `jobs/serve-<timestamp>.log` | 纯文本 | 10 MB × 3 |
| 崩溃日志 | `logs/crash-<ts>.log` | 异常栈 + 环境摘要 | 保留 5 份 |

- 应用日志级别可在设置切换（info/debug）；debug 会记录 argv（路径脱敏可选）。
- 日志查看器支持过滤（级别/关键字）、暂停滚动、复制、打开文件。

### 10.2 诊断包

`POST /api/system/diagnostics` 生成 zip：

```
tela-diagnostics-20261206-1032.zip
├─ meta.json            # 应用/引擎/OS/GPU/驱动/内存/磁盘
├─ doctor.json          # tela doctor --json（若可用）
├─ settings.redacted.json
├─ app.log (最近 2 天)
├─ jobs-summary.json    # 最近 20 个任务的 argv 与状态（提示词可选脱敏）
├─ crash/               # 最近崩溃
└─ README.txt           # 如何提交
```

- 生成前展示"将包含哪些内容"，允许取消勾选提示词与路径。
- 诊断包不自动上传。

### 10.3 支持信息面板

设置 → 诊断顶部固定展示可一键复制的支持块：

```
Tela Desktop 1.0.0 (build 2026.12.06)
Engine 0.4.34 (stable, bundled)
Windows 11 26100.2314 · RTX 5090 32GB · Driver 621.47 · CUDA ceiling 13.4
Models root: C:\Users\***\.tela\models (82.1 GB)
ffmpeg: bundled 7.0.2
Last error: none
```

---

## 11. 测试策略

### 11.1 分层

| 层 | 工具 | 覆盖 |
|---|---|---|
| 单元（后端） | pytest | Spec→argv 黄金用例、27 条校验规则、引擎状态机、下载区间合并、路径安全、SQLite 迁移、进度正则 |
| 单元（前端） | Vitest | store reducer、格式化（时长/字节/帧）、校验结果映射、i18n 缺失键 |
| 集成 | pytest + 本地 HTTP 服务 | 下载器断点续传/校验/取消；SSE 重连与补发；文件 Range |
| 端到端 | Playwright（Chromium 访问本地服务） | 首次启动、生成（fake 引擎）、取消、更新引擎（本地假 release）、作品库复现、校验修复 |
| 视觉 | Playwright 截图（可选） | 1440×900、1280×800、200% 缩放；深色主题 |
| 安装 | 手工 + 脚本 | 干净 Win10/Win11、无 WebView2、无 ffmpeg、无 GPU、卸载保留数据 |
| 硬件 | 手工 | RTX 3060 12G / 4090 24G / 5090 32G 各跑一次 Ref2VA 与 16MP 静图 |

### 11.2 假引擎（`tests/fixtures/fake_tela.py`）

- 实现 `--version`、`--help`、`doctor --json`；
- `render`：解析 argv，输出模拟日志（load/step/window/decode），按 `--frames` 和 `--size` 生成占位 mp4/png（用 ffmpeg 或预置小文件）；
- 支持 `--fail oom` / `--fail missing-model` 等注入；
- 支持 `--delay` 与 SIGTERM/Ctrl 行为，用于取消测试；
- `serve`：实现 `/health`、`/free`、`/v1/videos` 的最小假实现。

这样 E2E 不依赖 GPU 与 600 MB 引擎，可在 CI 运行。

### 11.3 关键测试用例

1. `frames=74` → 自动吸附 73 或 90，并产生 info；`frames=5` 合法。
2. 首帧 + `--ref` 图片 → block，field 指向 `refs.0`。
3. INT4 checkpoint + LoRA 未指定 mode → 自动补 `branch`。
4. Blackwell + `dit=w4a4` → block；Ampere + `nvfp4` → block。
5. 引擎安装到 90% 取消 → 旧版本仍可运行，无半成品目录。
6. 更新后回滚 → active/backup 互换且各只有一个。
7. 任务运行中杀进程 → 重启后 `interrupted`，无伪造产物。
8. 取消 30s 任务 → 3s 内进程树消失，ffmpeg 一并退出。
9. 下载中断 → 恢复后字节连续，SHA256 通过。
10. 路径 `..\..\Windows\win.ini` → 403。
11. SSE 断线 10s → 重连后日志无缺口（按 Last-Event-ID）。
12. 200% 缩放 → 底部按钮仍可见，无横向滚动。

### 11.4 质量门（合并前）

- 后端 pytest 全绿；前端 Vitest 全绿；E2E 冒烟全绿。
- TypeScript `strict` 无错误；ESLint 无 error；Python `ruff` 无 error。
- 新增 flag 必须同时更新 `flags.json`、命令构建器测试、校验规则（如适用）。
- 修改安装器必须在干净 VM 上完整安装→运行→卸载。

---

## 12. 里程碑与工作分解

> 人力假设：1 名全栈 + 1 名前端（可并行）。周为估算，含自测。

### M0 · 外壳与引擎（3 周）

| 任务 | 产出 |
|---|---|
| 仓库骨架、构建脚本、PyInstaller + NSIS 跑通 | 可安装的空壳（WebView2 显示欢迎页） |
| 本地 API 骨架、SSE、单实例、日志 | `/api/health`、事件流、日志落盘 |
| 引擎目录、state.json、能力探测 | 读取内置版本并展示 |
| 设置页 + 引擎分区（检查更新/安装/切换/回滚/导入） | **完整引擎运维闭环**（重点） |
| GPU/驱动/sm 判定、doctor 解析 | 环境页与阻断逻辑 |

**出口**：干净机器安装后能看到硬件与引擎状态；能从 0.4.34 更新到假 release 并回滚。

### M1 · 建模与校验（2 周）

| 任务 | 产出 |
|---|---|
| Spec 数据模型、JSON Schema、草稿持久化 | 类型与迁移 |
| 命令构建器 + 黄金测试 | 与 CLI 一致的 argv |
| 27 条规则 + 双端一致性测试 | 校验 API 与前端内联提示 |
| 素材槽、六段式编辑器、参数检查器 | 工作台可用（不含运行） |

**出口**：任意配置都能生成正确命令并通过校验。

### M2 · 运行与结果（3 周）

| 任务 | 产出 |
|---|---|
| JobRunner、队列、取消、进程树、进度、显存采样 | 可跑 fake 与真实引擎 |
| 日志面板、命令预览、失败诊断 | 排障体验 |
| 结果预览（视频/图片）、作品库索引、一键复现 | 闭环 |
| 队列持久化、崩溃恢复、通知 | 长任务可靠 |

**出口**：features.md §12 的场景 1、3、4、5、7、10 通过。

### M3 · 模型资产（2 周）

| 任务 | 产出 |
|---|---|
| 模型扫描、缺失检测、推荐包 | 首次可用 |
| 下载器（Range/校验/暂停/镜像/代理） | 30 GB 级下载可靠 |
| ComfyUI 复用、离线导入、缓存管理 | 资产页完整 |

### M4 · 全模式与批量（3 周）

- FL2VA / T2V / 首尾帧 / pi-H3 / Viggle Remake / 长视频窗口
- 批量矩阵、命名模板、失败策略、队列导入导出
- 显存/耗时预估、配方库、示例

### M5 · 创作增强（3 周）

- RefMod 向导、故事板编辑器
- 局部重绘（遮罩导入/微调/绘制）、FaceFix
- 对比视图、标签收藏

### M6 · 平台化（2 周）

- serve 控制台 + 在线试调
- quantize 向导
- 诊断包、快捷键、i18n、便携模式、性能打磨

---

## 13. 风险与缓解

| # | 风险 | 影响 | 概率 | 缓解 |
|---|---|---|---|---|
| R1 | 用户机器缺少 WebView2 Runtime | 无法启动窗口 | 中 | 安装器检测 + 离线安装包；`--browser` 兜底 |
| R2 | pywebview 与 PyInstaller/WebView2 版本兼容问题 | 打包失败/白屏 | 中 | M0 先做打包验证；锁定版本；保留原生窗口备选方案 |
| R3 | tela 更新引入不兼容 flag | 功能失效 | 中 | 能力探测 + flag 门控 + 基线锁定；更新前提示版本差异 |
| R4 | 安装包过大（≈800 MB） | 下载转化低 | 高 | 提供"轻量包"（不含引擎，首次启动下载）；清晰标注体积 |
| R5 | 双版本占用 3 GB+ | 磁盘不足 | 中 | 安装前检查；清理备份入口；显示占用 |
| R6 | 下载服务不稳定 / 镜像不可用 | 模型装不上 | 高 | 断点续传、重试、镜像切换、离线导入、错误可行动 |
| R7 | 无结构化进度 | 用户焦虑 | 高 | 阶段 + 已用时间 + 最近活动 + 日志；不伪造百分比；向上游提 `--json` 事件 |
| R8 | 取消后临时文件/显存残留 | 后续 OOM | 中 | Job Object + 清理 + 显存检查 + 提示 |
| R9 | 600 MB 未签名 exe 触发 SmartScreen/杀软 | 安装受阻 | 高 | 代码签名（EV）；提交误报；提供 SHA256 |
| R10 | ffmpeg 许可与分发 | 合规风险 | 低 | 使用 LGPL 构建，附 LICENSE 与源码链接；不使用 GPL 组件 |
| R11 | 模型许可不明 | 合规风险 | 中 | 详情页展示来源与许可；不内置权重；用户自行下载 |
| R12 | WebView2 视频编解码差异 | 部分 mp4 不能播 | 低 | tela 固定输出 H.264 yuv420p；异常时提供"用系统播放器打开" |
| R13 | 用户误删引擎/模型 | 无法运行 | 中 | 删除到回收站；引擎校验与重装入口；模型可重新下载 |
| R14 | 端口被占用 / 防火墙弹窗 | 后端起不来 | 低 | 随机端口 + 重试；仅绑定 127.0.0.1 不触发防火墙 |
| R15 | 长任务期间系统休眠 | 任务中断 | 中 | 默认阻止休眠（可关）；任务中断可恢复 |

---

## 14. 附录

### 附录 A · `job.json` 示例

```json
{
  "schema": 1,
  "id": "9f2c6a1e-4a7b-4c2e-9b31-3f0d2a8c1b44",
  "createdAt": "2026-12-06T10:31:12Z",
  "type": "render",
  "mode": "ref2va-swap",
  "engine": {
    "version": "0.4.34",
    "path": "C:\\Users\\me\\AppData\\Local\\TelaStudio\\engines\\tela\\versions\\0.4.34\\tela.exe",
    "sha256": "…"
  },
  "environment": {
    "gpu": "NVIDIA GeForce RTX 4090",
    "vramMb": 24564,
    "driver": "621.47",
    "os": "Windows 11 26100.2314",
    "env": { "TELA_MODELS": "C:\\Users\\me\\.tela\\models", "NO_COLOR": "1" }
  },
  "spec": { "…": "完整 Spec，见 §6.6.1" },
  "argv": [
    "tela", "render",
    "--checkpoint", "minimax_h3_ref2va_int4.safetensors",
    "--ref", "D:\\assets\\dama.png:0.92mp",
    "--ref", "D:\\assets\\crush.mp4:0.28mp",
    "--audio", "forced",
    "--prompt", "@prompt.txt",
    "--sampler", "lcm", "--steps", "6", "--cfg", "1", "--shift", "12/3",
    "--size", "0.92mp", "--frames", "73", "--seed", "42",
    "--quant", "dit=w4a8",
    "-o", "D:\\out\\dama_crush_s42.mp4"
  ],
  "status": "succeeded",
  "startedAt": "2026-12-06T10:31:14Z",
  "finishedAt": "2026-12-06T10:33:02Z",
  "durationS": 108.4,
  "peakVramMb": 12420,
  "artifacts": [
    { "id": "art_…", "path": "D:\\out\\dama_crush_s42.mp4", "kind": "video",
      "width": 1280, "height": 704, "frames": 73, "durationS": 3.04, "sizeBytes": 4212331 }
  ],
  "error": null
}
```

### 附录 B · SSE 事件示例

```
retry: 2000
id: 10431
event: job.progress
data: {"jobId":"9f2c…","phase":"denoise","step":4,"total":6,"pct":66.7,"fps":1.82,"etaS":9.2,"window":[1,1]}

id: 10432
event: job.log
data: {"jobId":"9f2c…","seq":812,"stream":"stdout","level":"info","line":"[step 4/6] sigma=0.421","ts":"2026-12-06T10:32:58.120Z"}

id: 10433
event: job.finished
data: {"jobId":"9f2c…","status":"succeeded","durationS":108.4,"peakVramMb":12420,"artifacts":["art_…"]}
```

### 附录 C · 快捷键

| 快捷键 | 作用 | 范围 |
|---|---|---|
| `Ctrl+Enter` | 开始生成 | 全局（无阻断时） |
| `Esc` | 取消当前运行（需确认） | 全局 |
| `Ctrl+K` | 命令面板（切页、找参数、找作品） | 全局 |
| `Ctrl+S` | 保存当前配方 | 工作台 |
| `Ctrl+O` | 添加素材 | 工作台 |
| `Ctrl+Shift+O` | 打开输出目录 | 全局 |
| `Ctrl+L` | 清空日志视图 | 日志焦点 |
| `Ctrl+Shift+L` | 展开/收起日志抽屉 | 全局 |
| `Ctrl+1..7` | 切换一级页面 | 全局 |
| `F5` | 刷新当前视图 | 全局 |
| `F1` | 帮助（当前页） | 全局 |
| `Space` | 播放/暂停 | 播放器焦点 |
| `←` / `→` | 上一帧/下一帧 | 播放器焦点 |
| `Shift+←` / `Shift+→` | ±1 秒 | 播放器焦点 |
| `Delete` | 删除选中（需确认） | 列表焦点 |

### 附录 D · 概念与术语

| 术语 | 含义 |
|---|---|
| Ref2VA | Reference-to-Video+Audio：以参考图/视频/音频驱动生成 |
| FL2VA | First/Last-frame-to-Video+Audio：首尾帧驱动 |
| I2V / T2V | 图生视频 / 文生视频 |
| RefMod | 预编码的可复用参考潜变量模块（`.safetensors`） |
| DiT | Diffusion Transformer，主模型 |
| sm_86 / 89 / 120 / 121 | NVIDIA 计算能力代号（Ampere / Ada / Blackwell） |
| w4a8 / nvfp4 / nvfp4a8 | 权重量化与激活精度组合 |
| Spark | 块稀疏注意力加速 |
| DWD | Decoder-free Video VAE 适配（pi-H3） |
| Warmup blend | 长视频分窗的串行预热 + 联合融合策略 |
| FaceFix | 基于遮罩包围盒的高细节局部重绘回贴 |
| Job Object | Windows 内核对象，用于管理并终止进程树 |

### 附录 E · 设计令牌（CSS 变量节选）

```css
:root[data-theme="dark"] {
  --bg: #0B0E14;
  --bg-inset: #090C11;
  --surface-1: #11151D;
  --surface-2: #161B24;
  --surface-3: #1C222D;
  --border-subtle: #232A36;
  --border: #2E3746;
  --border-strong: #3C4757;
  --border-control: #5A6A80;
  --text: #E8EDF5;
  --text-muted: #9AA6B8;
  --text-faint: #7A8698;
  --accent: #F0B45E;
  --accent-hover: #F7C377;
  --accent-press: #D99E45;
  --on-accent: #1A1206;
  --focus: #7FA6FF;
  --success: #3FB950;
  --warn: #D9A441;
  --danger: #F85149;
  --danger-text: #FF7B72;
  --info: #58A6FF;

  --font-ui: "Segoe UI Variable Text", "Segoe UI", "Microsoft YaHei UI", sans-serif;
  --font-mono: "Cascadia Mono", "Consolas", "JetBrains Mono", monospace;

  --radius-sm: 4px;
  --radius-md: 6px;
  --radius-lg: 8px;
  --radius-xl: 10px;
  --radius-dialog: 14px;

  --space-1: 4px;
  --space-2: 8px;
  --space-3: 12px;
  --space-4: 16px;
  --space-6: 24px;
  --space-8: 32px;

  --dur-fast: 120ms;
  --dur-base: 180ms;
  --dur-slow: 240ms;
  --ease: cubic-bezier(.2, .8, .2, 1);
}
```

### 附录 F · 待确认问题（剩余）

| # | 问题 | 建议 |
|---|---|---|
| 1 | 品牌名与图标 | `Tela Desktop` 需确认上游商标与品牌使用许可 |
| 2 | 代码签名证书 | 是否有 EV 证书；无则先发布并说明 SmartScreen 提示 |
| 3 | 是否提供"轻量包" | 建议提供，引擎首次启动下载；与完整包共用安装器组件 |
| 4 | 英文 UI 的优先级 | 首版中文，`en-US` 资源同步维护但可不翻译全部错误文案 |
| 5 | 默认输出目录 | 建议 `~/tela-output`（与 CLI 一致），首次向导可改 |
| 6 | 是否内置示例素材 | 涉及肖像/版权，建议不内置，仅提供配方与占位说明 |
| 7 | serve 的局域网监听是否首版开放 | 建议仅高级+显式确认，默认关闭 |
| 8 | GUI 自动更新 | 建议 P2；首版仅提示新版本 |

---

**文档结束。** 变更请更新版本号与修订记录；实现阶段的偏差应记录到 `docs/adr/` 或本文 ADR 章节。

