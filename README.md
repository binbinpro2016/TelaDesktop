# Tela Desktop

Tela Desktop 是 [tela](https://github.com/sfumato-ai/tela) 推理引擎的 Windows 桌面工作台。
当前为 **M0（骨架）**：可安装的 WebView2 外壳、本地 API、硬件 / 引擎状态，以及完整的
引擎更新、切换、回滚、导入与校验流程。

> 生成、队列、作品库、素材、工具、服务等页面在 M1–M6 逐步落地；M0 中它们是占位页。

## M0 已实现

- 单实例桌面外壳：WebView2 窗口，失败时自动降级到默认浏览器。
- 本地 FastAPI 服务：只监听 `127.0.0.1` 随机端口，SPA 与 API 同源。
- 会话安全：HttpOnly `tela_session` Cookie、Origin 白名单、CSP；非浏览器客户端可用
  `X-Tela-Token`。
- 硬件检测：NVIDIA GPU、显存、驱动、计算能力 / `sm_*`、CUDA 上限、内存、就绪度。
- 引擎管理：
  - 发现本地 `engines/tela/versions/<ver>`，也支持 `--engine-dir` / `TELA_ENGINE_DIR`
    链接外部只读引擎；
  - GitHub Release 检查、Range 断点续传下载、SHA256 校验；
  - 安全解压（拒绝路径穿越 / 绝对路径 / 符号链接）、`--version` 冒烟、原子落盘；
  - 激活、单备份回滚、删除非活动版本、磁盘占用统计；
  - 安装进度通过 SSE（`/api/events`）实时推送。
- `tela doctor` 结果映射、能力（flags / 子命令）探测。
- 设置：路径、引擎通道、下载镜像 / 代理、外观、首次启动向导。
- 诊断：支持信息、doctor、日志查看、可脱敏的诊断 zip。
- 原生文件 / 目录选择框（ctypes，无 tkinter）。
- PyInstaller onedir + NSIS 安装包，含版本资源、WebView2 检测、可选内置引擎、卸载保留数据。

## 快速开始（开发）

要求：

- Windows 10/11 x64
- Python 3.12+（开发环境使用 3.14）
- Node.js 18+，pnpm 10+
- Microsoft Edge WebView2 Runtime（Win11 通常已内置）

安装依赖：

```powershell
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt   # pytest
cd web
pnpm install
```

启动后端 + WebView2：

```powershell
python -m app.main
```

前端热更新开发（后端固定 8765，Vite 代理 `/api`）：

```powershell
python -m app.main --no-window --dev --port 8765
cd web
pnpm dev
```

链接本机已有的 tela（只读，不参与版本管理）：

```powershell
python -m app.main --engine-dir "F:\Workspace\tela-windows-x86_64"
```

其他入口：

```powershell
python -m app.main --browser        # 默认浏览器模式
python -m app.main --no-window       # 只跑 API
python -m app.main --smoke-test      # 启动、健康检查、退出
python -m app.main --smoke-test --smoke-out build\smoke.json
```

源码模式的数据目录是仓库下的 `.devdata/`，可用 `TELA_DATA_DIR` 覆盖。

## 构建安装包

```powershell
.\build.ps1                                  # 前端 + 应用 + NSIS 安装包
.\build.ps1 -SkipWeb                         # 复用 web\dist
.\build.ps1 -EngineDir "F:\Workspace\tela-windows-x86_64"  # 内置该 tela 引擎
.\build.ps1 -NoInstaller                     # 只出 dist\TelaDesktop
.\build.ps1 -Clean                           # 清理后重建
```

产物：

- `dist\TelaDesktop\TelaDesktop.exe` —— 免安装目录版
- `dist\TelaDesktop-Setup-<version>.exe` —— NSIS 安装包
- `F:\TelaStudio-发布\...` —— 工作区外的发布副本（便于直接双击安装）

说明：

- `build.ps1` 会校验 `-Version`、`app/__init__.py`、`web/package.json` 三处版本一致，
  并生成 PyInstaller 版本资源 `build\version_info.txt`。
- 不传 `-EngineDir` 时安装包不内置引擎（约 20 MB），首次启动在「设置 → 引擎」下载。
- 传入 `-EngineDir` 时会把整个引擎复制到 `build\payload\engines\tela\versions\<ver>`，
  安装包提供「内置 tela 引擎」可选组件。
- 当前沙箱环境下 makensis 直接从工作区运行会报 mmap / 输出文件错误；构建脚本会把
  NSIS 复制到系统临时目录后运行，产物仍输出到 `dist\`。
- `.nsi` 与 `build.ps1` 保持 UTF-8 with BOM；makensis 的 TEMP 指向工作区外的临时目录。

## 目录与数据

源码：

```text
app/                 FastAPI 后端、引擎管理、窗口/对话框
tests/               pytest（不依赖真实引擎或 GPU）
web/                 React 18 + TypeScript + Vite 前端
  src/               页面、组件、状态、API 客户端
installer/           NSIS 脚本、许可证、版本资源模板
build.ps1            构建流水线
TelaDesktop.spec      PyInstaller 配置
main.py              PyInstaller 入口
```

安装后（按用户安装，`%LOCALAPPDATA%\TelaStudio`）：

```text
TelaDesktop.exe
_internal\           运行时、web/dist
engines\tela\        受管引擎
  versions\<ver>\
  state.json
  .downloads\ .staging\ .trash\
config\              设置、实例锁、能力缓存
  specs\<id>.json    生成工作台草稿
logs\                轮转日志
webview\             WebView2 用户数据
jobs\ library\
```

模型、输出、缓存默认位于用户目录（`~/.tela/models`、`~/.cache/h3`、
`~/tela-output`），不随卸载删除。交互式卸载会询问是否保留
`config / jobs / library / logs`；静默卸载（`Uninstall.exe /S`）没有交互机会，
默认保留这些用户数据。引擎与 WebView 数据始终随应用删除；模型 / 输出 / 缓存始终保留。

## 生成工作台

左侧「生成」（`#/generate`）是 M1-B 交付的工作台，用于把一次渲染请求写清楚：

- **模式**：13 种模式按「核心 / 扩展视频 / 专业工具」分组；P0 模式（角色替换 Ref2VA、
  单图动画 I2V、16.82 MP 静图）已完整接通。切换模式会套用该模式的推荐采样与输出默认值，
  已填写的素材与提示词保留。
- **素材槽**：原生对话框添加图片 / 视频 / 音频，顺序决定 `<Picture 1..N>` / `<Video 1>` /
  `<Audio 1>`；可上移下移、填尺寸修饰（`:0.92mp`、`:512x512`），并显示尺寸、时长与文件大小。
- **提示词**：「六段式」分区编辑与「纯文本」双向同步；分区之前的自由文本会保留不动。
  可以一键插入六段骨架、查看 `<Picture N>` 引用与台词标签计数。
- **参数**：checkpoint / LoRA / 采样 / 输出（帧数会提示吸附、尺寸强制 32 倍数）/
  分部件精度 / 加速与显存 / 专家模式附加 flag。
- **校验**：底部条实时显示阻断、警告、提示数量；「校验详情」列出每条规则号、定位字段与
  一键修复。21 条以上警告与全部阻断都能定位到具体控件。
- **命令预览**：与 `tela` CLI 一致的 argv、展示串、PowerShell 与批处理片段，可复制。
- **草稿**：改动后 1.2 秒自动保存到 `config\specs\<id>.json`；支持另存为与删除。

## 任务队列

工作台的「开始生成」会把当前 Spec 交给 JobRunner 入队，并跳到队列页（`#/queue`）。

- **串行执行**：同一时刻只跑一个渲染任务，避免多个进程抢显存。
- **运行前校验**：入队前再跑一次后端权威校验；有阻断项直接拒绝，并返回具体规则号。
  校验上下文构建失败时**拒绝入队**，不会静默放行。
- **取消**：排队中的任务直接取消；运行中的通过 Windows Job Object 终止整棵进程树，
  超时再退回 `taskkill /T /F`。
- **进度**：只解析引擎明确输出的 `step n/m`、`frame n/m` 或 `NN %`。
  解析不到时只显示运行时长与最近活动，**不伪造百分比**。
- **日志**：stdout 与 stderr 合并写入 `jobs/<id>/run.log`，队列页可过滤、搜索、暂停滚动、复制。
- **失败诊断**：退出码与日志特征映射成中文建议（显存不足、模型缺失、GPU 不支持、
  驱动过旧、ffmpeg 缺失、权重损坏、参数被拒、权限、磁盘满），原始输出可展开。
- **重试**：从失败的 Spec 复制出一个新任务；不覆盖原任务记录。
- **崩溃恢复**：应用重启时，`running` 但进程已消失的任务标记为 `interrupted`，不自动重跑。

产物文件会记录在任务的 `artifacts` 里；结果预览与作品库索引在 M1-D 提供。

## 引擎更新与回滚

- 激活新版本时，旧的活动版本自动成为唯一备份。
- 回滚交换 active / backup 指针；再次回滚可切回。
- 安装失败（下载、校验、解压、`--version` 冒烟）不会改变当前活动版本。
- 更新包缓存在 `engines\tela\.downloads`：重试时按文件大小与 SHA256 复用，不再重新下载；
  安装并激活成功后自动删除。设置 `TELA_KEEP_ENGINE_ZIP=1` 可保留安装包。
- 解压后的文件移动遇到杀毒软件 / 索引服务短暂占用时会自动重试；
  若持续失败，当前版本不受影响，安装包仍在缓存中，可直接重试。
- 外部链接引擎（`--engine-dir`）标记为 `source=linked`，只读，禁用安装 / 删除。

## API 概览

同源 REST，除 `/api/health` 外都需要会话 Cookie 或 `X-Tela-Token`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/bootstrap` | 首屏聚合数据（硬件、引擎、设置、doctor） |
| GET | `/api/system/hardware` | 硬件检测（`?refresh=1` 强制刷新） |
| GET | `/api/system/doctor` | 引擎 doctor（`?refresh=1`） |
| GET | `/api/engine` | 引擎状态 + 安装进度 |
| POST | `/api/engine/check` | 检查 GitHub Release |
| POST | `/api/engine/install` | 安装 `{version}` 或 `{zipPath}` |
| POST | `/api/engine/install/cancel` | 取消当前安装 |
| POST | `/api/engine/activate` | 激活 `{version}` |
| POST | `/api/engine/rollback` | 回滚到备份 |
| POST | `/api/engine/verify` | 校验 `{version?}` |
| DELETE | `/api/engine/versions/{version}` | 删除非活动版本 |
| GET | `/api/engine/capabilities` | flags / 子命令 |
| GET | `/api/spec/modes` | 生成模式元数据与默认输出类型 |
| GET | `/api/spec/defaults?mode=` | 指定模式的默认 Spec |
| POST | `/api/spec/normalize` | 归一化 Spec，返回自动吸附提示 |
| POST | `/api/validate` | 27 条硬约束校验（后端权威） |
| POST | `/api/command/preview` | 生成 argv、展示串、`.ps1` / `.bat` |
| POST | `/api/command/export` | 导出可执行脚本 `{ spec \| jobId, format: ps1\|bat, path }`，并把提示词写成同名 `.prompt.txt` |
| GET | `/api/models` | 模型目录扫描（缓存 10 秒） |
| POST | `/api/models/scan` | 强制刷新模型扫描 |
| GET | `/api/specs` | 草稿列表 |
| GET/PUT/DELETE | `/api/specs/{id}` | 草稿读取 / 归一化保存 / 删除 |
| POST | `/api/media/probe` | 素材探测（类型、尺寸、时长） |
| GET | `/api/media/preview?path=` | 白名单内媒体流（图片 / 视频 / 音频） |
| POST | `/api/jobs` | 校验通过后入队，返回 `{ job }` |
| POST | `/api/jobs/batch` | 同一 Spec 按递增 seed 批量入队（≤50），返回 `{ jobs }` |
| GET | `/api/jobs?status=&limit=` | 队列列表（可按状态过滤） |
| GET | `/api/jobs/{id}` | 任务详情（含 spec、argv、诊断） |
| GET | `/api/jobs/{id}/logs?after=&limit=` | 增量日志分页 |
| POST | `/api/jobs/{id}/cancel` | 取消排队中或运行中的任务（终止进程树） |
| POST | `/api/jobs/{id}/retry` | 复制为新任务重跑 |
| POST | `/api/jobs/{id}/reveal` | 在资源管理器中定位产物 |
| DELETE | `/api/jobs/{id}` | 删除已结束的任务记录（不动产物文件） |
| GET | `/api/library?query=&kind=&mode=&favorite=&sort=&limit=&offset=&refresh=` | 作品库列表（自动索引输出目录与任务产物） |
| GET | `/api/library/{id}` | 作品详情（尺寸、时长、模型、seed、argv、路径） |
| PATCH | `/api/library/{id}` | 更新收藏 / 标签 |
| DELETE | `/api/library/{id}?delete_file=` | 移除索引；`delete_file=1` 连磁盘文件一起删 |
| POST | `/api/library/scan` | 重新扫描输出目录 |
| GET | `/api/library/{id}/spec` | 取该作品的归一化 Spec（一键复现） |
| GET | `/api/files/stream?path=` | 支持 Range 的文件流（只放行索引内路径） |
| GET | `/api/files/thumb?path=&size=` | 磁盘缓存的缩略图（非图片返回 415） |
| GET | `/api/files/meta?path=` | 单文件探测（类型、尺寸、时长） |
| GET/PUT | `/api/settings` | 读取 / 深合并设置 |
| POST | `/api/fs/pick`、`probe`、`reveal`、`open` | 原生文件操作 |
| POST | `/api/system/diagnostics` | 生成诊断 zip |
| GET | `/api/logs/tail` | 日志尾部 |
| GET | `/api/events` | SSE 事件流 |

## 测试

```powershell
python -m pytest -q
```

测试使用假的 `tela.exe` 与 monkeypatch 的 `run_capture`，不需要下载 600 MB 引擎，
也不需要 GPU：

- 引擎安装 / 升级 / 单备份回滚 / 删除保护 / 外部只读；
- zip 路径穿越、绝对路径、符号链接拒绝；
- 设置深合并、API 鉴权、bootstrap 形状、诊断 zip、SPA 托管。

## 启动失败排查

窗口版没有控制台，启动失败时按以下顺序排查：

- 应用日志：`<数据目录>\logs\app-YYYY-MM-DD.log`（安装版数据目录即安装目录）。
- 未捕获异常：`%TEMP%\TelaStudio-crash.log`。
- 以 `TelaDesktop.exe --no-window --dev` 运行可看到控制台输出；`--browser` 可绕过 WebView2。
- 若提示 WebView2 不可用，安装 WebView2 Runtime 或使用 `--browser` 模式。

## 已知限制 / 下一步

- M0 页面中生成、队列、作品库、素材、工具、服务为占位。
- 安装包与 exe 尚未签名，Windows SmartScreen 可能提示；正式发布需 Authenticode。
- WebView2 缺失时安装器可带离线包自动安装（把
  `MicrosoftEdgeWebView2Setup.exe` 放入 `installer\assets\`），否则提示下载并以
  `--browser` 兜底。
- 引擎 release 资产名按 `*windows-x86_64.zip` 识别；`SHA256SUMS.txt` 可选。
