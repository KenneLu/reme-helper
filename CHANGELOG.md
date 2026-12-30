# 更新记录

本工具的开发记录（中文）。面向使用者的入口文档见 [中文 README](README.zh-CN.md) / [English README](README.md)；
把客户端接入 ReMe 的步骤见 `docs/zh/setup.md`（也可在应用里「阅读接入文档」）。

## 1.2.32

- **修复关闭 `Auto Dream` 或 `Auto Resource` 后仍残留对应 `file_catalog` 导致优雅退场回写旧检查点**：`generate_mode_config()` 此前在基础模式或自定义模式中移除了 `dream_cron` / `auto_dream` 与 `resource_watch_loop` / `auto_resource`，但未同步清理 `components.file_catalog` 下已无任务引用的 `dream` 与 `resource` 项；由于 ReMe 的 `BaseFileCatalog._close()` 会在服务优雅退出时把内存中的旧清单无条件写回磁盘，代理做梦写入的新 `dream.jsonl.zst` 进度存在被旧内存快照覆盖的风险。现改为按功能开关同步剔除未启用的 `dream` / `resource` 清单（保留 `default`、`digest`、`proactive` 核心清单，重新开启对应功能时自动恢复），并补充结构与单测回归断言。

## 1.2.31

- **公共模板升级至 `diy-tool-kit v1.1.2`（更新防限频抗勿扰 + 单源打包 + 本地真包 OTA 预演与预检）**：
  - 托盘与启动更新检查透传 `lang` 与 `log`（享受模板 `ETag` 304 免扣配额、限频冷却短路与公开页面兜底）；`tray_check_helper_update` 接入 `update_ui 1.3.0` 单飞防重入、保留结构化错误字段（消除双重前缀）并经 `ui_dialog` 提供错误/限频/勿扰可见兜底；
  - `release.bat` 升级至模板统一预检发版脚本；`.github/workflows/release.yml` 切换为模板单源打包 `package_release.py`（`--layout nested`）并纳入第一档本地真包 OTA 预演与 PowerShell 退出码守卫；测试与构建注入 `DIY_TOOL_NO_DIALOG=1`。

## 1.2.30

- **统一 OpenSSH 反向隧道编排与主机发现导入（接入 `diy-tool-kit v1.0.1`）**：升级 `src/template` 借条至 `diy-tool-kit v1.0.1`（`tunnel_kit 0.4.0` / `tunnel_ui 1.1.0` / `icons 2.2.0`），将多目标 SSH 反向隧道收敛至 `TunnelManager`（全路径系统 `ssh.exe`、`POST /health_check` 远端链路探活、防抖与指数退避自愈、逐参数精确匹配停止收养隧道及 `stderr` 首行错误采集），支持扫描 `~/.ssh` 私钥与 OpenSSH Agent，并新增从 `~/.ssh/config` 自动发现、并发免密测试与一键导入可连接主机能力。
- **设置页第 7 节嵌入统一 `TunnelTabFrame` 与托盘子菜单收敛**：设置页「ssh 隧道目标」改为直接内嵌 `tunnel_ui.TunnelTabFrame`（6 列状态/密钥总览表、工具条新增「发现 SSH 主机…」与「立即检测」、双列内联编辑与即时连断，改动即时生效无需重启 ReMe 服务，并原生适配深/浅色主题与中英双语，关闭窗口时在 UI 线程清理 `tk.Variable` 引用杜绝退出析构竞态）；托盘「ssh 目标」子菜单切换为 `tunnel_ui.build_tunnel_menu_items` 并收敛原顶层 3 项隧道操作（保留「ReMe 设置…」与「打开 ReMe Studio」双默认粗体项及顶层「状态刷新间隔」），托盘签名并入 `menu_signature_part`。
- **原分辨率 16px–64px 托盘状态图与右下角隧道角标**：`src/icon_pipeline.py` 与 `src/app_params.py` 切换为 2 参尺寸感知绘制器 + `template.icons.tunnel_badge_artist` / `draw_tunnel_badge`，在 16px–64px 原分辨率绘制清晰「R」字形与高对比亮黄白边右下角角标并重生成全套 `resources/icons/` 状态帧；同步更新 `docs/{zh,en}/setup.md`、双语 README 与全套回归单测。

## 1.2.29

- **修复设置页「上次整理」把 18:00 主动兴趣刷新误报为做梦产物**：ReMe 0.4.1.13+ 起 `daily/*/interests.yaml` 由 `proactive_refresh` 管道独占（每天 18:00 定时写入），不再属于 Auto Dream；旧逻辑在 `last_dream_summary()` 中仍把 `daily/*/interests.yaml` 当成做梦产物，导致每天 18:03 后覆盖真实做梦日志并误报「来自 workspace 产物（日志中的记录更旧，应为外部服务所做）」。现改为仅以 Auto Dream 独占的检查点目录 `workspace/metadata/file_catalog/dream.jsonl.zst` 作为日志缺失或外部服务做梦时的兜底依据，彻底隔离 `interests.yaml` 与 `proactive.jsonl.zst`。
- **修复长运行日志超过 20,000 行截断做梦记录并优化读取耗时**：`last_dream_summary()` 与 `dream_runs_from_log()` 改为按修改时间倒序流式扫描完整日志（默认不再按尾部 20,000 行截断，并在命中最新做梦记录后跳过早于该记录超过 1 天的历史日志），既避免长运行服务的健康检查日志把上次做梦记录顶出窗口，又将界面刷新读取耗时压至几十毫秒内；同步修正手动执行 `auto_dream` 确认弹窗及中英文词条中残留的 `interests.yaml` 表述。

## 1.2.28

- **稳态健康监控防抖**：放宽稳态健康探测超时至 10 秒，并对已在线态增加连续 3 次失败防抖（单次成功即清零、进程退出或显式停服立即切换状态），解决高负载下 `/health_check` 慢响应引起的托盘图标反复闪烁。

- **明文密钥彻底禁入 `config.json` 与原子持久化**：`load_config()`、`commit_draft()`、`save_config()` 与出厂配置模板均剥离 `llm.api_key` / `embedding.api_key`（密钥仅存 `.env`）；设置页改用独立脏标记追踪密钥输入，保存后输入框重置回定长占位符；`save_config()` 改接 `template.config_kit.save_json_config` 实现带锁自动建父目录与同目录临时文件 `os.replace` 原子落盘，并在落盘前拦截任何明文 `api_key`。
- **全功能模式遵循 MCP 暴露白名单**：`generate_full_config()` 读取并校验自定义 MCP 工具白名单后写入 `service.jobs`，与自定义模式保持一致。
- **在线更新入口安全加固**：托盘菜单项、`run_helper_update()` 与 `--helper-update` 均校验打包态（源码态拒绝覆盖）；增加防重入锁、将缺失版本号时的更新检查迁出托盘回调线程，检查失败时保留已发现的新版本状态，并在无托盘句柄选择立即更新时主动退出释放文件占用。
- **退出确认框与后台状态机稳定性修复**：取消退出确认模态对话框的 60 秒固定超时、迁出托盘回调线程并防重复点击；`start_ui_thread()` 统一等待就绪事件；`shutdown_tray()` 先停止托盘并短暂等待消息循环退出再清理退出；`stop_service(only_attached=True)` 在托管进程存活但端口未就绪时仍终止进程树并关闭日志句柄；`refresh_service_state()` 避让启停过渡态并在托管进程退出后清理日志句柄；`monitor_loop()` 增加顶层异常兜底。
- **SSH 隧道自愈、设置保存异步化与配置/捕获脚本加固**：`start_tunnel()` 失败清理不再清零 `TUNNEL_WANTED`，确认就绪后再登记连接状态，支持远端恢复后自动重连；设置页保存迁出界面线程并持 `ACTION_LOCK` 执行，单台远端不可达不再引发整批配置与服务回滚，回滚时同步重建旧模式配置；支持 `.venv` 与 `venv` 自动识别；保留用户显式清空的 `targets: []`；`write_env_values()` 拦截换行字符；`ssh_command()` 消除重复 `-p` 并在连接目标前补 `--`；三份捕获脚本改为原子改名消费队列、为 `fetch` 增加超时并在单批截断后重新入队剩余消息；补齐开机自启异常处理并移除冗余界面翻译分支。
- **模板能力接线、构建、CI、测试隔离与文档整理**：参数卡补齐 `AUTOSTART_TARGET = "runtime"`；重复启动 `show.request` 改接模板 `tray_kit` 公共接口（修复冷启动首次双击无法唤出设置页及跨线程界面检查）；启动期接入 `temp_kit.sweep()` 与自定义更新暂存目录清理；`scripts/build.bat` 修复测试失败未中止打包、补齐发布根目录 `CHANGELOG.md` 与 `LICENSE`、运行实例守卫与本地 OTA 校验、`release.bat` 改为两步式版本解析；CI 改为动态全跑 `tests/test_*.py` 并注入隔离目录；`seed_config()` 补调 `migrate_log_dir()` 自动迁移旧 `log\` 目录；移除过时文档并校准 README。

## 1.2.27

- **修复设置页 API Key 输入框占位符残留与「显示」按钮被遮盖（VERSION 1.2.26 → 1.2.27）**（2026-11-30）：① `install_key_field` 此前只在可打印按键与严格 40 个 `*` 占位符上粘贴时清空占位符，`BackSpace` / `Delete` / `<<Cut>>` 未拦截——按一下退格只会删掉 1 个 `*`，余下 39 个 `*` 与后续粘贴的新 Key 拼在一起导致测试连接报 401；现改为在占位符状态下按 `BackSpace` / `Delete` / `<<Cut>>` 整段清空，且获焦时全选占位符；② LLM 与 Embedding 的「显示」复选框此前与右侧提示语同占 `column=2`，被 `inline_hint` 完全遮盖导致无法查看实际输入内容；现将输入框与「显示」复选框放入同一行子容器（`column=1`），提示语仍在 `column=2`，不再重叠；③ `refresh_models` / `run_test` / `run_emb_test` 改为在主线程先捕获 `base_url` / `model` / `api_key` / `thinking` 再提交后台线程，避免跨线程读取 Tk 变量。回归：`tests/test_key_field.py` 补齐 `BackSpace` / `Delete` / `<<Cut>>` / `<<Paste>>` 清占位符及 LLM/Embedding「显示」按钮无遮挡几何断言（40/40 通过），全量测试套件通过。

## 1.2.26

- **修复启动误杀健康服务：放宽单次探测 + 超时先复核再终止（VERSION 1.2.25 → 1.2.26）**（2026-11-23，用户现场）：`start_service` 的 `wait_for_health(True, 35)` 把**单次**探测超时压到 1.5s（`probe_health` 自身默认 3.0s，全项目仅此一处收紧），超时后**直接** `terminate_process_tree`。ReMe 冷启动要重建索引（现场 `InitChangesStep` 报 `modified=1`、`Applying modified batch … estimated_bytes=193776`，随后 dump chunks / BM25 / file_graph），期间 `POST /health_check` 的响应被拖到 1.5s 边缘甚至更久 → 启动 worker 每轮都耗尽超时（实测请求间隔恒为 2s = 1.5s 超时 + 0.5s 间隔）→ 35s 窗口一到就把**健康进程**杀掉。现场证据：2026-11-23 09:16:12 那次启动，ReMe 侧 `09:16:13` 就绪、`09:16:15–09:16:43` 共 **16 条** `[HealthCheckStep] health collected` 且全部 `healthy: True`（其中 `09:16:26` 那条可判定来自监控线程——helper 同刻记 `starting -> running`），helper 仍在 `09:16:44` 报「启动后健康检查失败」并终止；08:40 那次因索引已是最新（`file_store:default is up to date`）负载轻，第 20 秒左右侥幸探到一次才成功——同一份代码的间歇性失败（11-20 15:42 也出现过）。修法：① `wait_for_health` 增加 `probe_timeout` 形参，启动走 `START_PROBE_TIMEOUT=3.0`（原 1.5 是根因：监控线程的 3s 探测在同一时段成功，服务端延迟落在 (1.5, 3]），**窗口维持 35s 不延长**（现场 3s 探测在等待开始后约 17s 即成功，延长窗口只会把失败判定一起拖长），停止流程显式传 `STOP_PROBE_TIMEOUT=1.5` 保持原来的快停语义；② 新增 `confirm_start_after_timeout()`：窗口耗尽后先复核「进程还活着 + 此刻探得到」（独立预算 `CONFIRM_PROBE_TIMEOUT=5.0`，比常规探测更保守，因为这一步决定要不要杀进程），成立则记 `ReMe slow start: healthy only on the timeout re-check` 并按成功继续；**退出请求（`STOP_EVENT`）优先**——命中时不走复核，直接终止刚起的进程、置 `stopped`、返回「应用正在退出，已取消启动 ReMe」，避免退出过程中报「ReMe 已启动」、写 running、还去起隧道；③ 探测依据改为 `threading.local()` + `last_probe_detail()`（启动 worker 与监控线程并发探测时不串台），失败日志同时打印 `process_alive` 与当前线程最近一次探测依据（正常是 `status=… success=… answer=…`，异常是「类型 + 超时值」）。**注意：用户可见的失败气泡文案未变**，仍是「启动后健康检查失败，请查看 {log}」，新增的 `probe=` 只在 helper 日志里——这是本版留下的已知体验缺口。顺带加固 `probe_health`：`response.status` 移进 `with` 内读取（语义上让「响应到手」与「取状态码」同处一段生命周期；`HTTPResponse.status` 关连接后其实仍可读，这里不是修 UB）；`except` 放宽到 `Exception`——`http.client.IncompleteRead` / `BadStatusLine` 等 `HTTPException` 既不是 `OSError` 也不是 `ValueError`，实测截断的 chunked 响应会抛它，逃出去会弄死没有兜底的 `monitor_loop`，托盘状态从此冻结；`metadata`/`health` 非 dict 与响应体非 object 时安全返回 False（原先会抛 `AttributeError`，后果同样是打断监控线程，而不是启动线程——`run_action` 有 `except Exception`）。代价与边界：最坏失败判定仍是 35s（窗口未延长），复核最多 +5s；启动窗口内用户点「停止」仍会得到「正在执行另一项操作」（`ACTION_LOCK` 语义未变），本版没有解决。回归：重写 `tests/test_start_health_window.py`（单元层六项 + **集成层**三项走真 `start_service` + `stop_service` 一项），经变异验证——把复核整段改成 `if False:`、或把停止流程的 `STOP_PROBE_TIMEOUT` 去掉，两处都会让套件变红；CI `tests.yml` 已登记该 step（此前 `tests.yml` 是逐套件列举，新文件不会自动进入）。`tests/test_helper.py` 的退出竞态断言（`wait_for_health(True, 35) is False`）语义不变。

## 1.2.25

- **适配 ReMe 0.4.2.3**（2026-11-18）：`SUPPORTED_REME_VERSION` 0.4.2.1 → **0.4.2.3**、`AGENTSCOPE_PIN_FALLBACK` 2.0.10 → **2.0.11**；CI（`.github/actions/setup-reme/action.yml` 的 `REME_VERSION`、`.github/workflows/tests.yml` 注释/步骤名）同步到 0.4.2.3；README 双语更新 ReMe 版本表述、删改「0.4.2.2 尚未发布」句，并修正 helper `VERSION` 漂移（1.2.23 → 1.2.24，与 `src/main.py` 一致）。适配内容：① EXPOSE 追加 5 个新 job（`session_read/session_status/session_append`、`job_status`、`dashscope_search`），全部进 `EXPOSE_DEFAULT_OFF`（`session_append` 标「慎开」），补 LABELS/INFO/NOTES 与 locales 双语；② `custom_job_removals()` 加 `mode` 形参（模块私有），`agent_wrapper` 被 pop（minimal，或 custom 且无 LLM）时一并移除 `session_*`，调用点与测试同步；③ 凭据处理扩到 `components.codex_app_server.default`（api_key/base_url）、`.oauth`（codex_home，读 `CODEX_HOME`）与 `jobs.dashscope_search.steps[0].api_key`，`generate_full_config` 补 deep-copy `codex_app_server`；④ 新增 `tests/test_config_structure.py`（内置上游 v0.4.2.3 `default.yaml` 快照夹具，结构等价 + 凭据不被 int 化 + 白名单规则），挂进 CI（`build.bat` 走 `tests\test_*.py` glob 自动纳入）。`CODEX_HOME` 的 `.env` 登记放 Wave 3.3；`CODEX_OAUTH_MODEL_NAME` 是否进设置页记入执行文档未来规划。

## Unreleased

- Documentation directory renamed from `doc/` to `docs/`; runtime document lookup and release packaging follow the new path.
- **CI-only hotfix for the 1.2.15 release gate（VERSION 1.2.15 → 1.2.16）**（2026-10-20）：`tests/test_single_instance.py` 断言托盘气泡中文文案「已在运行」，但 GitHub Actions 运行器的 Windows UI 语言是英文，本地化后的气泡是英文 → tag 构建的测试门禁红（本地 zh-CN 机器是绿的）。修法：测试在断言前显式 `i18n.init("zh")` 钉死界面语言；产品本地化本身仍由 `test_i18n` / `test_en_mode` 覆盖。无运行行为变化。
- **设置页/提示语中英文空格全量修正 + i18n 空格门禁（VERSION 1.2.14 → 1.2.15）**（2026-10-20）：托盘菜单之外的用户可见文案按「汉字与拉丁字母/英文词之间留一个半角空格」统一清理（`src/main.py` + `locales/zh.json` **逐条同步**——i18n 是「中文原文→键」反查，两边不同步会漏翻）：`src/main.py` 38 个整句/表头字面量（设置页 FEATURES 的 effect/impact：daily / Claude Code / resource / digest / Agent / unit / token / Embedding / API / LLM / Web / MCP / Job；SSH 隧道目标对话框、表头与校验错误：ssh / SSH / VM / IP；ReMe 启停/版本/目录/官方 default 配置的提示与错误；「ReMe 已停止」状态文案）+ 7 个 f-string 错误前缀 + 4 处「变量紧贴中文」的运行时拼接（目标名与「隧道已经连接/已连接/连接失败」、日志路径与「请查看」）+ 1 处引用设置项名的 docstring；`locales/zh.json` 46 条值同步（其中 3 条只被键引用的词条无源码字面量）。`ssh 目标` 按 1.2.11 用户要求保留小写；URL/路径/命令/占位符原样，数字与中文单位不强制（仅「默认最多 5 个 unit」随该词条按仓库既有「30 分钟」写法补齐）。en 表不动（英文自然写法，粘连 0 处）。词表顺带删掉 2 条与主键同值同义、无调用点的孤儿重键（`open_workspace_2`、`reme_folder_does_not_exist_2`）——否则主键加空格后会撞「中文值唯一」约束。`tests/test_i18n.py` 新增机械门禁「中文词表值里汉字与拉丁字母之间都有空格」：白名单在测试内逐条列明（URL / Windows 与 POSIX 路径 / printf 占位符 / format 占位符 / 命令行参数），整条词条白名单当前为空；旧词表命中 46、新词表 0（先红后绿）。VERSION 1.2.14 → 1.2.15；README 双语版本事实同步。
- **设置页输入即时识别 + 重复启动优雅化（VERSION 1.2.13 → 1.2.14）**（2026-10-20）：① 设置页所有可编辑控件（Base URL / 模型 / Key / max_tokens / thinking / 档位 / Embedding 字段 / 整理参数 / 根目录 / 功能开关 / MCP 勾选）加 `trace_add("write")` → 150 ms 去抖 → `collect_widgets(); refresh_state()`，输入过程中「未保存改动」计数、悬浮明细与保存/放弃按钮即时更新；密钥字段同步进草稿（`api_key`），改动计入待保存且明细按既有掩码显示 `•`（不泄漏明文）；`refresh_state` 不回写变量，trace 只调度一次，无递归。② 重复启动：第二实例检测到已有实例时**不再弹任何模态框**——写 `show.request`（用户数据根，与 quit.request 同机制）后静默 `return 0`；常驻实例 `quit_watch_loop` 同时轮询该文件（quit.request 优先），发现即删除并 `show_settings()`（已开则前置），窗口不可用时退化为 `TRAY_ICON.notify` 气泡「ReMe 助手已在运行」；`warn_duplicate_instance()` 保留为异常兜底。新增 `tests/test_single_instance.py`（第二实例静默+写请求、常驻消费→设置页、UI 不可用→气泡、无请求/无 UI 不抛），`tests/test_settings_ui.py` 新增「输入即时识别」步骤（文本改动计数、明细、footer/保存按钮、密钥掩码、清空归零）。两个测试均挂进 scripts/build.bat 与 CI tests.yml。
- **Studio 主默认 + 设置页同粗体 + 控制台改名设置（VERSION 1.2.12 → 1.2.13）**（2026-10-19）：用户拍板方案 A——「打开 ReMe Studio」使用频率更高，作为主默认动作（双击托盘图标打开 Studio），「ReMe 设置…」（原「ReMe 控制台…」）也显示粗体。Windows 的 `InsertMenuItem` 只接受一个 `MFS_DEFAULT`（1.2.11 的双默认直接插会 WinError 87），新增工具侧 `install_double_default_workaround()`：包一层 `pystray._util.win32.InsertMenuItem`，原调用失败且该项要 default 时，去掉状态位按原位置插入 → `SetMenuItemInfo` 补 `MFS_DEFAULT`（可能返回 FALSE 但状态位已置位）→ `GetMenuItemInfo` 复核；任何异常都退化为「该项不粗体」而菜单保持可用。菜单改用工具侧 `TrayMenu`，其 `__call__` 显式优先 Studio（否则 pystray 会按 items 顺序取到更靠前的设置项），双击行为由单测锁定。措辞：菜单「ReMe 控制台…」→「ReMe 设置…」（en `ReMe Settings…`）、窗口标题「 · 控制台」→「 · 设置」、用户可见的「控制台说明/控制台无法打开/在控制台里…」统一改为「设置说明/设置页无法打开/在设置页里…」；locales 中英词条值、guide.py 内置说明、README、docs/zh+en 同步。`tests/test_tray_menu.py` 更新：两个 default（设置页 + Studio）、双击解析 = Studio、`ctypes` 直接建 Win32 菜单机械验证两个 item 的 `fState` 都含 `MFS_DEFAULT`。
- **回退双粗体：恢复单默认项（VERSION 1.2.11 → 1.2.12，保留空格文案）**（2026-10-19）：1.2.11 给「打开 ReMe Studio」也加了 `default=True` 想做双粗体，现场验证 Windows `InsertMenuItem` **只接受一个 MFS_DEFAULT 项**——插入第二个默认项返回 0（ERROR_INVALID_PARAMETER），后果是托盘图标能亮但右键菜单创建失败、报 `WinError 87 参数错误`。回退：去掉 Studio 的 `default=True`，恢复仅「ReMe 控制台…」一个默认项（双击行为不变）；1.2.11 的全部中英文空格文案**保留**。`tests/test_tray_menu.py` 改为断言「恰好 1 个 default = 控制台、Studio 存在但非 default」，文案断言不变；docs/zh+en 去掉「Studio 也以粗体显示」的表述。粗体替代方案（Studio 改唯一默认 / 符号强调 / 接受现状）待用户定，不在本版实现。
- **托盘菜单文案微调（VERSION 1.2.10 → 1.2.11）**（2026-10-19）：中英文之间统一留空格——`启动ReMe`→`启动 ReMe`、`停止ReMe`→`停止 ReMe`、`重启ReMe`→`重启 ReMe`、`打开ReMe Studio`→`打开 ReMe Studio`、`启动全部ssh 隧道`→`启动全部 ssh 隧道`、`停止全部ssh 隧道`→`停止全部 ssh 隧道`、`ReMe启动后启动隧道`→`ReMe 启动后启动隧道`、`启动工具时启动ReMe`→`启动工具时启动 ReMe`，以及菜单状态/版本行 `ReMe状态：`/`ReMe版本：`/`ReMe助手版本：` 同步加空格（zh 词条值同步；`ssh 目标` 保留现状）。「打开 ReMe Studio」加 `default=True`（Windows 用 MFS_DEFAULT 状态位渲染粗体，与「ReMe 控制台…」同为粗体）；控制台项保持在前，pystray 双击仍取第一个 default = 控制台。新增 `tests/test_tray_menu.py`（粘连文案缺失/新文案存在、恰好两个 default、顺序控制台在前、中英两种语言都成立），挂进 `scripts/build.bat` 与 CI `tests.yml`；docs/zh+en 菜单说明注明 Studio 也以粗体显示。
- **启动热修 2：托盘创建失败给可读提示 + 补 traceback 导入（VERSION 1.2.9 → 1.2.10）**（2026-10-19）：用户实测安装态 1.2.9 在受限环境启动仍崩——pystray 创建托盘窗口抛 `PermissionError: [WinError 5] 拒绝访问`，且顶层 except 引用了未导入的 `traceback` → `NameError` 把真实错误吞掉。修复：① 顶部 `import traceback`；② 托盘 `run()` 改「3 次重试、1s/2s 退避、每次新 Icon」，最终失败抛 `TrayStartupError`，顶层统一处理：best-effort 写崩溃日志（LOG_DIR→DIAG_LOG_DIR→%TEMP%）+ `MessageBoxW` 显示可读提示（「无法创建系统托盘图标（拒绝访问）……请从文件资源管理器直接双击启动……」）+ 退出码 2；③ 日志初始化失败原因记入 `LOG_INIT_ERROR`，托盘也失败时文案补「日志目录也不可写（可能被受限环境启动）」；无头入口（--smoke 等）只写 stderr 不弹窗；④ `MessageBoxW` 调用自身 try/except，绝不二次抛。新增 `tests/test_startup_guard.py`（traceback 模块级可用、fake Icon 重试 3 次/退避 1s2s/最终 TrayStartupError、可读文案、MessageBoxW 与多落点日志兜底不抛、无头模式不弹窗），挂进 `scripts/build.bat` 与 CI `tests.yml`。
- **启动热修：日志初始化失败不再崩启动（VERSION 1.2.8 → 1.2.9）**（2026-10-19）：用户启动安装态 1.2.8 时因日志文件被另一实例/升级窗口占用，`main.py` 模块级 `log, open_log_dir = make_logger(LOG_DIR)` 的两次 handler 尝试均失败、异常直接抛到模块导入 → PyInstaller 启动即崩。改为 try/except：失败时退化为无操作闭包（`log(*parts)` 保持 print 形态、`open_log_dir()` 无操作），并向 stderr 打一条 `log init failed: <原因>` 信号；托盘/配置等主流程不再被日志拖死。新增 `tests/test_log_failopen.py`：子进程 import main，把数据区真实 `log` 路径预创建成普通文件，断言 exit=0、无 Traceback、有失败信号、兜底闭包可变参调用不抛；挂进 `scripts/build.bat` 与 CI `tests.yml`。无其它行为变化。
- **适配 ReMe 0.4.1.13（完整档；VERSION 1.2.7 → 1.2.8）**（2026-10-19）：`SUPPORTED_REME_VERSION` 0.4.1.11 → **0.4.1.13**。按 0.4.1.13 的 default.yaml 实测适配：① job 改名 `proactive` → `proactive_read`（EXPOSE 分组/标签/信息/`custom_job_removals()`/注释全部同步；功能开关键不变）；② 新增 `proactive_refresh`（backend=base 但 `enable_serve: false`，靠调度跑、不对外服务）——`is_servable()` 增加「显式 `enable_serve: false` 一律不可服务」判定，避免被误当可服务写进 MCP 白名单而让 ReMe `add_jobs()` raise；③ 新增 `list_tags`（backend=base、可服务、只读）加入「检索与浏览」组（等级「可选」，说明=列出活跃标签与文件数），`proactive_refresh_cron` 由既有 cron 规则排除；④ 升级提示词里的 agentscope pin 改由 `agentscope_pin()` 动态读取 ReMe venv 已装版本（回退 `2.0.9`），并同步 locales 词条；⑤ 新增 `tests/test_expose_jobs.py`（`is_servable(enable_serve:false)`、改名后分组/removals、`list_tags` 候选与 tier/label/info，含真安装表弱断言）。无冻结产物/ReMe 安装改动（升级由 Lead 执行）。
- **模板件拷贝改 git submodule 借条 + 参数卡（Wave 2，2026-10-19）**：`src/template/` 下的 11 个家族模块副本摘除，改为 `git submodule add https://github.com/KenneLu/my-diy-tool-template.git src/template`，钉 kit commit `c600cec`（家族模块只有一份来源）。工具差异参数搬入工具自持的 `src/app_params.py`，由 `template.appconfig` 运行时 `try: import app_params` 覆盖；**专有键 `SUPPORTED_REME_VERSION = "0.4.1.11"` 由本卡持有**（kit 参数卡不覆盖专有键），`main.py` 的 import 拆为「`APP_NAME, APP_ID` 仍来自 `template.appconfig`」+「`SUPPORTED_REME_VERSION` 来自 `app_params`」，L7366 的「单一真源」一致性校验改为对 `app_params` 同一取值校验（注释说明保留语义）；`tests/test_reme_version_pin.py` 的解析路径同步改为 `app_params`。`VERSION` 不入卡（单一事实源仍是 `src/main.py`）。`scripts/build.bat`：删除随拷贝模式退休的 `conformance_check.py` temp-leak 段（含 `build\_tmpbase.txt` 相关），保留 `sync_check.py` 借条检查。CI：`.github/workflows/tests.yml` 与 `release.yml` 的 checkout 改为 `submodules: recursive`（借条模式下裸 checkout 的测试/构建必红）。无运行时行为变化。

## 1.2.23

- **更新模板引用到 diy-tool-kit 55f627e + 取消 ui_call 固定业务超时**（2026-11-05）：模板侧确立「模态下载对话框不得加固定业务超时」约定（`update_ui` docstring/README + `ota_test` 断言加固）；reme-helper 侧把 `ui_call` 默认超时改为 `None`（无限等），并给非用户节拍的调用（`console_widgets`/`console_texts`/退出确认）显式传超时，防 UI 线程真死时门禁/退出 fail-open 永久挂死。起因：1.2.22 OTA 下载 17.5MB 超过旧的 20s 固定超时 → 误报「UI 线程没响应」→ 调用方提前退出 → 对话框成孤儿 → 点【立即更新】无人接收。新增 `tests/test_ui_call.py`（universal rule：只钉行为、不钉代码结构）并接进 `build.bat` 与 CI（门禁节 17 → 18，测试 19 → 20）。验证：全量 20/20 全绿，并经红队四轮对抗复审（含变异测试）。

## 1.2.22

- **适配 ReMe 0.4.2.1（VERSION 1.2.21 → 1.2.22）**（2026-11-05）：`SUPPORTED_REME_VERSION` 0.4.1.13 → **0.4.2.1**（用户 2026-09-19 定的固定策略下首次推进）。逐字复核 0.4.2.1 的 default.yaml：job 表与 0.4.1.13 **完全一致**（无新增 / 删除 / 改名），只有增量字段变化（`watch_mode: awatch`、`auto_memory.request_id` 与 `include_images` 描述、`daily_list` 日期范围 / 分页、`search.min_score` 描述、注释掉的 `as_decision_model`）。据此分三类处理：① `EXPOSE_JOB_GROUPS` / `EXPOSE_JOB_LABELS` / `EXPOSE_DEFAULT_OFF` / `custom_job_removals()` / `servable_job_names()` **无需改动**（job 名与分组不变）；② `EXPOSE_JOB_INFO["daily_list"]` 描述按 0.4.2.1 新行为更新（默认列今天、可选日期范围与分页），`locales` zh/en 词条同步；③ `is_servable()` 补齐 `enabled` 判定，并用 `not spec.get(..., True)` 与 `base_service.add_jobs()` 的 `not job.enabled or not job.enable_serve` 完全等价（`0` / `None` 也算关闭；当前 default.yaml 无 `enabled: false` 的 job，属潜在缺口而非现行 bug）。依赖与文档同步：`AGENTSCOPE_PIN_FALLBACK` 2.0.9 → **2.0.10**（0.4.2.1 的 pyproject 钉 `agentscope[model-ollama]==2.0.10`；该值只是动态读取失败时的回退）；README 双语版本表述；`tests/test_expose_jobs.py` 的合成表注释与 `is_servable` 断言；`scripts/build.bat` 门禁注释；CI（`.github/actions/setup-reme/action.yml` + `.github/workflows/tests.yml`）的 ReMe 版本 0.4.1.13 → 0.4.2.1；顺带修正 README 双语的 `VERSION` 漂移（1.2.15 → 1.2.21，与 main.py 一致）。验证：测试套件 19/19 全绿（本仓测试为脚本式、模块级执行，pytest 无法收集，按 `scripts/build.bat` 门禁方式逐个运行；摘要见报告）。无冻结产物 / ReMe 安装改动（升级由 Lead 执行）。
- **提示词补 cwd 说明（0.4.2.1 的 .env 发现依赖 cwd）**（2026-11-05）：0.4.2.1 的 `reme/utils/env_utils.py` 从 **cwd 向上搜 `.env`**——在其它目录跑 `reme.exe start` 会失败（实测 `ValueError: Config references undefined env var: EMBEDDING_API_KEY`）。helper 自己的 `start_service()` 用 `cwd=str(reme_root())` 不受影响，但**给 AI 的两份提示词**没写 cwd，照抄必失败：`reme_install_prompt()` 步骤 3 与 `reme_upgrade_prompt()` 第二阶段步骤 5 均补「先 cd 到安装目录再启动」及两步命令（`cd "{root}"` 再 `reme.exe start`）；`locales` zh/en 词条同步（词条值与源码 f-string 片段逐字对齐）。验证：`test_i18n` 27/27（源码字面量反查命中、英文模式无中文残留）、全量 19/19。
## 1.2.21
- **修复：用户主动「检查更新」必须强制刷新（force=True）**（2026-10-26）：1.2.19/1.2.20 的手动检查走模板 `check_update()` 的 24h 进程内节流（启动时已缓存“当时最新”），运行期间新发布的版本查不到（实测 1.2.19 在 1.2.20 发布后仍显示“已是最新”）。现在托盘消息流程、下载前预检、`--check-helper-update` CLI 均 `force=True`；启动自动检查保持 `force=False`（省配额）。**1.2.20 用户需重启一次助手再做检查**（旧进程缓存仍在），之后即恢复正常。

## 1.2.20
- **检查更新统一为消息流程（模板 update_ui 1.1.0）**（2026-10-26）：移除 reme 私有的检查结果弹窗（标题还会被截成「R.」）——现在点「检查 ReMe 助手更新…」先发一条「正在检查更新…」气泡，1 秒后真正查询，再按结果发「已是最新 / 发现新版本 / 检查失败」消息；菜单「下载并更新」随结果点亮。检查=消息、下载=统一弹窗。

## 1.2.19
- **统一「下载并更新」交互（模板 update_ui 1.0.1 + update_helper 1.5.3）**（2026-10-26）：移除 reme 私有的「下载后弹结果框 / 点立即更新才替换」形态——托盘与设置页的助手更新现在都走模板统一弹窗：点击下载立即显示进度条，完成后刷新为「更新已下载完成」，给出「立即更新 / 稍后更新」，并说明更新需退出软件才能应用。立即更新=退出并拉起替换脚本；稍后更新=保留 pending，退出托盘时自动执行（`shutdown_tray` 增加补拉）。另随模板修 OTA 替换链：旧进程退出后静置再复制、robocopy 快速重试、去掉 Robocopy 黑窗（1.5.3）。

## 1.2.18
- **修复在线更新（模板 update_helper 1.5.0 → 1.5.1）+ 确立命名规则：路径不携带版本号**（2026-10-26）：
  - **故障**：1.2.16→1.2.17 的托盘自动更新实测失败——`download_and_prepare()` 把发布资产名（`reme-helper-1.2.17-windows-x64`）当成解压后目录名，而 zip 内层目录是 `reme-helper-1.2.17`；找不到后落入「扁平 zip」兜底，把 `update-staging` 根（里面还放着 zip 与 `.sha256`）当成包根，替换脚本的源前置校验因此 `STAGE INVALID`（安装目录分毫未动——失败是安全的，但更新永远装不上）。
  - **修法**：`resolve_staged_dir()` 改为按**内容**解析包根——扁平 exe，或「恰好一个直接含 exe 的顶层目录」，目录名/版本号不作判据；0 个或多个候选即 fail-closed。`exe_name=` 同时透传到替换脚本渲染层。
  - **命名规则（用户定）**：安装目录、exe 文件名、zip 内层目录**都不携带版本号**；版本只进 exe 的 PE 文件属性（FileVersion/ProductVersion）与发布资产名（下载 URL 需要）。`build.bat` 用模板 `version_file.py` + `PyInstaller --version-file` 写入；`release.yml` 把 zip 内层固定为 `reme-helper/`，并加 **OTA 布局门禁**（发布前断言顶层唯一 == `reme-helper`、含 exe、PE FileVersion == 版本），不符则构建失败、不发 Release。
  - **本地 OTA 验收（模板自带，不跟 reme-helper 走）**：新增 `src/template/ota_test/run_local_ota_test.py`，无网络/无真应用/无可见窗口地跑完「包根解析 + 真 `download_and_prepare()` + 真渲染 bat」的完整替换链（快照/铺设/重启/备份轮转/收尾）；已挂进 `build.bat` 与 CI。
  - **边界（如实记录）**：缺陷在旧版更新器里，新版代码替旧版修不了——1.2.16 及更早版本必须**手动替换一次**，1.2.18 之后自动更新才恢复。

## 1.2.17
- Template pointer upgraded to diy-tool-kit v1.0.0; docs/capture migration included.

## 1.2.7
- **Semantic IDs across docs, comments and bat annotations** (2026-10-08, W9): single-letter reference codes (criterion IDs, spec section anchors, checklist entry IDs, bat step tags) replaced with semantic names throughout; machine-facing checker interface now uses kebab-case slugs. Documentation/comment/naming layer only - no runtime behavior change; gate re-run green (conformance 0 FAIL, sync 0 drift, full-suite compile pass).

## 1.2.6
- **`--quit` no longer inherits the persisted cleanup checkbox** (2026-09-20, headless-quit-explicit-stops). `--quit` is the headless entry used by external tools - nobody is asked anything - yet quit_watch_loop called shutdown_tray(ICON) without keyword arguments, leaving stop_reme/stop_tunnels as None, which the function then fills in from CFG["quit_stop_*"] . A user who had once ticked "stop the service on exit" would therefore have the service silently stopped by an external `--quit`. This is exactly the shape 判据·不可用不停服 forbids: a preference saved in the presence of a confirmation dialog must not drive an action nobody confirmed. The tray menu path is unaffected - it goes through quit_app, where the user really is asked. Guard: template criterion headless-quit-explicit-stops.
- **The exit dialog is localised** (task T3): the six hard-coded Chinese strings in the quit confirmation window (title, body, two checkboxes, two buttons) now go through app_title() and one translate_tree(win) pass - they are built from Tk widgets, which never pass through the messagebox shim, so both available localisation paths had been bypassed. Guard: template criterion no-chinese-ui-literal.
- **Startup self-identification** (判据·启动自证): the startup line is followed by the resolved data root and config path; the update-check line no longer starts with startup, so the criterion anchor lands on the real startup marker instead of on an update check.
- **Registered, not implemented** (REVIEW #8): the graceful-shutdown API this tool's exit path would prefer does not exist on the service side - ReMe 0.4.1.11 exposes 32 routes, all POST /<job>, with no /shutdown, /stop, /quit or /exit, and its CLI has no stop action. The only graceful channel would be a console Ctrl+C. Recorded rather than faked; wiring it waits for that endpoint.
- **VERSION 1.2.5 -> 1.2.6.**

> 开发期纪律（用户 2026-09-19 定）：**只本地 commit，不动版本号**；`VERSION` 停在最后
> 已发布版本 `1.2.5`，版本号只在发版时改。因此本节改动**没有任何本地构建产物**——
> 构建产物按版本号命名，而版本号要到发版才动。
> 发布时判级：**补丁级 +0.0.1**。主体是行为等价的模板对齐——托盘菜单重画、退出确认弹窗
> 等形态**未改**（仍是 reme 自己的实现，只是 tray_kit 模块升到 2.2.0），默认数据路径也不变。
> 唯一一处用户可见变化是**新增托盘「打开日志目录」项**（判据·打开日志项，用模板 `open_log_dir`），
> 按 「日常小功能 +0.0.1」计，未达"较大功能性差异"的 +0.1 门槛；其余新增面是工具链用的
> `_DATA_DIR` / `_CONFIG` env 契约与构建/测试隔离。

- **退出三态：与 dsh/ocx 的 `_decide_quit()` 形态等价，差异只在三态的表达方式**（lead 2026-09-19
  裁定"不必逐字镜像，核对三态可分即可"）。reme 的 `quit_app()` 用**两个不同的值**区分：
  * **链路不可用** → `confirmed` **保持初值 `True`**（`except` 分支只 `log`、**不赋值**）⇒ 照常退出；
    富框抛后原生框也抛是同一处理（第二个 `except` 同样不赋值）。这是"失败方向为**打开**"（D3.2）。
  * **用户取消** → `confirmed = False`（富框 `go=False` / 原生框答否则返回 False）⇒ `if not confirmed: return`，
    **不退出**。两条来源各自独立，不共用"取反"判据。
  与 dsh/ocx 的差别仅在**表达**：他们把"不可用"做成 `_confirm` 显式返回 `None`，reme 用**未赋值即初值**。
  语义等价、判别力相同，`tests/test_quit_failopen.py` 逐态钉住（`cancel → no exit`、
  `rich raises + native No → no exit`、`rich raises + native raises → exit anyway`＋日志、
  `confirm → exit`、失败开放时沿用已持久化的清理勾选、`claim_shutdown` 只放行一次）。
  将来统一到 `tray_kit` 时，按本条说明做等价替换即可（显式 `None` 更便于 grep，但**不需要为形态而改**）。
  **一处偏离：曾获批准，随后被撤回（这段历史保留，它比"我们一直都对"有用）**。原行为是——
  链路不可用时清理选项按**用户已存配置**走，当时的理由是"那是用户自己保存的选择，抹掉才是越权"。
  **lead 2026-09-19 撤回该批准**，理由更硬：那个勾选是用户在**有确认框**的语境下保存的偏好，
  而**链路坏掉时用户根本没被问过**——若他先前勾过"退出时停服务"，一次坏掉的弹窗就会在
  **没有任何确认**的情况下把服务停掉（对 ocx 就是杀掉正在用的隧道）。这正是整轮在打的形态：
  **辅助机制坏掉 ⇒ 触发破坏性动作**。裁定"服务优先级最高"的含义是：**用户没被问过时，
  必须选保住服务的那一侧**。现改为 `stop_reme = stop_tunnels = False`（固定，不读配置；
  与 dsh/ocx 的 `return True, False` 同形）。**原生框那一支不变**——那时用户确实被问到了
  （只是没有勾选框，框内文案已写明清理按配置），仍按已存配置走；两条分支因此保持可分。
  **先改测试到红、再改实现**：新断言先跑出 `CFG[reme]=True CFG[tunnels]=True` 的 FAIL，
  实现改完才转绿——证明这条断言真的在管这件事，而不是恰好同时变绿。

- **工具链同族的第二处：构建的隔离数据根就在 `%TEMP%` 里，而删它是**不可验证**的**。
  `scripts/build.bat:22` 把 `REME_HELPER_DATA_DIR` 钉到 `%TEMP%\reme-helper-builddata`（固定名，
  落在 `%TEMP%` 正是 要的隔离位），可 `:drop_data_dir` 的实现是
  `if exist ... rmdir /s /q ... 2>nul`：**没有回读、没有报告**，"删掉了"和"还在"输出一模一样
  （都是什么都不输出）。实测：那个目录里 `reme-helper\config.json` 的 mtime 是 **16:31**，
  即当天某次运行之后它**一直躺在 %TEMP% 里**，而所有门禁都不吭一声。
  现改为：删 → **回读** → 还在就 `echo [WARN] ... survived the delete` 并置 `DROP_DATA_FAILED=1`；
  **无 `RUN_AFTER` 的出口**看到该标记即 `[ERROR]` + `exit /b 1`。RUN_AFTER 那条分支里"存活"是
  **设计内**的（被启动的实例继承了同一个 env，会立刻重建目录），那里由既有 INFO 行解释并清标记——
  不这样做的话默认构建（RUN_AFTER=1）会次次变红。
  **三态实证**（`_verify-scratch/reme-drop-datadir.py`，抽 `build.bat` 的**真文本**执行）：
  干净目录 → 真被删且无标记；**本进程打开着目录内文件** → 目录仍在 + 标记=1 + 有 WARN；
  目录本不存在 → 无标记、无 WARN。**顺带两条更正**：① `attrib +R` 加在**目录**上**挡不住**
  `rmdir /s /q`（照样删掉），要构造"删不掉"必须用真实机制（打开句柄）；② 探针第一版把标签块
  写在 `call` **之前**，脚本从顶部顺序执行就**落进子程序**，里面 `goto :eof` 在主上下文里等于
  结束整个脚本 ⇒ `call` 与 echo 从未执行，解析器把"缺行"当空串，A/C 两态**因为错误的原因变绿**。
  判据自己假绿，是本家族最忌的形态；这次是靠 B 态那处不一致（WARN 印了、flag 读不到）暴露的。
- **泄漏口径的覆盖缺口（上报 tpl-keeper）**：判据·临时目录归属 腿 B 的签名是"顶层或其一层子目录里有
  `config.json` **且**顶层下至少一个 `*.log`"。上述目录在 16:31–18:22 之间只有
  `reme-helper\config.json`（还没有 log），于是**两条腿都看不见它**——
  "有配置、还没写日志"是当前签名的盲区。
- **门禁在同一轮抓到了我自己的改动**：新增的 `_rmtree_verified` 带了一句新中文文案，
  没进词表，`tests/test_i18n.py` 立刻报 `main.py:7478` 红；补 `pairs.json` 一条后 23/23。
  这是"改完必须跑整轮门禁"的正面样本。

- **判据·临时目录归属：`%TEMP%` 的清理不许静默失败（生产代码那一半）**。`download_and_apply_helper_update`
  的失败早退路径此前是 `rmtree(work, ignore_errors=True)`——`work` 正是 `mkdtemp` 的根目录，
  Windows 上偶发句柄未释放时这一拍删不掉，失败被吞掉后 %TEMP% 里留一个半删的壳，而调用方
  拿到的仍是"已清理"。现改为 `_rmtree_verified()`：**删不掉至少记一行日志**（`cleanup FAILED`）
  + **删后回读**（还在即返回 False），失败时把提示拼进给用户的消息里。同一课顺手补在
  `sweep_stale_update_dirs` 上——它此前无论删成没删成都打印 "removed stale update dir"，
  是同一族里的**假成功日志**。
  **双向对照**（`_verify-scratch/c30-probe.py`，从 `main.py` 抽**真源码**执行，不是重写一遍）：
  普通目录 → True 且真被删、无日志；**本进程打开着文件的目录** → False、目录仍在、恰好一行
  `cleanup FAILED`；路径本就不存在 → True 且不报错（"没东西可删"不是失败）。
  验收：`conformance_check.py --roots reme-helper --only 判据·临时目录归属` → `[ok]`。

- **判据·禁ping节拍：等待节拍不许用 `ping`**。更新器 bat 里那句 `ping -n 2 127.0.0.1` 不是"睡 1 秒"，
  而是"发两个 ICMP 等回包"：丢 loopback ICMP 的机器上实测 **9.0s/拍**，名义 120 拍的预算
  变成 ~18 分钟，而 `:giveup` 仍打印 "{limit}s"——**日志说谎**。改用真正的
  `…\WindowsPowerShell\v1.0\powershell.exe -NoProfile -Command "Start-Sleep -Milliseconds 1000"`
  （绝对路径，理由同上一条的 PATH 判据）；`timeout` / `choice` 不能替代：更新器是 DETACHED、
  没有 console，两者立刻失败。`scripts/build.bat` 里那句 `ping -n 9` 同因同改。
  **文案跟着改**：`:giveup` 现在报**节拍数**（`still running after {limit} wait ticks`），
  不报秒数——实测一拍 **1.66s**（1.000s 睡眠 + 0.66s PowerShell 启动），120 拍约 3.3 分钟，
  继续报 "{limit}s" 就是换了个来源的同一句谎。测试同步：`test_update_bat.py` 的期望串改成
  tick 文案，静态判据的裸名黑名单加入 `powershell`。
  **实证**：用 `limit=2`（逼出**恰好一拍**，`limit=1` 在睡之前就跳走了、证明不了这一行）实测
  `elapsed=1.66s`；`--roots reme-helper --only 判据·禁ping节拍` → `[ok]`。

- **行序成为判据：回退源必须在检查之后才准搬走**。空 STAGE 那条缺陷（`571c83d` 修）的根因
  不是任何单行的内容，而是**顺序**：复制 → 判 rc → `move SNAPSHOT→BACKUP` → 才检查 install
  里有没有 exe ⇒ `:start_missing` 从**已被搬空的 SNAPSHOT** 回铺，必然失败、install 留空。
  修完只证明了修好，**没把"顺序"本身钉住**；现补三条静态判据：
  ① `goto stage_bad`（源前置校验）在第一次 `Robocopy STAGE` 之前；
  ② `if not exist "%INSTALL%\{exe}"` 在 `move /y "%SNAPSHOT%"` 之前（判别力在 `exe=60 < rotate=62`）；
  ③ `:install_dead` 的**发出行**用 `%KEPT%` 而不是 `%SNAPSHOT%`（判据只读 `echo` 行——`rem`
     注释里为解释历史确实引用了旧文案，把注释也算进来等于判据读错对象）。
  **负对照**：把 exe 检查那行挪回 `move` 之后 → ②立刻红（`exe=62 rotate=61`）。

- **清理判据自己的双向自证（"故意让清理失败一次"）**：`test_update_bat.py` 里那条"本次 root
  必须删掉"的断言，此前**没有证明过它会红**——现加 `_cleanup_verdict_selftest()`：
  ① 普通目录 → `_rmtree_retry` 返回 True 且目录消失（能绿）；② 目录里放一个**本进程打开着的
  文件**（Windows 拒绝删除；Python 的 `open` 不带 `FILE_SHARE_DELETE`）→ 必须返回 **False**
  且目录仍在（能红，实测 `returned=False exists=True`）；③ 关掉句柄后必须能绿且**不留残留**。
  ②正是"被 `start` 拉起的进程还占着 cwd"的真实机制，所以这条红线可复现，不靠运气。
  自证结果：**连跑 10 次全绿**，`reme-update-bat-*` / `reme-rmtree-*` 增量 **0 → 0**。

- **rc=0 那条"看起来成功、实则什么都没铺"的路径补上了断言**：robocopy 的空源行为实测是
  **空源→空目标 rc=0**、**空源→有文件目标 rc=2**（目标被 `/purge` 清空）——两者都落在 0-7 的
  "成功"区间，所以"判 rc"这一层挡不住它们。新增用例造的就是最危险那一态（install 与 stage
  都为空，rc=0）：断言 install 保持空、marker 写入、**没有**进入 rc 判定/回铺分支
  （说明源前置校验在 robocopy 之前就拦下了）、没写 `done`、0.3 秒内返回且什么都没启动。
  **负对照**：把源前置校验那一行拿掉重跑同一用例 → 立刻出现 `RESTORE FAILED` 且快照被创建
  （旧脚本正是在这里 `start` 一个不存在的 exe）⇒ 该断言确实能抓到这个回归。

- **等待循环依赖 PATH：`find` 被 Git/MSYS 抢先时"旧进程已退出"恒为真（补 `:giveup` 真跑断言时逮到）**：
  更新器 bat 的等待循环用 `tasklist … > 文件` + `find /i` 判断旧进程是否还在（不用管道是因为
  detached 下管道会永久阻塞，见脚本内原注释）。但**命令名走 PATH 解析**：开发机装了
  Git-for-Windows / MSYS 时 `H:\Tools\Git\usr\bin\find.exe` 排在 `System32` 前面，而
  **GNU find 把 `smss.exe` 当文件名**，恒返回 1 ⇒ 等待循环**每次都判"旧进程已经退出"**，
  直接去覆盖一个仍在运行的 exe（文件被锁 → robocopy 按默认 100 万次重试）。
  本机实测 `where find` → `H:\Tools\Git\usr\bin\find.exe` 第一位。修法：`tasklist` / `find` /
  `Robocopy` **全部改 `%SystemRoot%\System32\…` 绝对路径**，脚本不再随"谁启动它"改变语义；
  并加静态判据（裸名即红；负对照：逐个换回裸名 → 第 33 / 37 / 51,53,72,106 行被点名）。
  当时同批改的 `ping` 后来被**整个换掉**（不是换路径）：见下面 判据·禁ping节拍 那条——`ping -n` 的
  "1 秒"是拿网络配置当计时器，绝对路径只修了"哪个 ping"，没修"它根本不是时钟"。

- **退出路径的失败方向（A 项）+ 打包 Tcl/Tk 断言（B 项）**：
  - **A 项：现状已是"链路不可用即放行"，本轮把它钉成机械判据。** `quit_app` 的降级链是
    富对话框 → 原生 `askyesno` → 放行；`confirmed` 初值为 True，两级都抛异常时保持 True
    ⇒ 照常退出，**不会**把用户锁死在工具里（触发条件正是"包被损坏、Tcl 起不来"，那时用户
    除了任务管理器没有别的出路）。新增 `tests/test_quit_failopen.py`（build.bat 门禁）
    同时钉住**两个方向**：链路不可用 → 退出；用户明确取消（富对话框 `go=False`，或原生框
    点"No"）→ **不退出**——只钉前者等于把确认框拆了，只钉后者就是锁死状态。另有正向对照
    （确认后必须退出）与 `claim_shutdown` 只放行一次的断言，避免判据写成恒真。
    **一处有意偏离**（如实登记）：链路不可用时清理选项按**用户已存配置**走，而不是硬编码
    `False`——那是用户自己保存的选择，不是脚本的默认值；测试里也断言了这一点。
    **吸收义务**：待 `tray_kit` 提供统一形态后，本仓改为调用共享件（本仓无托盘三套件之外的
    依赖，届时只动 `quit_app` 一处）。
  - **B 项：发布包补 Tcl/Tk 断言**。冒烟结构上看不见这一类——`smoke()` 里没有任何
    `tkinter.Tk()`，而 Tcl 是**首次建窗口**时才读的，所以缺 tcl 的包能全绿通过然后死在用户
    手里（`Can't find a usable init.tcl`）。`build.bat` 的交付物检查里、紧跟
    `base_library.zip` 之后加了 `_tkinter.pyd` / `tcl86t.dll` / `_tcl_data` 三条，失败即
    `exit /b 1`。**因果如实写**：这四家的产物当前都齐（两方独立复核过），这条是**防损坏 /
    防不完整**，不是补打包漏项。**并验证"能红"**：把该块从文件里**原样抽出**拼成探针，
    真产物 → `ALL-TK-CHECKS-PASSED` exit=0；不存在的路径 → `[ERROR] Tk runtime missing:
    _internal\_tkinter.pyd` exit=1。

- **构建/测试卫生收尾（判据·双README随包 / 判据·ico不入库 / 临时目录泄漏 / 两处判据缺陷）**：
  - **构建脚本"只有托盘已经在跑才能构建"（本轮最严重的发现）**：运行实例守卫里那行
    `if defined RUNNING_DIR if "%RUNNING_DIR:~-1%"=="\" set "RUNNING_DIR=%RUNNING_DIR:~0,-1%"`
    在变量**未定义**时会展开成垃圾，cmd 直接以「命令语法不正确」中止整个脚本——而
    `RUNNING_DIR` 正是"没找到 %APPNAME%.exe 进程"时的状态。也就是说：**机器上没跑托盘
    （干净机器、CI runner、用户刚关掉应用）时构建必死**，且死在 tasklist 兜底分支之前，
    连兜底都跑不到。此前它看起来能用，只是因为开发机上托盘恰好一直开着。已改用
    `if not defined ... goto` + `"path\."` + `%%~f` 去掉尾部反斜杠（不做字符串比较）。
    实测：无实例状态下首次走通完整构建 → 13 道门禁全过 → `[DONE]`，exit 0。
  - **脚本自己的临时目录**：`reme-dbg-*` / `reme-neg-ctl` / `reme-sync-*` 等一次性调试目录
    已删除；门禁跑完 `%TEMP%` 中 `reme*` 签名目录实测为 **0**（**2026-09-19 17:23 那一刻的
    读数**——单次计数只是**时点值**，不是长期保证：此后残留又出现过（复核扫描与 team-lead
    的计数都在其之后）。真正的不变式是"每次跑完自己清、且清理能回读确认"，不是"某次读到 0"）。
  - **临时目录残留的"运行期一半"接进门禁（回归·temp残留 / 判据·临时目录归属，2026-09-19）**：此前只有静态判据
    （判据·临时目录归属 看 `mkdtemp` 的前缀与清理写法），"跑起来到底有没有新增残留"没人管。现在
    `build.bat` 在**测试段之前**取基线（`--temp-leak-save`）、**测试段之后**判增量
    （`--temp-leak-baseline`），**只对新增报红**——历史存量（本机当前 4 条，都不是 reme 的）
    不会误判。实测四个 rc：基线 `0` / 增量 `0` / **空基线对照 `1`**（证明有区分力，不是恒绿）
    / 植入一个本仓前缀的泄漏目录 `reme-helper-update-ctl0` → `1` 且输出里点名。
    模板仓不在时跳过（CI 单仓 checkout），与 `sync_check` 闸同规则。
  - **判据·ico不入库 生成物 ico 不再入库**：`reme-helper.ico` / `reme-helper-taskbar.ico` 由
    `--make-icon` 生成，却一直被 git 跟踪（`git ls-files '*.ico'` 非空）。已 `git rm --cached`
    并在 `.gitignore` 里同时覆盖仓库根（开发态的 `RUN_DIR`）与 `src/`。**不是嘴上说说**：
    把两个 ico 从磁盘删掉后跑**完整构建**，`--make-icon` 在 PyInstaller 之前重新生成、
    PyInstaller 用 `--icon` 嵌入、构建走到 `[DONE]`——干净检出即可构建。
  - **判据·双README随包 发布包漏发中文 README**：`build.bat` 只 `copy README.md`，`README.zh-CN.md`
    从没进过发布包（两份 README 顶部互相链接，缺一份就是死链）。现已同时复制，并加
    "复制后必须存在"的硬校验。
  - **构建把隔离数据根留在 %TEMP%**：`REME_HELPER_DATA_DIR=%TEMP%\reme-helper-builddata`
    只设不删，每次构建留一个目录。现在 `:drop_data_dir` 挂在**全部 32 条失败退出路径**
    与正常收尾上；`RUN_AFTER` 拉起的新实例会继承该变量并立刻重建它，所以启动后再删一次
    （等约 8 秒：重复实例会自己退出，那时目录已可删；若应用真在运行，目录归**运行中的应用**，
    删掉它反而更糟——脚本会把这件事打印出来）。
  - **`test_update_bat.py` 的清理判据**：`_rmtree_retry(root)` 的返回值被丢弃（等于"可能没
    删掉"重新变成沉默），全局 glob 又硬判成失败（会把别的套件/别人留下的目录算到本套件头上）。
    改为**消费返回值**、只判本次 root，重试放宽到约 10 秒（`start` 拉起的进程可能还占着 cwd）。
  - **`_report_failed_previous_update` 的顺序缺陷**：原顺序是"读证据 → **删证据** → 写日志"，
    `log()` 一旦抛异常（磁盘满/日志被占），这次失败就**既没证据也没记录**；改为先落日志再删。

- **控制台构建期间的竞态：切主题/切语言能把 UI 线程打死（测试加固时逮到的既有缺陷）**：
  `pump()` 在窗口还没建完时就被调用（`build_console` 里紧跟定义的那次 `pump()`），而它读的
  `theme_button` 要到函数更后面才创建——Python 按**闭包变量**解析，未赋值时读取直接
  `NameError: cannot access free variable 'theme_button'`（不是 None）。触发条件正是
  "**构建期间**托盘线程切了主题"：`PENDING_THEME` 变脏 → 下一次 `pump()` 走到 configure
  就抛异常，异常从 `ui()` 冒到 UI 线程的 `mainloop` 之外把线程打死 ⇒ 窗口引用永远清不掉、
  控制台**再也打不开**（与 1.1.0 修过的"点控制台没反应"同一族）。修法是让 `theme_button`
  在 `pump()` 定义**之前**占位成 `None`（脏标记那一支安全跳过；按钮随后按当时的主题创建，
  文案不会错）。实测：连跑 15 次 0 失败（修复前 20 次里必现 1–2 次线程死亡）。
  同一次加固还修了**测试自己的等待条件**：`close_settings_window()` 是异步的，关窗没落地
  就重新开窗时 `wait_window()` 会返回那个排队待销毁的旧窗口，「重复点击复用同一个窗口」
  因此约 1/4 概率假红（在**未改动的 HEAD** 上同样复现 2/8）——新增 `wait_closed()` 等引用
  真正清空，断言本身一字未改。

- **ReMe 版本固定：不再跟随 PyPI 最新（用户 2026-09-19 直接需求）**：
  新增 `SUPPORTED_REME_VERSION`（唯一写在 `modules/appconfig/appconfig.py`，T1 参数区）＝本助手
  **适配**的 ReMe 版本。助手要生成三份配置、内省思考强度档位、核对 MCP 工具白名单，这些都
  依赖目标版本 `default.yaml` 的 job 表与依赖 pin——上游一发新版就引导升级，等于让这些在
  未验证的组合上跑。**升级/安装目标恒为它**，PyPI 上的新版本只作为一句"尚未适配"的附注。
  四象限文案（`reme_pin_state`）：本机 < pin → 提示升级到 `==<pin>`；== pin → 已是最新适配
  版本；> pin → **越界警告**（未适配，建议装回 pin，**不**给升级引导）；上游 > pin → 只提示
  "尚未适配，不要升级到它"。安装与升级两份 AI 提示词的 pip 目标都改成
  `reme-ai[core]==<pin>`，并显式禁止写 `latest`；设置窗口的"未检测到 ReMe"提示同样带上 pin。
  检查更新**不再因网络失败而失败**（pin 判定离线也成立）。新增
  `tests/test_reme_version_pin.py`（build.bat 门禁）：单点定义、四象限文案、提示词含 `==<pin>`
  且**不含**"最新稳定版"、上游更新时 pip 目标仍是 pin；`--smoke` 加一条"pin 随包分发且非空"
  （负对照：清空 pin → `FAIL missing=ReMe pin present`）。

- **tray_kit 追平模板 2.2.0，连带修掉一个"静默失去单实例保护"的隐患**：
  模板 2.2.0 把互斥体名的合法性收成**一份判据** `mutex_name_ok()`（非空 + `Local\` 前缀 +
  前缀后无第二个反斜杠），守卫、探针、`single_instance_free` 共用；同时新增
  `mutex_name_is_valid()` 探针（2.1.0，D3.1/判据·smoke不绕）。reme 跟着升级时发现自己的名字
  `reme-helper-tray` 是**裸名**，在新判据下会被判非法，而守卫遇非法名按 D3.2 **放行**——
  即单实例保护会**静默消失**（这正是 l-s2t "守卫坏了三个月而构建全绿"的同型）。名字改为
  `Local\reme-helper-tray`：裸名按 Win32 语义本就在会话命名空间里，补前缀是**显式化而非改名**
  （实测：持有裸名时对 `Local\` 名调用 `CreateMutexW` 同样返回 `ERROR_ALREADY_EXISTS`；
  `acquire_single_instance` 对运行中的裸名持有者返回 False），**升级期间新旧版本互斥**的既有保护
  原样保留。`--smoke` 增加探针断言（负对照已验证：把名字改回裸名，smoke 立即
  `FAIL missing=single-instance name valid`），从此这类"名字非法"由构建期打红，不再靠运行时兜。

- **自更新链加固（自查发现，按风险处置）**：
  - **铺设失败不再被当成成功**：更新器 bat 现在**判 `robocopy` 退出码**（0–7 成功、≥8 失败），
    失败时**不启动新版本**，改为从快照回退并启动旧版本，同时写 `update.failed` marker，
    主程序下次启动读到后通知用户（`tests/test_update_bat.py` 用真实 bat 做失败注入验证）。
  - **备份改为"回滚源"而非易耗品**：替换前的现场存 `_backup.pre`，**只有替换成功才轮转**
    成 `_backup`；失败时快照保留供人工恢复，不再出现"下次更新开头就把唯一备份删掉"。
  - **sha256 缺失＝失败**：发布页没有 `.sha256` 时**中止更新**，不再静默跳过校验；
    校验逻辑抽为 `verify_zip_sha256()` 并补断言（匹配 / 不匹配 / 空值）。
  - **更新状态纳入菜单签名**：`tray_signature()` 加入 `newer/latest`，且启动检查完成后
    显式 `refresh_tray_menu()`——修掉"查到新版但「下载并更新」不亮"（与 i18n 菜单同源）。
  - 未做（如实留在文档）：无"中断续做"能力；启动检查仍**无节流**（模板的 24h 节流更优，不反向对齐）。
  - **修回自己引入的回归**：重写更新器尾部时删掉了 `:giveup` 标签，而等待循环仍在
    `goto giveup`（超时路径会跳到不存在的标签直接中止）。已补回，并给**全部三处
    `start`** 加 `if not exist` 守卫——`start` 一个不存在的 exe 会弹**无法关闭**的模态
    错误框，detached 的更新器会永久挂住；还原也失败时（`:install_dead`）现在同样写
    `update.failed`，否则托盘已消失、用户得不到任何提示。
  - 测试随之改为**确定性判据**：`goto` 标签必须全部可解析、每处 `start` 必须有存在性
    守卫（静态、不依赖运行）；"铺的哪个版本"改看**安装目录里的文件内容**与**日志分支**
    （失败路径永不出现 `done`）。`start` 是异步且会被桌面堆压力拒绝（实测连跑 1/3 次），
    故"进程真的起来了"只作**观察项**不判失败——把环境抖动与逻辑错误分开。
  - **空 STAGE 会清空安装目录且回不来（最高风险）**：STAGE **存在但是空的**时，
    `robocopy /e /purge` 会把 install 里的文件**全部删掉**，而退出码是 **rc=2**——落在
    0–7 的"成功"区间，rc 判定拦不住。原脚本随后 `move SNAPSHOT→BACKUP` 把回滚源搬走，
    再检查 exe 才发现没了 ⇒ `:start_missing` 从一个**已不存在**的路径回铺，必然失败：
    install 留空、工具起不来，只能人工从 `_backup` 恢复。三处修：① STAGE 的 exe
    **前置校验**放到一切动作之前（`:stage_bad`，模板 `update_helper` 1.4.0 同款），
    install 此时分毫未动，直接把旧版本拉起来；② exe 存在性检查**提到快照轮转之前**
    （轮转之后 SNAPSHOT 已更名为 BACKUP，检查放后面等于让回滚去读一个空路径）；
    ③ `:install_dead` 的"保留位置"改为**只列真实存在的路径**（旧文案恒定打印
    `%SNAPSHOT%`，而在那条路径上它早已不存在）。实测：空源 + `/purge` ⇒ rc=2 且
    install 被清空；补断言覆盖"空 STAGE / STAGE 缺失 ⇒ 安装目录分毫不动 + marker +
    不阻塞""回滚也失败时列出的路径必须真实存在"。
  - **门禁自身的抖动也一并修掉**：两份假 exe（`probe.vbs`）原文只差 `old`/`new` 而
    **长度相同**，又几乎同时写入 ⇒ robocopy 按"大小 + 时间戳相同"判为同一文件而
    **跳过**，于是"安装目录里是新版本"这条断言约 **1/3 概率假红**（实测连跑 10 次复现，
    并打印出 install 里仍是旧 marker）。让两份脚本长度不同即根除——robocopy **不比较
    内容**，这点不能想当然。
    **三对照实测**（复核员独立复验，`/e /purge`，同一对目录）：

    | 条件 | rc | 目标内容 | 判读 |
    |---|---|---|---|
    | 等长 + 同时刻 | 0 | 仍是旧的 `BBBB` | **SKIPPED** —— 这就是缺陷条件 |
    | 等长 + 源更新 | 1 | 新的 `AAAA` | 正常拷贝（时间戳不同就不跳） |
    | 不等长 + 同时刻 | 1 | 新的 `AAAAA` | **本修复生效**（大小不同就跳不了） |

    即"让两份替身长度不同"**充分且必要**；robocopy 判"同一文件"的两个键是 **size + mtime**，
    与内容无关。

> **无产物 / 无冻结构建验证（预期状态，CONFORMANCE §4.1.11）**：本机没有本节改动的产物，
> 原因是两条叠加——① **开发期不动版本号**，`VERSION` 停在已发布的 `1.2.5`；② **D1-01**
> （同版本 release 目录已存在即拒绝）先于运行检测执行，而 `release\reme-helper-1.2.5\`
> 正是常驻实例所在目录。真实执行：`[VERSION] 1.2.5  release: release\reme-helper-1.2.5`
> → `[ERROR] ... already exists`（exit 1；该闸之前只做 cd/set/echo，无写盘）。
> **运行检测已精化**（2026-09-19）：只在"构建目标目录 == 运行实例所在目录"时拒绝；构建到
> **另一个**版本目录不再要求退出实例。原"有实例即拦"形态的唯一实际效果，是拦住无害的
> 异版本构建（D1-01 已覆盖真正危险的情形）；该"拦"分支现属**兜底**。
> **验证范围必须说清**：判据·打开日志项 托盘菜单项、更新链加固与守卫精化只经过 **dev 态**验证
> （9 套件 + `--smoke` + 隔离数据区正常启动探针 + 守卫两分支合成重放），**尚未经过冻结
> 构建**。正式发布物由 `.github/workflows/release.yml` 在推 `v*` tag 时从干净检出构建。

- **模板件收敛**：四个模板件改为模板正本拷贝，`sync_check` 全 `[ok]`，
  `TEMPLATE-LOCAL-OVERRIDE` 归零（appconfig 仍按设计豁免、i18n 重形态按 §双语i18n 许可保留）。
  - `paths.py` → 模板 1.1.3 正本：dev 态 `APP_DIR` 改由「向上找 main.py 的仓库根」锚定，
    撤掉 reme 的 dev-RUN_DIR override；`REME_HELPER_DATA_DIR` **整体重定向数据根**
    （测试/构建实例与常驻托盘彻底隔离），`REME_HELPER_CONFIG` 钉配置也由模板
    1.1.3 统一提供（main.py 里的临时接管已删除）。reme 专有派生（`DIAG_LOG_DIR` /
    `QUIT_REQUEST_PATH` / `ICON_*` / `TASKBAR_*` / `TRAY_HICON_PIXELS`）移入 `main.py`；
    `build.bat` 固定 `REME_HELPER_DATA_DIR` 到临时目录。
  - `log_kit.py` → 模板 1.0.2 正本：撤销 root-logger/`configure_logging` override，改
    `make_logger(LOG_DIR)`（named logger + 升级窗口 FileHandler 回退），轮转仍 1MB×3。
    `open_log_dir` 已接住，并已挂到托盘「打开区」（CONFORMANCE 判据·打开日志项 **已完成**，见本节末的
    「新增托盘『打开日志目录』」条；实现位置 `src/main.py:6505`）。
  - `tray_kit.py` → 模板 2.0.2 正本：调用点适配新签名
    `acquire_single_instance(APP_ID, mutex_name=SINGLE_INSTANCE_NAME, log=log)`；互斥体名
    `reme-helper-tray` **显式保留**（历史名 + 升级期新旧版本互斥保护；改名会换成另一个
    内核对象，既有保护失效）。守卫失败方向确认放行。
    ⚠️ 此条**已被本节顶部「tray_kit 追平模板 2.2.0」取代**：2.2.0 起裸名被判非法会让守卫
    静默放行，名字已改 `Local\reme-helper-tray`（同一内核对象，保护未变）。
  - `service_link` 散文件 → 整文件夹（README + `__init__.py` + `service_link.py`）。
    **现状：模块预置、未接线**——全仓库无 import；G4.2 的 ADOPTED 优雅关闭分支仍待接
    （REVIEW 发现 #8）。不要按"已接入"理解。
- **三个内联件是「缺失」，不是「有意保留」**：模板已有 `autostart` 1.1.1 / `icons` 2.0.0 /
  `update_helper` 1.0.1，reme 未采纳（内联在 `main.py`）——按允许不一致的两条前提，这属
  **缺失，必须补齐**（排期是时间安排，不是许可）。工作量/风险：`autostart`（~21 处引用）中/高
  （键名迁移 + 稳定位前置）；`icons`（~59 处引用 + 13 处测试引用）高/中（运行态着色与构建期
  `ICON_DRAW` 拆分）；`update_helper`（~52 处引用 + 5 处测试引用）高/高（自更新关键路径）。
  另 `service_link` 已整文件夹采纳但**未接线**（全仓库无 import），同属缺失。
- **i18n 重形态正式申报**：`i18n.py` / `__init__.py` / `README.md` 三处加
  `TEMPLATE-LOCAL-OVERRIDE`（对照模板 2.1.0），sync_check 由 `[NOHDR]` 永久隐身转为
  `[decl]` 已申报；`pairs.json` 是模板没有的数据文件，不需要申报。
- **模块 README 全部换成模板正本**（paths / log_kit / tray_kit / appconfig；service_link
  本就是）。此前的 reme README 还在描述已撤销的 override 状态，属错误文档。
  `__init__.py` 也统一补 `TEMPLATE-FROM` 头，sync_check 现在把 README 与 `__init__.py`
  一并纳入比对（CONFORMANCE §4.1.9/§4.1.10）。
- **新增托盘「打开日志目录」**（补强 / CONFORMANCE 判据·打开日志项）：接模板 `log_kit.make_logger`
  返回的 `open_log_dir`，放在「打开区」（`打开 workspace` 与 `打开指引…` 之间）；立即执行，
  按 E2 命名五规则②不加「…」。`test_helper` 的旧断言（「打开…」全收进指引窗口）随之更新：
  日志目录是规则要求的例外。
- **修 build.bat 运行检测串**（CONFORMANCE 判据·检测串一致 / D1-02）：`findstr /c:"reme-helper-"`
  → `/c:"reme-helper"`。原串尾部连字符命不中 `reme-helper.exe`，闸门形同虚设；现在有实例
  在跑时构建会被拒绝（exit 1）。

## v1.2.5

- **退出勾选即存**（G4.2）：确认框里的两个勾选一变就写进配置——不等「退出」点击，
  点「取消」也留存勾选状态（2026-09-18 定）。
- 家族模板化结构轮：单实例/日志/路径/图标生成的公共机制对齐 `my-diy-tool-template`
  模板消费（行为不变），为后续模块接入铺底。

## v1.2.4

- **退出不再默认停服务**（G4.2）：退出确认框内嵌两个持久化勾选——「顺便关闭 ReMe 服务」
  「顺便关闭 VM 隧道」，**默认都不勾**；不勾 = 服务与隧道越过托盘生命周期继续运行，
  helper 下次启动自动重新接入。`--quit` / 更新链同样遵循持久化勾选。
- **零中断更新**：「下载并更新 ReMe 助手」的退出路径显式放行服务与隧道——helper 换装
  重启期间 ReMe 零中断，会话不掉线。
- **只读退出**：开发迭代/构建打包不再反复启停 ReMe，避免记忆处理被频繁打断（规范
  STANDARDS §自检与测试「测试与自检的服务无扰」同步成文）。

## v1.2.3

- **修复：控制台「上次整理」看不见外部服务做的梦**。旧逻辑只扫 `H:\Tools\ReMe\logs\*.log`
  反推最近一次整理——凡是 helper 之外启动的 ReMe 服务（日志没落在这个目录），它的梦
  就在控制台上"不存在"：2026-09-18 凌晨独立服务 03:22 干净完成整理，控制台却停留在
  前一天 16:00 的旧记录。
- 现在 `last_dream_summary()` 以 **workspace 产物为权威**（最新 `daily/*/interests.yaml`
  的落盘时间，任何执行者都会写），日志只用来补充"写入 N 个节点/扫描统计"这类细节：
  日志缺失或落后于 workspace 超过 5 分钟时，显示 workspace 时间并注明"该轮日志缺失，
  详细统计不可用"；日志更新时（含"判定无新内容直接跳过"的 skip 轮，skip 不写产物）
  仍按原格式显示详细统计。

## v1.2.2

- **接入文档新增 ZCode 原生路线（中英同步），附录新增第三份捕获脚本 `capture_zcode.mjs`（附录 C）**。
  ZCode 原生会话（bigmodel 路线）的对话记录在自己的 rollout（`~/.zcode/cli/rollout/model-io-sess_*.jsonl`），
  既没有 `~/.claude/projects` 转录、也不读 `~/.claude/settings.json`，官方 Claude Code 钩子对它完全不生效，
  故按捕获桥方案接入：§3 决策表、§4 移植表与「ZCode rollout 格式要点」（`querySource=main_turn` 过滤、
  full/delta/tail 绝对下标重建、末行 response 补齐、tool 角色映射 user）、§5 接线清单
  （`~/.zcode/cli/config.json` 的 `Stop`，配置型钩子必须显式 `enabled: true`）与 §7 三条新坑全部入档；
  「复制接入文档」机制同步附带第三份脚本（`main.py` 附录注册表加一行）。
- **新增不变量 8：水位线键必须规范化路径斜杠方向**。手动提交与钩子提交拿到的可能是 `C:\` 与 `C:/` 两种写法，
  不统一会把同一份文件裂成两条互相打回的水位线（服务端按 id 去重可兜底产物不重复，但水位线永远合不拢）；
  ZCode 版已按此实现，Claude Code 版（`capture_cc.mjs`）同款隐患本次未动，待裁定。

## v1.2.1

- **托盘「退出」加二次确认**。此前右键 → 退出立即执行，误点一下就会连带停掉 VM 隧道与 ReMe 服务。
  现在弹出确认框（明确告知会一并停止隧道与 ReMe），确认才退出；取消则什么都不发生。
  确认只挂在托盘菜单这条人工路径：`--quit` 命令行入口（自更新器与外部工具在用）保持原样、绝不弹窗；
  弹窗本身走既有 UI 线程队列（pystray 回调线程不碰 Tcl），弹窗失败时放行退出，不把退出通道锁死。

## v1.1.3

- **接入文档补上 Claude Code 记忆后端策略（中英同步）**。此前文档只讲"ReMe 怎么接进去、怎么退出来"，
  从未提过 Claude Code 内核**自带一套默认开启的记忆系统**（`projects/<项目>/memory/` + `MEMORY.md` 索引 +
  官方开关 `autoMemoryEnabled` / `autoDreamEnabled`）——按旧文档接入后它仍在双写，积累一个多月才在一轮专门的
  清理操作里收尾（备份 → 留存 → 关开关 → 删缓存 → 双机回归核验）。现在把那次踩坑前置成决策点：
  - §3 新增「Claude Code 记忆后端策略（接入前必须问用户）」：内建记忆的机制与开关键名 +
    **只用 ReMe（推荐）vs 双记忆共存** 对照表（作用域 / 整理 / 双写代价 / 可还原性），
    并明确 `~/.claude/rules/` 与内建记忆是两套独立机制；
  - §5 新增「只用 ReMe」关闭内建记忆的七步小流程（备份 → 留存 → 关开关 → 删缓存 → 验收 → 告知新会话生效），
    ReMe 未覆盖的独有条目必须逐字迁移、不许静默删除；
  - §7 坑表新增"同一事实两份记忆、上下文重复注入"一行；
  - §8 回退表新增「弃用 ReMe、恢复 Claude Code 内建记忆」行（还原 settings 两键 + tar 解回缓存；
    ReMe 自身数据不受影响）——与原有"停用 ReMe"互为镜像。

## v1.1.2

- **「未保存改动」计数器支持整格悬浮明细**。此前那个数字只可意会：底部状态栏一行小字写了节名
  （超 4 节还截断），字段级差异则完全不可见——比如「测试连接」把探测状态写进草稿这种被动改动，
  用户根本不知道待保存的 2 项里装的是什么。
  现在把指针停到「未保存改动」整块区域（标题、数字、两者之间的空隙都算）会浮现临时列表：
  节名分组、字段级 `旧值 → 新值` 对照；无改动时不弹。
- **实现要点**：明细挂在整个格子上（容器与两个 Label 共享同一浮窗实例）——只绑 Label 的话指针
  穿过两者之间的空隙就会触发浮窗熄灭，产生闪烁感。Tk 的事件不冒泡，指针从 Label 移回容器时 Tk
  会给 Label 发 `<Leave>`，`Tooltip.hide` 现在会先核对指针真实位置、仍落在块内则吞掉这次事件
  （普通单部件悬浮不受影响）。
- 字段值格式化：布尔→开启/关闭、档位→界面标签、Key→固定掩码、列表→项数摘要、长文本截断；
  探测状态（`probe_ok/probe_detail`）不进差异列表——它是「测试连接」的副作用，不是用户改动。
- `reasoning_effort`/`mode` 等枚举值用界面同款翻译；新增文案已收录 i18n 对照表。
- **计数口径与排版修正（首轮反馈）**：① "测试连接"的探测状态不再计入"未保存改动"
  （此前点一次测试就永远"待保存"）；② 功能开关进明细、按面板"自定义模式功能"节归组；
  ③ 明细大节顺序 = 面板大标题顺序、字段用面板小标题（思考强度/允许内部思考…），
  节名三处统一（底部状态栏、保存弹窗、悬浮明细）。
- `test_helper.py` 把 env 读取钉为 openai：档位断言用的 "low" 只在 openai 梯子里，
  生成器按本机 .env 的 LLM_BACKEND 校验，不钉会让构建随机器漂移（本机切 deepseek 即触发）。

## v1.1.1

- **保存设置不再把 `LLM_BACKEND`/`EMBEDDING_BACKEND` 强制写回 `openai`**。此前只要 Base URL 非空，
  保存就无条件覆盖 .env 里的 backend——`deepseek` 等后端被静默改掉：GUI 按 .env 里的 backend 派生档位梯子
  （deepseek 只有 高/最大，openai 停在 极高），backend 被改回后，界面选的档位不再被 agentscope 对应模型类的
  Literal 接受，生成器只能把 effort 整个丢弃，服务端实际跑的是"无档位"状态。
  现在的行为：.env 里已有 `LLM_BACKEND`/`EMBEDDING_BACKEND` 值时**原样保留**；只有全新 .env（键缺失）才播种
  `openai` 维持旧行为。backend 本身的切换仍走 .env（与 ReMe 读取路径一致），不在 GUI 里提供入口。
- 动机：本机把做梦链路切到 `LLM_BACKEND=deepseek`（DeepSeekChatModel——原生 formatter 回传
  `reasoning_content`、结构化输出降级阶梯含 no_think 档、effort=语义正确的 max）。切换后第一次在设置页保存时，
  backend 被这段代码写回 `openai`，档位 `max` 旋即被丢弃，静默回到 openai 路径。

## v1.1.0

- **接入文档重写成「规格 + 决策表」，从"按机器列步骤"改成"先探测、再按判断选路"**。旧文档只覆盖 Codex 与 DSH，
  agent 没有判断余地；现在文档先让 agent 查清本机装了哪些客户端、有没有第二台机器、隧道通不通，**报告哪几端适用并等用户确认**，
  再逐端接入、逐端验收。四端（Windows/VM × Codex/Claude Code）合进同一张决策表，不再逐机器各写一份步骤。
- **补上 Claude Code 的两份内容**：新增 `skills/capture_cc.mjs`（与 Codex 版同构，只换对话文件目录、文件匹配规则、解析器、
  噪音前缀四处），复制文档时两份脚本一起附上——装配改成按正文里的 ASCII 占位符拼接，脚本仍只在 `docs/` 里各存一份，
  不会两处漂移；缺脚本时也不会把占位符留在正文里。
- **写清官方 Claude Code 方案的两个前提**（旧文档完全没提，而它们决定了 Windows 与 VM 各走哪条路）：
  ① 钩子只把 `session_id` 交给服务端、由**服务端**读本机 transcript，所以跨机时读到空、返回"无消息"，而钩子日志
  仍然显示正常；② 它只在 POSIX 上真正异步（靠 `fork()`），Windows 没有 fork 会**退化成同步**，被 30 秒钩子超时砍掉。
  结论：Windows 上的 Claude Code 也不能照官方原样装，要么打异步补丁，要么和 VM 一样走捕获脚本。
- **前置条件按能力分档**，不再一律要求"完整模式 + LLM + embedding"：只做召回不需要模型；语义召回需要 embedding；
  **自动记录才需要 LLM**（没配 LLM 就别接自动记录，提交过去也是失败）。
- **补齐两份捕获脚本的并发纪律**（Codex 版此前是旧一代实现，与文档写的不变量自相矛盾）：
  ① 单批超限时**只取最前面的 N 条**而不是最后 N 条 —— 旧写法会永久跳过中间的消息；
  ② 水位线**写回前重新读盘取 `max`**，且只按实际发出的条数推进 —— 旧写法在并发提交时会把水位线打回，已入库内容被反复重发；
  ③ **锁覆盖所有提交入口**（`--sweep --submit` 与单会话提交此前在锁外）；
  ④ 锁等待上限对齐到 `auto_memory` 单次最长耗时，陈旧锁按 mtime 回收。
- **脱敏与通用性**：两份脚本与两份文档都不含本机路径、用户名、机器名或私有端口；Claude Code 版把运行时状态改到
  **脚本同级的 `bridge/`**（脚本放哪都能跑，与 Codex 侧完全隔离），端点按"离脚本最近的 `.mcp.json`"依次回退；
  `import.meta.url` 改用 `fileURLToPath`（旧的 `new URL().pathname` 在 Windows 上会得到 `/C:/...` 这种坏路径），
  分离进程补上 `windowsHide`。
- **构建门禁同步**：打包交付检查与打包自检都要求两份脚本随包，并新增"占位符已被替换"的断言；
  界面文案、tooltip 与中英 README 一并更新（不装 Claude Code 的用户行为不变）。

## v1.0.20

- **托盘注册失败的自愈换身份，并修掉 pystray 的一个真实缺陷**。查日志发现：`NIM_ADD` 失败 57 次 / 成功 50 次，其中 25 次靠重试自愈、8 次走到弹框；失败会在**一个进程内持续**（18:56:05 之后连试 8 次以上都失败），而**新起的进程通常第一次就成功**。探针实测：外壳拒绝 `uID` 身份的那段时间里，同一秒、同一进程里 `NIF_GUID` 身份能注册成功。据此改两处：① `install_tray_identity()` 自己发 `NOTIFYICONDATAW` —— pystray 的 `_message` 传的是 `hID=id(self)`，而字段名是 `uID`，这个参数**被 ctypes 静默忽略**，实际注册的 `uID` 一直是 0 也没有 GUID，现在改成规范的非零 `uID`；② 重试到第 4 次仍失败就**换成固定 GUID 身份**继续试（`TRAY_IDENTITY`）。注意没有顺手“修好” `uTimeoutOrVersion` 的字段名：它现在同样被忽略，等于从未调用 `NIM_SETVERSION`，回调仍是传统语义，点击处理依赖这一点。
- **托盘失败弹框的文案例底重写**：旧文案说“这条 exe 路径的图标记录已损坏，换个目录再运行”，那是被证伪的假设（同一路径几分钟前刚成功过，换目录也不是恢复原因）。现在说明真实原因（外壳暂时拒绝这次注册，与目录无关）、说明助手已换身份继续重试，并给出两个真正有效的手工动作（重启 Windows 资源管理器 / 注销重启）；每次进程只弹一次。

- **修掉每 5 分钟一次的假「隧道已断开 / 已连接」气泡**。`refresh_tunnels()` 以前先无条件把状态写成断开，再去 `start_tunnel()` 里探测；碰上「ssh 转发还活着、但本进程没有它的句柄」（复用上一轮运行留下的转发，或本进程重启后仍在的 ssh）时，每一轮轮询都会先报断开、再报连上。实测 15:28–16:18 每 300 秒成对出现一次，两轮运行日志一致。现在改成「先探测、再改状态」：探测通过只确认状态（同状态不弹气泡、不新建 ssh），真的断了才停旧进程并重建。绝对状态机测试新增第 5 条断言：句柄为空但探测通过时状态保持已连接、零通知、零新建进程。
- **任务栏图标不再被放大到 24px**。实测 `WM_GETICON`：任务栏按钮会依次问 `ICON_SMALL(0)`/`ICON_BIG(1)`/`ICON_SMALL2(2)`，而我们三个都返回 0，外壳只能退回 Tk 的类图标（16 与 32 两枚）；任务栏按钮在 100% 缩放下按 24px 画，拿 16 放大就是我们看到的糊。另实测 `WM_SETICON(wParam=2)` 会被忽略（读回的还是 `ICON_SMALL`，16/16 或 24/24），所以不能单独给任务栏设一档。现在每个 Toplevel 建好后按 DPI 送 `ICON_SMALL = 24×缩放`、`ICON_BIG = 32×缩放` 两枚准尺寸 HICON，类图标继续兜底；`reme-helper-taskbar.ico` 的帧扩到 16/20/24/28/30/32/36/40/42/48/56/64/96/128/256，覆盖 100%–200% 缩放下外壳真正索要的每一档。
- **托盘图标少一次重采样**。pystray 的 win32 后端把 PIL 图存成单帧 .ico，再用 `LoadImage(LR_DEFAULTSIZE)` 取成 32×32 的 HICON；我们原先喂 64×64，等于让 Windows 连缩两次（64→32→16）。现在按 `32×DPI` 渲染，外壳拿到的就是 1:1 的源图。
- **深色模式下的勾选/单选指示框换成自制图**。Tk 自带指示框是 C 代码逐像素画的：13px 的圆和方块没有抗锯齿，深色底上那圈浅灰细线放大看就是一团糊。现在按主题画 13px（同尺寸，布局不动）的图，边缘用 4 倍超采样缩放；禁用态也是独立配色。
- **指示图踩过的坑（留给以后）**：第一版用 `tk.PhotoImage` 持有图片，设置窗口用例本身 PASS，但**进程退出时挂死**——Python 包装对象在解释器收尾时由主线程回收，它会跨线程调 Tcl 的 `image delete`，而 Tcl 解释器归 UI 线程所有。改成只在 Tcl 里 `image create photo <固定名> -file <png>`、不返回 Python 对象后，用例 7 秒内正常退出。
- **修掉「深色下切回浅色，勾选/单选指示框变成一团黑点」**。上一版换图时，layout 替换是「拿当前 layout 找 `Checkbutton.indicator` 再改成新元素名」；第一次改完树里就没有这个名字了，**第二次切主题找不到节点、原样写回**，于是切过去的主题仍然画着上一个主题的图——浅色底下看到的是深色那张，缩到 13px 就是黑点。现在每个样式名最初的 layout 先存下来，每次切主题都从它重建；Tk 图片也改成只建一次（删掉再建会让元素里那份引用失效）。真机抓图验证：深色起步、连续切三次，浅色始终白底灰边、深色始终深底浅灰边。
- **深色下禁用文字不再发糊**，也就是用户看到的「右下两个按钮好了、左下角【回到基线】还糊」：深色里 ClearType 的彩色边纹与浅色一样多，而禁用文字笔画细、核心亮不起来就看不清；另外两个按钮在有未保存改动时是启用态、文字亮，所以显得清楚。深色 `disabled` 由 `#aab3c2` 提到 `#c9d2e0`，勾选框与单选的禁用态一并受益。
- **指示框描边单独给一档颜色**（新增调色板键 `indicator_edge`：浅色 `#98a1ae`、深色 `#b9c3d1`）。以前描边取 `border`，深色下几乎与背景同色——就是用户说的「边缘没有变灰白色，对比不强烈」。
- 这一轮的两个复现工具留在仓库外：`codex-probe/ui_capture_probe.py`（`PrintWindow` 抓自己窗口，不碰桌面）和 `codex-probe/console_theme_capture.py`（在真实控制台里连切三次主题逐次抓图）。前者也用来做「带 ↺ 与不带 ↺」的对照，证明那个符号不影响中文字形。
- **禁用按钮文字发糊的真正原因：Tk 在禁用态给标签加了 `embossed=1`**。`alt` 主题的映射里写着 `TButton -embossed {disabled 1}`，也就是禁用文字会被**再画一遍浅色阴影**，笔画加粗、边缘起毛；启用态没有这层，所以同一行里启用按钮清楚、禁用的三个按钮糊。抓图实测：关掉后禁用态字形与启用态完全一致，只剩颜色淡一点。修法是在 `_configure_styles()` 的 map 里显式 `embossed=[("disabled", 0)]`（`TButton`、`TCheckbutton`、`TRadiobutton` 都加），并已验证 `style.lookup("TButton", "embossed", ("disabled",))` 由 `'1'` 变 `'0'`。（当时顺手把深色 `disabled` 提亮，事后确认那是误判驱动的改动，已在下面还原。）

- **更正 v1.0.19 里关于字体的一处误判，并把跑偏的改动还原掉**。实测这台机器上 Tk 的 `TkDefaultFont` **本来就是 `Microsoft YaHei UI 9`**（`font actual TkDefaultFont` 可复现），并不存在「中文走 fallback、英文走 Segoe UI」那回事；`_configure_styles()` 里那批显式字体的真实效果只是把 ttk 交互控件从 9pt 统一到 10pt（与界面里已经显式用 `FONT_UI` 的标签一致）。据此：
  - 保留显式字体，但把注释与主题测试的措辞改成「与 FONT_UI 对齐字号」，不再写「防回退」；
  - 删掉 `restyle_widgets()` 里为经典 `tk.Button/Checkbutton/Radiobutton/Entry` 加字体的分支（**全文没有这类控件，属于死代码**，而且真存在的话会把别人特意指定的字体覆盖掉）；
  - 深色 `disabled` 从 `#c9d2e0` 还原为 `#aab3c2`：当时提亮是为了治「糊」，而糊的根因是 `embossed`；关掉 embossed 后原色对比度 7.8:1（门禁要求 ≥6:1）已经够清楚，不需要额外提亮。

## v1.0.19

- **深色模式中文按钮不再依赖 Tk 的默认字体回退**。此前颜色和主题引擎已统一，但 `TButton`、勾选/单选、输入框、下拉框与表格仍未显式指定字体；英文走 Segoe UI、中文由 Tk/Windows 临时 fallback，在深色背景上明显发虚。现在所有 ttk 交互控件统一使用 `Microsoft YaHei UI 10`，表头用同字体粗体，普通 tk 按钮也同步；主题门禁同时检查深浅两套样式的字体完全一致。（这段结论里的「字体回退」判断是错的，见 Unreleased 的更正；保留项只有「统一字号」这一步。）
- **任务栏与小托盘图标一起提高清晰度**。状态托盘继续使用可带黄色隧道点的 `reme-helper.ico`；exe、任务栏和标题栏改用独立的 `reme-helper-taskbar.ico`，包含 16/20/24/32/40/48/64/128/256px 帧。两种图的16px有效轮廓都从旧12×12扩大到至少14×14，字母按小尺寸重新渲染；构建会生成、嵌入并校验两个资源。
- **ReMe 与 VM 隧道状态刷新间隔可配置**：20秒、1分钟、5分钟、10分钟、30分钟、1小时，新装默认5分钟、最低20秒，菜单修改立即生效。稳定状态下20秒档只做一次 localhost 健康请求、进程扫描与内存判断，不会重复建立SSH，压力很低。隧道首次连接、断开和自动重连现在按状态边沿发送事件通知；退出期间静默。主动启停仍立即更新黄色点，不等待周期轮询。
- **每次交互启动后在后台检查一次 reme-helper 更新**。检查不阻塞图标或 ReMe 启动；发现新版本才发托盘通知，已是最新或网络/匿名配额失败只写日志，不在每次启动时打扰用户，也不会自动安装。
- **修复纯托盘实例无法退出及启动/退出竞态**。托盘菜单回调以前在 pystray 自己的 Win32 消息循环线程中同步停止隧道、ReMe，再调用 `icon.stop()`；而 pystray 会在菜单回调返回后继续更新菜单，可能让 `WM_STOP` 一直等不到处理。原4秒兜底又只在用户曾打开控制台时才存在。现在菜单回调立即提示“正在安全退出”并返回，由后台线程清理；退出一开始无条件启动30秒最终期限。退出信号会取消仍在启动的健康检查/隧道等待，阻止新动作；后台线程等待动作锁释放后，再统一停止该动作可能刚创建的 ReMe 与隧道，退出期间不再发送迟到的“ReMe 已启动”气泡。阶段日志可区分等待动作、最终清理、UI收尾和消息循环停止。
- **主动启停 VM 隧道时，托盘黄色状态点立即同步**。隧道状态原本已经在操作完成时更新，但图标只由默认 20 秒周期的监控循环重画，因此用户先收到“已停止/已连接”消息，黄色点仍可能保持旧状态约 20 秒。现在启动成功立即显示、停止完成立即移除；周期轮询继续只负责网络掉线和自动重连，无需为了交互反馈缩短探测间隔。
- **控制台不再把已经成功运行的 Auto Dream 显示成“还没有整理记录”**。解析器以前把 ReMe Job 的返回摘要 `Integrated N unit(s)` 当成日志格式；当前 ReMe 实际记录的是 `DreamIntegrateStep finish success=... integrated=N failed=M`，所以两次真实成功记录都被忽略。现在以 `DreamFinishStep` 为一次运行的完成边界，显示最新一次成功、无变化跳过或失败，并从同一轮读取扫描与整合计数。
- **整理记录测试改用真实 ReMe 0.4.1.11 日志形态**，覆盖连续两次运行时选择最新结果、无变化跳过与失败；UI 门禁改为断言具体节点和扫描计数，不再让“还没有整理记录”这种非空错误文本通过。日志查找范围从最近 4 个文件放宽到 32 个，避免服务多次重启后记录被新日志挤出范围。

## v1.0.18

- **托盘注册失败会自动恢复**。Windows Explorer 有时会在旧 owner 窗口消失后继续保留通知区域记录；清理时间没有固定上限，期间新实例的 `Shell_NotifyIcon(NIM_ADD)` 会返回 0。pystray 0.19.5 只尝试一次并丢弃返回值，所以一次暂态失败就会永久变成“进程活着、图标不存在”。现在仅在首次注册失败时后台重试：前 15.5 秒密集尝试，之后每 15 秒一次，最多约 5 分钟；第三次重试仍失败才显示原有的故障对话框。任何一次成功都会立即停下，退出仍走原来的 `NIM_DELETE`。
- **纠正 v1.0.17 的过度归纳**：同一路径在外壳状态恢复后连续四次启动均为 `1, 1, 1, 1`，受控强杀后也能成功注册；所以“新路径第一次成功、之后必失败”只是当时 Explorer 状态下的八次观测，不能推出路径永久中毒。向图标宿主补发 Windows 原生的 `TaskbarCreated` 后，外壳状态恢复；这与同类应用读取 Explorer `TRAYDATA` 得到的残留记录证据一致。
- **重复 `NIM_ADD -> 0` 不再制造假警报**。健康图标收到 `TaskbarCreated` 时，pystray 会再次执行 `NIM_ADD`；Explorer 拒绝这个重复添加并不删除现有图标。探针现在保留已成功状态，并明确把这一行记成“duplicate add refused, existing icon kept”。
- **修掉 `test_theme_ui.py` 的 flaky 门禁**：布局与数量比较只纳入控制台本身及其普通子控件，排除 Tooltip、下拉弹层和隐藏 Tk 宿主这类异步出现的额外顶层窗口。它们不属于控制台布局，过去会把 UI 线程调度时机误报成主题回归。

## v1.0.17

- **注册失败时记录 `GetLastError`**。上一条探针只记了"返回 0"，说不出为什么；现在会带上原因码，**实测立刻给出了答案**：失败时是 `0x80004005`（`E_FAIL`）—— 外壳给的是一句无具体原因的失败。在同一路径连跑四次的对照里，`run 1 -> 1`、`run 2/3/4 -> 0`，与修复前完全一致。
- **记录一个被证伪的假设，免得以后重走**。曾假设缓存键是 *(可执行文件路径, hID)*（pystray 把 `hID = id(self)` 写死，而 `id()` 确定 ⇒ 每次运行相同），于是改成"每次运行都不同"的 hID —— **实测完全没有改变行为**，假设作废。相关代码保留为记录并停止调用。
  同一轮里还踩到一个值得记住的坑：把 `win32.NOTIFYICONDATAW` 换成普通函数会让 `ctypes.sizeof()` 抛 `TypeError: this type has no size`，`setup()` 于是在 `visible = True` 里直接炸掉 —— 表现是"进程在跑、图标从未出现"，**比原 bug 更难查**。要改这种结构体只能子类化（保留布局与 sizeof），不能替换。
- 已知事实汇总（截至本次）：**每次新路径的第一次注册成功、之后必失败**（两条路径、八次运行，无一例外）；失败原因码是 `E_FAIL`，比它更具体的信息拿不到。**在拿到更多证据之前不再猜。**

## v1.0.16

- **检查更新撞上限流时，说清楚是怎么回事**。用户实际遇到的提示是：

  ```
  检查更新失败：HTTP Error 403: rate limit exceeded
  ```

  准确，但毫无用处。匿名访问 `api.github.com` 是**每个出口 IP 每小时 60 次**，而且与同一网络下的其他工具**共用**这份额度 —— 很容易在无意中用光（本机就是：调试期间轮询发布状态把额度烧完，随后用户的检查更新跟着失败，与他的配置毫无关系）。
  现在会补一句：这是 GitHub 的匿名额度、是共享的、过几分钟再试即可、**不是配置问题**（识别 403 / 429）。

## v1.0.15

- **每次更新都在 `%TEMP%` 里漏掉一整个包（实测 201 MB）**。`download_and_apply_helper_update()` 用 `tempfile.mkdtemp` 建暂存目录，把下载的 zip 与解压结果都放在那儿；更新器把文件铺进安装目录后**只删掉自己**，从不删暂存目录，而 Python 侧是 `os._exit` 退出、也不会清。于是每次更新永久留下约 **50 MB**（那正是解压后的整包）。实测四次更新积了 4 个目录、共 **201.3 MB**。
  修在两个地方：① 更新器模板在 `:cleanup` 里 `rmdir /s /q "%WORK%"` —— 放在收尾段而不是成功分支上，是为了让"等不到旧进程退出而放弃"那条路径也一并清掉；② 启动时做一次兜底清扫，只动本应用自己命名的 `reme-helper-update-*`，且**只动一小时前的**（正在进行的更新，其暂存目录是刚建的，绝不能碰）。
- **托盘图标没能注册时，明确告诉用户**。这是「应用活着、用户却完全碰不到它」的那一类故障：进程正常、窗口正常、日志安静，唯独通知区里没有它的图标。实测代价是用户反复报告"点不动"、排查了三轮才靠新加的探针找到根因 —— 而在此之前，**唯一的线索是用户自己的描述**。现在注册失败会弹对话框说明原因与处置办法，并把 `GetLastError()` 一并记进日志（以前只记返回值为 0，说不出为什么）。
- **`notify()` 不再静默吞掉异常**。气泡是所有托盘动作的反馈通道，它坏掉的表现与"点了没反应"**一模一样** —— 正是本次最难分辨的那一类。以前是 `except Exception: pass`，现在至少留一行日志。
- **顺手清掉两个陈旧产物**：`src/settings-ui-test.log`（2026-09-11 的遗留，当前代码写在 `log/tests/`，它只是被 `.gitignore` 藏住了）与 `%TEMP%` 里已经泄漏的那 4 个暂存目录。

## v1.0.14

- **托盘加了诊断日志（这一次是"日志查不出来就加日志"）**。托盘「点了没反应」有两种**从外面看一模一样**的原因，之前的日志对二者都沉默：

  1. **外壳根本没把点击投递进来** —— 最典型的是点在了**残留的幽灵图标**上（那个进程早没了，图标却还留在通知区，Windows 10 的图标缓存 `IconStreams` 会留住它）；
  2. **点击到了，但菜单没弹出来** —— pystray 弹菜单前必须先 `SetForegroundWindow`（win32 后端 `_on_notify`），Windows 的前台锁定会让它失败，失败时 `TrackPopupMenuEx` 立刻返回 0。

  实测过：对一个存活的实例注入 `WM_NOTIFY`，菜单**能**弹出来 —— 也就是说应用侧是好的，问题在外壳到进程这一段，而这一段此前完全没有观测点。

  现在记录三件事：
  - **每一次托盘通知**（`lparam` 与它是什么：左键/右键/其他），以及处理完之后**前台窗口是不是自己**（不是的话菜单必然弹不出来）。一次用户交互一行。
  - **`Shell_NotifyIcon` 的返回值**。这一点尤其重要：**pystray 把这个返回值丢掉了**（`_message` 只调用、不看结果），所以 `NIM_ADD` 失败时没有任何异常 —— 窗口照建、注入消息照样能弹菜单，但外壳里根本没有这个图标，真实点击无处可去，日志一片安静。失败时还会把**调用者**一起写下来。
  - **启动时间线**（`icon created` / `icon shown` 各带耗时），1.0.12 修的那个"图标迟到 20 秒"如果回来，第一眼就能看见。
- **`sync_autostart_path()` 只在打包态生效**：从源码运行时 `sys.executable` 是 `python.exe`，照做会把开机自启改成 `python.exe`——实测踩到过一次。开发态没有"安装位置"这个概念，本就不该动注册表。
- **`monitor_loop` 不再对尚未注册的图标发 `NIM_MODIFY`**：1.0.12 把它的首轮改成立即执行之后，它会抢在 `visible = True`（`NIM_ADD`）之前去换图标，而那时外壳里还没有这条记录，必然失败。（首次显示前 pystray 自己也会发一次注定失败的 `NIM_MODIFY` —— 那是它的前奏，日志里已按预期处理，不再报成故障。）

## v1.0.13

- **两个版本行串台（真 bug，不只是措辞）**：`UPDATE_STATE` 被定义了**两次** —— ReMe 用的那份 `{checked_for, latest, at, error}` 与助手用的那份 `{checked, latest, newer, detail}`，**后者在模块加载时把前者覆盖掉**，于是两个检查共用同一个字典。两者都有 `latest` 键，所以「先查 ReMe、再查助手」之后，助手的新版本号会显示在 **ReMe 版本行**上——用户看到的就是「ReMe版本：0.4.1.11（有新版 v1.0.12）」。连带还有两处：`reme_upgrade_prompt` 会把助手的 tag 当成 ReMe 的升级目标写进给 AI 的提示词，反之亦然。现在拆成 `REME_UPDATE_STATE` 与 `HELPER_UPDATE_STATE`，各报各的结论。
- **托盘菜单重新分区**：`ReMe版本` 与 `ReMe助手版本` 分成两行；下面按同一顺序分成两组 —— ReMe 组（`检查 ReMe 更新…` · `复制 ReMe 更新步骤（交给 AI 执行）`）、ReMe 助手组（`检查 ReMe 助手更新…` · `下载并更新 ReMe 助手` · `复制 ReMe 助手更新步骤（交给 AI 执行）`）。原先两组的顺序是交错的，两个「复制…」也没点明是谁的。
- **检查更新与执行更新改走对话框**。用户主动点了这一项，他会**等着看结果**，而气泡会被系统的专注助手吞掉；「已经是最新」本来也没有别的反馈，用户只会以为点了没反应。更新成功尤其如此——进程马上要退出，气泡根本来不及被看见（实测用户就是因为这个以为更新失败）。
  现在四种情况都有对话框：已是最新 → 一个「好」；有新版本 → 「立即更新 / 稍后」；检查失败 → 「复制…（交给 AI 执行） / 关闭」；更新失败 → 同样是「复制…（交给 AI 执行） / 关闭」；更新已交出 → 「立即重启」。ReMe 与 ReMe 助手两条链路都如此。右键菜单项照旧保留。
- **对话框差点做成"看不见的窗口"**：`ui_dialog` 一开始照抄了既有写法 `dialog.transient(parent)`，而本应用的常驻根窗口**一直是隐藏的**（它只当 Tk 解释器用），控制台没开着时 `ui_parent()` 返回的正是它。实测 Tk 的行为是：**master 处于 withdrawn 时，设成它 transient 的 Toplevel 会跟着被 withdraw，`deiconify()` 也救不回来**：

  | 变体（master 为隐藏根窗口） | 结果 |
  |---|---|
  | `transient(parent)` | `ismapped=0 viewable=0 state=withdrawn` |
  | 不设 transient | `ismapped=1 viewable=1 state=normal` |
  | `transient` + `deiconify()` | 仍然 `withdrawn` |

  照抄的话，用户点「检查更新」会**什么都不出现**。现在加了一个 `attach_dialog()`：只在父窗口**真的可见**时才 `transient`；`choose_from_list` 有同样的潜在问题，一并走它。
- 新增文案全部进中英对照表（`--lang-audit` missing=0）。

## v1.0.12

- **托盘图标不再迟到 20 多秒**。启动路径上曾有三个**同步**调用挡在托盘图标创建之前：

  ```
  refresh_service_state() → seed_tunnels_wanted() → refresh_tunnels() → pystray.Icon(...)
  ```

  其中 `refresh_tunnels()` 要给每台 VM 起 ssh 并等探测结果——VM 不在线时**实测阻塞 21 秒**。后果是启动后的头 20 多秒里进程活着、却**一个托盘图标都没有**：纯托盘应用在这段时间完全无法操作，而用户看到的往往还是上一次被杀掉的实例留下的**幽灵图标**（点它没有任何反应，因为它的进程早就没了，而双击也永远不会产生 `ui: interpreter ready` 那行日志）。开机自启时最糟——登录时 VM 通常还没起来，于是每次开机的前 20 多秒托盘都是隐形的。

  修法：图标先立起来；`refresh_tunnels()` 移进 `monitor_loop` 的第一轮，并把那一轮改成**先探测、后等待**（原来是先等一个完整节拍）。另外两个调用留在同步路径上——它们是快的（本地健康探测、读配置），而且 `setup()` 里「ReMe 启动后启动隧道」的判断依赖前者的结果。

  **VM 不可达条件下的实测**（同一台机器、同一时刻）：

  | — | 启动到托盘窗口出现 |
  |---|---|
  | 1.0.10 / 1.0.11（修复前） | **≥ 20.0 秒**（其中一个实例实测 29.3 秒） |
  | **1.0.12（修复后）** | **1.67 秒** |

  隧道探测照旧执行，只是不再挡路：同一实例在启动 22 秒后照常打印 `tunnel auto-reconnect … ok=False`，此时图标早已可用。

## v1.0.11

- **README 重写，并对齐已发布的产品**。发布链这一轮的三处改动把原来的 README 变成了**错的**：它教用户运行 `reme-helper-<版本>.exe`（exe 早已去掉版本号）、说配置住在 exe 旁边（早已搬到 `%LOCALAPPDATA%\reme-helper\`）、并且完全没提自更新。三处都是"照着做会撞墙"级别的错误。
  顺带按成熟项目的惯例重排：**核心功能在前**（配置、运行服务、VM 隧道、接入的客户端），安装与三种模式居中，**开发与发布压缩成一节**；自更新只在安装那一节带一句——它是附带能力，不是业务功能，跟 CI/CD 一样不必占版面。中英两份同步重写。

## v1.0.10

- **`build.bat` 里那六行「找不到文件」不是噪音，是真 bug**：套件把日志写在 `log\tests\`（`tests/conftest.py` 里的 `TOOL` 就是仓库根），而每一处 `type` 都在**仓库根**找。于是构建脚本自己那句「失败就看 `<日志>`」**从来没有生效过一次**，失败提示里写的也是同一个错路径。与打包检查是同一类缺陷、同一个文件——诊断信息指向一个文件不在那里的位置。
- **`release.bat` 现在会校验分支与远端**：它本来就拒绝脏工作区，但不检查「在哪个分支上」和「这个分支与远端是不是同一个提交」。这两件事在第一次发版前是**我手工查的**——而手工查的事情，迟早会不再有人查。现在除非分支是 `RELEASE_BRANCH`（默认 `main`，可用 `REME_RELEASE_BRANCH` 覆盖）且 `HEAD` 与上游是同一个提交，否则拒绝打 tag。比较的是 **SHA**，不是解析 `git status`——SHA 才是事实。

## v1.0.9

- **自更新根本不会完成（1.0.7 与 1.0.8 都中招）**：更新器脚本的等待循环写成 `tasklist /fi "…" | find /i "…"`，而它是被 `CREATE_NO_WINDOW | DETACHED_PROCESS` 启动的——**没有控制台**。在这个上下文里 cmd 的内部管道不工作：`tasklist.exe` 早已退出，而 `find.exe` 永久阻塞在 stdin 上不再返回。后果是更新**静默地永远不发生**：托盘已经说过「更新已开始，本窗口会关闭」，应用也真的退出了，然后就没有然后了——用户拿到一个关掉的程序和一个没做的更新。
  隔离实验：同一个脚本带控制台跑，管道 0.13 秒完成；换成产品实际的启动方式，无限挂起。把子进程 stdio 指向 `DEVNULL` **修不好**；去掉管道能修好。现在 `tasklist /nh` 写到文件、`find` 读那个文件，全程无管道。
  这个 bug 逃过了最初的自测，因为那次是在**控制台里手动跑那个 bat**——验了脚本逻辑，没验它被启动的上下文。
- **新增 `--check-helper-update` 与 `--helper-update`**：更新流程的无头孪生入口，与托盘那两个菜单项走**完全同一段代码**，只是不需要点菜单。加它的直接原因是这台机器上合成输入完全不落地（同 `--quit` 的理由），而更要紧的是：**要验的是发出去的那个 exe**，源码态验不到它。`--helper-update` 在交出更新后按更新器的要求立刻退出，好让它能替换文件。
- **诊断参数的输出固定成 UTF-8**：`--smoke` / `--release` / `--lang-audit` / 新增的两个更新参数，意义都是让脚本与 CI 读到结论，而结论是中文的。stdout 被重定向时 Python 用 locale 默认编码（本机 cp936）写出去，读的人只见乱码——测试套件在 CI 上踩的是同一个坑。冻结的 noconsole 态下没有 stream，这段整块包住。

## v1.0.8

- **装过 1.0.6 的机器升级后不再丢自启**：1.0.6 的 exe 带版本号，它的 `HKCU\...\Run` 值指向 `...\reme-helper-1.0.6\reme-helper-1.0.6.exe`。把新版**解压覆盖**到那个目录（手动替换，不是走更新器）之后，被指向的文件已经不存在，而没有任何东西会重写这个值——`set_autostart()` 只在用户点菜单切换时才跑。结果是下次开机静默失效，用户只会觉得「自启莫名其妙坏了」。现在启动时会把自启值修回当前 exe（`sync_autostart_path()`）：只在自启开着、且存的值与当前路径不一致时才写，因此幂等；顺带也修好「整个文件夹被移动/改名」。

## v1.0.7

- **第一次真发版暴露并修掉的三个问题，全在「本该解释失败」的那条链上**：
  - `--smoke` 断言了 `<ReMe 根>\config\app.yaml` 与 `app-full.yaml` 存在。这两个文件是应用**按需**写进用户自己那份 ReMe 的，官方 wheel 一份都不带（只有 `default` / `beam` / `demo` / `lme`），CI 上更没有 `config/` ⇒ 这两条在**任何干净机器上必假**，只在开发机上（应用早就写过）碰巧为真。它和紧挨着的注释（「别人装了官方 ReMe 时 config/ 里一份都没有」）本来就自相矛盾。真正的检查是那条上方的临时目录块：三种模式都要能**只靠官方包**推出来。
  - `main()` 结尾的 `os._exit()`（必须保留，否则 Tk 会以 `Tcl_AsyncDelete` abort）**不刷新 stdio 缓冲**。stdout 是控制台时无所谓；是**管道**时（CI 与所有构建脚本给的都是管道）Python 会块缓冲，`--smoke` / `--release` / `--make-icon` 的诊断随进程一起消失——CI 日志里连 `app_dir=...` 那行都没有。现在退出前手动 flush。
  - 打包检查失败时 `build.bat` 只写一句「See `<release>\log\smoke.log`」，而那个文件只存在于跑构建的那台机器上，CI 上随 runner 销毁。`--release` 那道门禁一直是正确的（goto + `type` 日志），smoke 与 ui-check 现在与它一致。
  - `--smoke` 的检查顺带改成**具名**，与 `--release` 一样报 `FAIL missing=<名字>`；以前是裸的 `True/False` 列表，定位失败项只能靠手数下标。

- **`--quit`：脚本可以请正在运行的实例退出了**：原来只有托盘菜单能停进程，而这台机器上合成输入完全不落地（`SendInput` 的移动与键盘都是空操作，只有 `SetCursorPos` 有效），agent 与远程操作者都点不动菜单——构建脚本因此卡死（`build.bat` 拒绝在任何 reme-helper 运行时构建：文件会被锁住，两个托盘还会抢同一份配置、服务与隧道）。`--quit` 只写一个请求文件就立刻返回；运行中的实例在专用循环里（1 秒节拍）发现它，走与托盘「退出」**完全相同**的清理路径（清理抽成了 `begin_shutdown()` / `shutdown_tray()`，只此一套）。
- **配置搬进用户数据目录**：`config.json` 从 exe 旁边移到 `%LOCALAPPDATA%\reme-helper\config.json`。理由是原地更新要能整目录替换——配置住在程序目录里，更新器就得为某一个文件写例外。首次运行时自动播种：新装用户拿到包里的出厂模板，老用户拿到自己那份（**只复制、不删除**，旧文件留作回退材料），幂等。
- **exe 定名 `reme-helper.exe`（不再带版本号）**：开机自启的注册表值存的是 exe 的完整路径，带版本号的名字会让每次原地更新都留下一个指向旧文件的残留项。发布目录与 zip 仍然带版本。构建脚本相应引入 `APPNAME`，并补了一条「包是不是空的」断言——`--name` 与 robocopy 的源目录一旦脱节，robocopy 会静默拷 0 个文件而返回码又低于 8。
- **打包自检读的是随包的出厂模板**：`build.bat` 用 `REME_HELPER_CONFIG` 把 `--smoke` / `--ui-check` / `--release` 指向发布目录里那份 `config.json`。没有这个覆盖，配置搬家后 `--release` 会读到开发机上的活配置，它自己的 `llm empty` / `no personal targets` 断言必然失败。
- **测试套件不再死在 runner 的编码上**：`tests/test_i18n.py` 在 CI 上报 `UnicodeEncodeError: 'charmap' codec can't encode characters`，本机却是过的。检查名是中文，而 runner 的 stdout 是管道 ⇒ Windows Python 用 locale 默认编码（cp1252）而不是 UTF-8 ⇒ 第一句非 ASCII 打印就把套件打死，根本轮不到报告。修在两层：`tests/conftest.py` 把 stdout/stderr `reconfigure` 成 UTF-8（`errors="replace"`，报告阶段永不崩），两个工作流加 job 级 `PYTHONUTF8=1`（套件之外的步骤也打印中文）。
- **手动触发 release 工作流现在一眼看得出来是「只构建」**：`run-name` 会写 `build only (no release)`。行为本来就是这样（发布那一步卡在 `refs/tags/v` 上），只是以前在列表里看不出来，容易被当成一次真发布。
- **开发态的 `src/config.json` 也进了 `.gitignore`**：应用在开发态把配置写在 `src/`，而忽略规则只盖了仓库根，于是保存过一次设置就会冒出一个带 LLM 端点与 VM 目标的未跟踪文件。

## v1.0.6

- **CI 真的跑得起来了（第一次推送是红的）**：两套工作流都先在工作机上装一份 ReMe（`H:\Tools\ReMe`，版本与开发机一致）再跑门禁。测试套件与打包自检都是**集成门禁**，不是纯单元测试：它们要读官方 `default.yaml`、要用 venv 里的 Python 报包版本号、要 `reme.exe` 存在——干净 runner 上这三样都没有，第一次推送的 `tests` 就挂在 `FileNotFoundError: 官方default配置不存在`。装 ReMe 的动作抽成 composite action `.github/actions/setup-reme`（`subst H:` 造出默认根目录，`pip install reme-ai` 不带 `core` extra——没有一道门禁会真的启动服务），两个工作流共用一份版本钉，并在装完后自检三个文件与版本号。
- **文档合并为单一 `docs/`**：删掉与之并存的 `docs/`，改为按语言分目录——`docs/zh/`、`docs/en/` 下各有 `setup.md`（接入文档）与 `configuration.md`（配置参考），`skills/capture.mjs` 是共用一份的 Codex 捕获脚本。两个近似同名的目录只会让人分不清「哪份要发、哪份给人看」；现在 `docs/` 既是运行时被应用读取的目录，也是唯一的文档目录。
- **Skill 只装一处**：`~/.agents/skills/<名字>/` 是用户级规范位置，Codex 与 DeepSeek Harness 都读它；此前 clear-code 同时存在于 `~/.agents/skills/` 与 `~/.codex/skills/`，实测在 Codex 里被加载**两次**（同名 skill 出现两遍），已删除 Codex 侧的副本。README 增加「Skill installation」一节写明这条规则。
- **README 重写为 GitHub 风格**：英文 `README.md` 为主、中文 `README.zh-CN.md` 同构，结构与 clear-code 对齐（定位一句话 + 配置什么 + 接入什么 + 开始使用 + 仓库结构 + 构建 + 数据边界），去掉评判性措辞，改为陈述本工具负责的部分。
- **隧道会自动重连（修掉两个真实故障）**：① 启动时 ReMe 已经在跑的话，`start_service` 会提前返回，挂在它后面的「启动隧道」根本不执行——「ReMe启动后启动隧道」这个勾选项等于失效，用户得自己去托盘点一次；② ssh 进程中途消失（网络抖动、VM 重启）时，旧实现只更新状态、从不重启，隧道断了就一直断着。现在 `TUNNEL_WANTED` 记住「这条隧道应该是连着的」：启动按配置播种，掉线后由健康检查接回去；用户手动停过的隧道不会被自动拉起。判断可用性改用直接的健康探测（`service_up`），而不是监控线程的缓存值。`test_helper.py` 新增 5 条不依赖真实 VM 的语义断言。
- **日志不再堆积、也不再散落在仓库根**：应用自己的日志移到用户数据目录（`%LOCALAPPDATA%\reme-helper\log\reme-helper.log`）并改为**滚动日志**（单文件 1MB、保留 3 份备份 `.1`…`.3`，约 4MB 上限）；单实例守卫之外的升级重叠场景会退回普通 FileHandler（Windows 下另一个进程持有文件时无法改名，宁可这次不滚也不要启动失败）。放到用户数据目录不是洁癖：应用运行时会一直持有该文件，放在包里则构建永远清不干净 release 目录（实测 rmdir 直接失败）。
- **运行期产物集中到 log/**：`--smoke` / `--ui-check` / `--release` / `--lang-audit` 的结论与 `i18n_review.md` 从程序目录根改到 `log/`，测试脚本的日志改到 `log/tests/`。开发态按仓库根走（`RUN_DIR`），不再把 `src/log`、`src/*.ico` 这类文件混进源码目录。发布包里不含任何 log 目录。
- **仓库结构整理**：源码进 `src/`（`main.py` / `i18n.py` / `guide.py`），测试进 `tests/`（新增 `conftest.py` 负责把 `src/` 加进 `sys.path`，并顶掉 `test_settings_ui.py` 里那条写死的本机绝对路径），工具脚本进 `scripts/`，维护者文档按语言分进 `docs/en`、`docs/zh`。根目录只留 `build.bat`（薄包装 → `scripts/build.bat`）与 `release.bat`（打标签触发 CI 发布）。`docs/` 保持原位：它是运行时被应用读取的接入文档，不能移动。
- **构建入口与 SCX 一致**：`build.bat` 直接构建并在**成功后自动启动新版本**（要只构建用 `build.bat norun`），`build.bat release` 额外跑打包版自检，`build.bat clean --force` 清缓存与产物。
- **中英双份 README**：`README.md`（英文为主，结构与 clear-code 对齐：一句话定位 + 为什么需要 + 能力 + 安装 + 构建 + 数据边界）与 `README.zh-CN.md`（同构中文），互相链接；配置参考也补了英文版 `docs/en/configuration.md`。
- **界面按使用顺序重排**：安装区四个按钮改成「复制安装提示词 · 打开官方文档 · **阅读接入文档** · **复制接入文档**」——先把 ReMe 装起来，再看怎么把客户端接上去；阅读在复制左边，符合「先看再交出去」的实际用法（提示文案里「左边的复制」也一并改掉了）。
- **文案去术语**：文档标题从「ReMe 接入作业书」改成直白的「把 Codex 与 DSH 接到 ReMe（接入 Agent 文档）」；「验收清单」改成「做完怎么确认」；英文侧的 `Integration Playbook` 改成 `setup guide`。界面里剩下的都是具体动作，不写行话。
- **发布目录结构**：产物统一到 `release\reme-helper-<版本>\`（不再按时间戳堆 `out\`），构建中间物收进 `.cache\`；同版本目录已存在时拒绝覆盖，保证一版一目录、可复现。`build.bat clean [--force]` 清缓存与产物。
- **发布配置脱敏**：发布包里的 `config.json` 由 `scripts/make_release_config.py` 从出厂默认值生成，不含开发机的 ReMe 路径、LLM/Embedding 端点与 Key、VM 目标；校验用**白名单**（每个值只能是空值/布尔/固定值），以后谁往默认值里加了个人数据都会让构建失败，而代码里不需要写下任何开发者标识。源码里的默认 VM 目标也换成了示例值（`ubuntu@192.168.1.100`）。
- **新增 `--release` 发布自检**：在冻结环境里校验出厂配置干净、图标与托盘菜单建得出来、此刻没有别的实例在跑、接入文档随包分发；`build.bat release` 会把它作为发布前的最后一道门。
- **仓库工程化**：`.gitignore`（构建产物、日志、本机 `config.json`）、MIT `LICENSE`、`requirements.txt`、GitHub Actions（`tests.yml` 每次推送跑全部测试；`release.yml` 打 `v*` 标签时构建并发布 zip + sha256）、`release.bat`（本地打标签并推送，构建交给 CI）。
- **文档重构**：README 改成面向使用者的入口文档，历次更新记录移到本文件，配置字段与变量等技术细节移到 `docs/zh/configuration.md`。

## v1.0.5

- **接入文档（`docs/`）+ 阅读/复制按钮**：把「把客户端接上 ReMe」这件事的完整做法写成一篇接入 Agent 文档，随工具分发（中英各一份，按界面语言取）。
  「运行与模式」区多了 **`阅读接入文档`** 与 **`复制接入文档`**（先读、再复制）：复制会把整篇（含附录 A 的 Codex 捕获脚本）放进剪贴板，提示粘贴给 AI 即可替你完成接入；
  阅读复用控制台说明的同一个窗口渲染，正文里的 `<REME_PORT>` / `<REME_WORKSPACE>` 会在打开/复制时换成当前配置的真实值。
  脚本在文件系统里只留一份（`skills/capture.mjs`），复制时才拼接，避免两处内容漂移；「路径与入口」窗口里也能找到这篇文档。
- **单实例保护**：托盘程序只允许一个实例。后启动的实例会先抢命名互斥体，抢不到就提示「已在运行」并退出——默认配置下工具会在启动时拉起 ReMe，
  两个实例同时起来会把「谁在管服务、谁在管隧道」搅乱。互斥体名字不带版本号，所以升级期间新旧版本也互斥。
  诊断参数（`--smoke` / `--ui-check` / `--release` / `--lang-audit` / `--make-icon`）不受影响，仍可在工具运行时执行。
- **发布打包（`build.bat`）**：版本号从 `main.py` 的 `VERSION` 读取（单一来源）；构建前拒绝任何版本的 `reme-helper-*.exe` 在跑；
  产物统一写到 `release/reme-helper-<版本>/`，同版本目录已存在就拒绝构建（一版一个目录，发布可复现）；`clean [--force]` 清缓存与产物。
  构建中间物全部收进 `.cache/`（PyInstaller 的 dist/work/spec 与按需创建的 venv），源码目录不再被 100MB+ 的 `build/` 污染。
  发布前逐项校验：`exe`、接入文档、捕获脚本、`smoke`、设置窗口 `--ui-check`、打包版 `--make-icon`，以及 `--release`（冻结环境 + 出厂配置干净 + 图标与托盘菜单建得出来）。
- **发布配置脱敏（`make_release_config.py`）**：发布目录里的 `config.json` 由出厂默认值生成，**不含**开发机的 ReMe 路径、LLM/Embedding 端点与 Key、VM 目标；
  脚本自带自检，一旦模板里还剩疑似本机数据就直接失败，不让它进发布包。
- **包体积优化**：排除本工具用不到的 `numpy` 与 PIL 的 `avif`/`webp` 解码器（实测合计约 34MB），整包从约 70.7MB 降到约 34.5MB。
- **首屏与措辞**：README 重写为面向使用者的入口文档，本文件承接历次更新记录；界面文案去掉内部术语，直接说做什么。

## v1.0.4

- **中英对照表重做（`i18n.py`）**：全部界面文案集中到一张表里，一行一条「中文 → English」，改文案时两列并排看就行。
  - 翻译按**最长片段**替换，所以「已保存：xxx（窗口保持打开）」这类拼接句、插在句子里的模式名都会整体变英文；未收录的文案自动回退中文，不会出现空白。
  - 托盘右键菜单改为**展开时求值**：切换语言后右键立刻是新语言（旧版菜单文案在启动那一刻就定死了，这就是「切了英文右键还是中文」的原因）。
  - `python main.py --lang-audit` 列出没翻的中文，并生成 `i18n_review.md`（左右对照表，方便逐条检查翻译是否得当）。
  - 两道自动化门禁：`test_i18n.py` 扫源码里出现的**每一条中文**，必须都能翻成不含中文的英文；`test_en_mode.py` 把控制台真的切到英文，逐屏扫描整棵控件树，任何中文残留都会红灯。
- **修掉「切换几次后控制台打不开」**：根因是每开一次窗口就新建一个 Tk 解释器，而 Tk 对象只属于创建它的线程——托盘回调跨线程碰 Tcl 会永久卡死托盘线程；隐式默认根窗口还会让新解释器抛 `main thread is not in main loop`，窗口建到一半就死了（打包版没有控制台，于是只表现为「点了没反应」）。现在全进程只有一个 Tk 解释器 + 一个常驻 UI 线程：任何线程要碰 Tk 都走请求队列，关窗只销毁窗口、切语言只重建窗口内容。`test_console_lifecycle.py` 专门回归这条路径（反复切语言/主题 8 次、关掉再开 3 次、重复点击复用同一个窗口）。
- **托盘菜单瘦身 + 打开指引**：托盘里 7 个「打开X」收敛成「打开 workspace」+「打开指引（文件在哪）…」；后者打开「路径与入口」窗口（目录 / workspace / 当前配置 / 官方 default / .env / 日志 / 说明，逐行可打开或复制路径）。测试锁死了这个形状：删掉的项目不允许再回来。
- **控制台说明改成内置内容**：以前是从 ReMe 安装目录读一份 Markdown——那份文件是某台机器上写的（路径、SSH 别名、验证日期都是私人的），普通用户装完 ReMe 也不会带着它，于是「说明」要么打不开、要么泄露你的目录结构。现在正文随工具分发（`guide.py`，讲通用做法，只有「本机路径」一节在打开时现场取值），并且整篇走同一张中英对照表，英文模式下自动是英文；测试会检查内置正文里不含机器专属路径。
- **API Key 按密码框的常规做法**：已经配置的 Key 会载入并显示为掩码，旁边一个「显示」开关可以看明文，留空＝不改、直接改这里即覆盖。以前字段是空的、只写「已配置」，看着像配置没读出来。
- **`.env` 与保存值不一致时以 .env 为准**：ReMe 真正读的是 .env，所以界面现在按 .env 校正（并提示校正了哪几项），保存后再写回 config.json，两边不会长期打架。
- **禁用态文字不再发虚**：浅色 `disabled` `#9ca3af`（对比度 2.2）与深色 `#6b7280`（3.4）都调亮到 4.5 左右，禁用按钮/链接的文字清晰可读但仍明显弱于正文。
- **主题一致性修复（浅色/深色）**：三个真实故障一起修掉——① 浅色原先用 Windows 原生 vista、深色用 clam，两个引擎的控件高度不同（27px vs 33px），切一次主题整页位移，而且 clam 下自建的分段按钮样式在 vista 里不存在、退化成黑块；现在两种主题共用同一个 ttk 引擎（`alt`），布局逐像素一致。② `restyle_widgets` 原来只改背景不改前景，深色切浅色后 `tk.Label` 还是近白字，浅底上「看不清」；现在按语义映射把前景色一起换（muted/warn/ok/link 仍是各自语义色），系统默认色一律用主题色兜底。③ clam 在这台机器上把勾选框「选中」画成 ✗、未选画成实心块，含义正好反了；换成 `alt` 后是标准的空框/绿色对勾。新增 `test_theme_ui.py` 当门禁：切主题前后逐控件比对几何（位移即红灯）+ 对比度检查（禁用态要求 ≥ 6:1、次要文字 ≥ 4:1，太低就是「发虚」的来源）。另外：托盘切主题时若没开着控制台，以前没人消费挂起的主题标志，接着打开的「打开指引」/说明/VM 对话框会用旧样式（看着还是上一个主题）——现在 UI 线程的请求泵每轮都会先落地主题，再建窗口。
- **故障不再静默**：Tk 回调里的异常会写日志并计数；`--ui-check` 改为「真的等窗口建出来 + 没有 UI 异常」才通过，静默失败会变成构建红灯。

## v1.0.3

- **深色模式**：控制台右上角按钮或托盘「深色模式」切换，选择会被记住；深色下使用 `clam` 主题（Windows 原生主题忽略颜色设置）。
- **中英切换**：控制台右上角 `English / 中文` 按钮或托盘「English / 中文」切换；覆盖托盘菜单、控制台主要界面、按钮、字段标签、功能表、弹窗与提示（词表见 `i18n.py`，一行一条中英对照；未收录的文案自动回退中文）。
- **「立即整理一次」防重复与结果回显**：运行期间按钮禁用（托盘/客户端触发不受影响），结束后从 ReMe 日志解析并显示上次整理结果（`写入 N 个节点（扫描 M 个文件、其中 K 个有变化）` 或 `判定无新内容，直接跳过`），可点「刷新整理记录」重读。
- **未安装 ReMe 的首屏引导**：状态条「服务」显示红色的**未安装**；保存按钮禁用并给出悬浮说明；托盘隐藏式提示「未检测到 ReMe —— 复制安装提示词」，并把启动/停止/重启等项按安装状态禁用。
- **按钮精简**：底部栏去掉`查看官方default`与`创建/打开.env`，LLM 区块去掉`写入 .env`（保存会自动写 .env），两个入口移到托盘的「打开…」组。

## v1.0.2

- **界面信息层级重做**：顶部状态条（模式 / 服务 / LLM / Embedding / 未保存改动）、编号区块标题 + 一句说明 + 细分割线、左标签列 + 右控件列、字号层级、宽屏内容列限宽居中；功能表按「记忆的产生 / 检索与成本 / 界面与接入」分组，效果摘要留在表里、完整说明进 `?` 悬浮。
- **LLM / Embedding / 记忆管道的真实测试**：LLM「测试连接」发带 JSON 要求的真实请求并判断结构化输出（auto_memory / auto_dream 依赖它）；Embedding「测试」检查端点确实提供 embedding、维度一致、以及近义对相似度高于无关对；测试前先自检凭据，缺哪个变量就点名。
- **记忆管道档位化**：扫描天数、单次最多沉淀、整理计划改成下拉档位，配实时效果预览（下次整理时间、扫描范围、调用上界、产出位置）。
- **保存行为**：`验证并保存` 成功后窗口保持打开、基线即时刷新、Toast 说明结果（含服务是否按新配置重启）；失败会回滚 `config.json`、`.env` 与运行中的服务模式。
- **回到基线与改动追踪**：基线＝你本次的起点；凭据永不参与复位；`待保存：…` 计数与禁用态门控。

## v1.0.1

- LLM / Embedding 配置注入生成的 ReMe 配置（`components.as_llm` / `components.as_embedding`），凭据写入 `.env`。
- 记忆管道参数（scan_days / max_units / dream_cron）可调并可即时整理。
- MCP 工具暴露（`service.jobs`）自定义允许列表：勾选后写入允许列表，不勾选沿用 ReMe 默认。
