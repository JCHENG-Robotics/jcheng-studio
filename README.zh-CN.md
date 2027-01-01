# jcheng-studio

[局域网数据工作台与部署](docs/LAN_WORKBENCH.md)

**简体中文** | [English](README.md)

> 状态：**实验性**，2027-01-01。版本 1.0.1，为 v1.0.0 之后的
> 未发布候选（唯一来源 `VERSION`），契约采用
> `jcheng-interfaces` v0.9.0（`sha256:e2688e93…`）。已部署网关可能仍报旧契约；
> Studio 会校验实际 `/v1/contract` 哈希，不匹配时拒绝回放，除非显式设置
> `ARMPI_GATEWAY_V1_CONTRACT_HASH` 指向已审查的部署哈希。本产品为 **JCHENG
> Studio**；从 `jcheng-manipulation` 迁入的冻结控制台保留为
> **ArmPi Debug Studio（历史基线）**。
> 已从 `jcheng-manipulation` 冻结基线迁入 ArmPi Debug Studio 控制台，并实现只读
> `/v1` REST 客户端（health、contract、state、safety）与只读 `/v1/ws/state` 订阅；
> 已用 mock 网关和真实的 `jcheng-system` 只读网关验证。M2a 操作会话存储、M2b
> 关节/夹爪意图转发与 M3 离线会话回放已实现；系统 lease 可由操作员提供，或由
> Studio 在每次意图时自行申请并释放，Studio 不持有租约权威，也不续租。M2b 的
> `/v1/motion/execute` 超时现按命令时长计算（`max(timeout_s, duration_s + 10 s)`）；
> 此前固定的 2 s 超时曾在真实 3.0 s step 中途触发并导致快速停止；2026-12-01
> 一次受监督的 3.0 s step 已在真实网关上完成。M5 新增遥操作面板：轮询只读 teleop 状态 API，并提供
> 一个需显式开启的系统停止代理（`POST /v1/motion/stop`），不持有 lease、不执行运动。
> 2026-11-28 新增设备优先控制台：设备选择页、`/api/devices` 设备目录，以及
> ArmPi Ultra、PiPER X 与 AR5 的设备工作区。2026-11-29 新增 PiPER X 回放面：
> 把一条 `JOINT_TRAJECTORY` 的 validate/execute 意图转发给 `jcheng-system`
> PiPER 网关，轨迹是 Studio 本地的 JSON 文件；每次调用由 Studio 向系统申请
> 短租约并释放，不持有租约权威、不打开设备。2026-11-29 新增设备控制台 router：
> `configs/consoles.yaml`、每设备一个逻辑后端、picker 受门禁切换；单设备
> `ARMPI_DEVICE` 控制台仍保留。每个控制台有独立的 adapter、状态、DB 和安全门禁；
> 运动/租约/停止锁存期间拒绝切换。PiPER 采集服务连接时回放被拒绝（同一 CAN
> 写者）。v0.10.0 还新增 PiPER 采集（示教）面与一键采集栈启动脚本
> `tools/studio/start_capture.sh`。2026-11-30 新增注册位姿（起始位姿、视野垂直位）
> 与「到达」规划、一键执行（`validate` 通过后立即 `execute`，系统确认短语由界面
> 内部传递）以及回放面并入 `/devices/agilex.piper-x/joints`；同日完成首次真实
> 示教 episode（EP50）导出/回放与首次注册位姿到达。同日完成物理停止测量：系统
> `STOP_LATCHED`、回放 `ABORTED`（HTTP 停止 23 ms），固件进入 emergency-stop/standby，
> 无抱闸臂在停止后移动（j2 −10.3°、j3 +6.6°、j4 +15.1°，最终超出固件包络）；一帧
> vendor resume（`0x150 emergency_stop=0x02`）清除急停，臂回到 standby。2026-11-29 首次
> 通过本控制台完成 PiPER 受监督回放并记录在 `jcheng-system/e2e/reports/20261129_piper_replay/`：
> **Partially verified**；停止不是保持、也不是物理急停，下一次 CAN 运动前必须支撑/复位
> 机械臂并确认在包络内。2026-12-01 完成 M4 受监督硬件验收：一次经授权的 Studio
> `JOINT_STEP`（joint1 +0.03 rad / 3.0 s）在真实网关上走到 `COMPLETED`，总线复核
> 最终目标，系统停止锁存已武装但未触发。2026-12-02 设备层与实测 PiPER X 证据
> 对齐（零点、小范围跟踪与夹爪闭合行程显示为已实测；关节极限与夹爪全行程/力仍
> 未测），健康且已认证网关上的停止锁存改为只读展示并给出停止原因，不再把整个
> 控制台降级；设备切换在未知设备状态下故障关闭（fail closed）并串行化并发切换。
> 2026-12-03 退役旧运动传输（T12-B）：`/api/motion/execute`、`/stop` 与
> `/api/chassis/pulse` 始终返回 410 `LEGACY_MOTION_DISABLED`，旧双重开关被忽略，
> 硬件旧派发已移除；内部 Mock execute/profile/stop/chassis 仍保留并标记
> `simulated: true`（T12-A）。同日 PiPER 总览页整合为两路相机画面，完整档案移至
> 诊断页之后；独立的相机预览 relay 同日加入后又被移除，因此 Studio 不直接打开
> 或预览 PiPER 相机。
> 机器人侧网关仍不在本仓库。
> 英文为正式版本，见 [README.md](README.md)；本文为中文对照。

`jcheng-studio` 是 JCHENG 生态的 L4 操作台，也是 ArmPi Debug Studio 在生态中的
归属仓库。它是面向人的界面：连接与诊断、关节与夹爪调试、轨迹检查和实验记录。
它只通过 HTTP/WS 访问 `jcheng-system` 网关：不加入任何 DDS 域、不打开设备、
不在本地执行运动。它提出的每个动作都由系统层校验并执行（或拒绝）。

## PiPER X 离线诊断 (2026-12-08)

[Studio viewer](https://github.com/JCHENG-Robotics/jcheng-studio/pull/54) 可读取操作员选择的 KIC 诊断导出，并显示其中的阻塞项、模型状态与标定证据。网关未配置时也可使用。

## 进展（截至 2026-12-17）— 1.0.0 发布

- **ST-15 在 Studio 侧关闭（`FIXED_VERIFIED`；上游缺口仍存在）。** 采集回合列表为
  每行附带基于可观察字段的规范 sha256 `revision`；`PATCH`/`DELETE` 要求
  `If-Match`，缺失（428）或过期（409）的 revision 在到达操作侧服务前即被拒绝，
  封住列表重排竞态。上游未提供质量时显示 `未评估`；上游提供
  `quality`/`export_manifest` 时如实显示。上游采集服务仍只提供列表索引，没有
  稳定的 episode id、质量报告或导出清单；该外部依赖已记录在 findings ledger 中，
  并未随本版本关闭。
- **ST-16 关闭（`FIXED_VERIFIED`，重构经测试验证）。** 将 `piper_replay_ops.py`
  从约 2005 行降至约 1050 行，拆出策略、预览令牌、采集守卫、准入、规划、状态、
  恢复与轨迹存储模块，行为与全部回放测试保持不变。
- **ST-22 在自动化审计范围内关闭（`FIXED_VERIFIED`）。** 新增
  `frontend/e2e/accessibility.spec.ts`（axe-core 扫描 15 个页面的 WCAG A/AA、
  skip link、事件行键盘选择、1280px/390px 溢出），修复品牌/侧栏可访问名称与
  textarea 焦点样式；审计记录见
  [`docs/audits/ACCESSIBILITY-AUDIT-20261217.md`](docs/audits/ACCESSIBILITY-AUDIT-20261217.md)
  与 [`evidence/20261217_accessibility_audit/README.md`](evidence/20261217_accessibility_audit/README.md)。
  该结果仅为 Chromium 自动化扫描，不包含 NVDA/VoiceOver 人工验证、Firefox/Safari、
  实体移动设备或 VPAT/ACR。
- **PiPER 审查与 DexHand 反馈证据（#73）。** 审查快照保留 PiPER 采集元数据、
  结构化关节映射与证据摘要（#72；以离线 000003 索引和两个模拟 Thor 快照形状
  核对）。DexHand 反馈重新武装看门狗（#71）在 3 秒未收到 `0x281` 反馈后重发两个
  已记录的非运动配置帧（最多每 5 秒一次，运动期间不发送）；自动恢复已离线验证。
  #73 记录了受影响台架上的人工反馈恢复，属于**声明性**操作员记录：本仓库未提交
  台架证据包。
- **1.0 发布完整性。** 生成 `release/1.0.0/sbom.cdx.json`（CycloneDX 1.5）、
  `release/1.0.0/lock-snapshot.yaml` 与 `SHA256SUMS`，由
  `tools/studio/release_artifacts.py` 生成并校验。附注标签 `v1.0.0` 指向发布提交
  `fef50a6`（远端标签对象 `6728dc9`）；已提交的锁快照中 `source.commit: null`，
  因为它无法包含自身提交的哈希。
- **许可证与 Reviewer 签署（记录为声明）。** MIT 许可证获批（版权
  `Kewei (Jericho) Cheng`，2026）；`THIRD_PARTY_NOTICES.md` 记录依赖清单与厂商
  缩略图排除项；`ACCEPTANCE.md` 记录 Reviewer `JerichoSwaine` 与 Operator
  `JerichoCheng`，日期 2026-12-17。这些是仓库级签署声明，无法仅凭 git 独立验证。
- 离线验证（2026-12-17 重新运行）：后端 498 通过 / 2 跳过；前端单测 35 通过；
  无障碍 19 通过；mock E2E 47/47、pose/task 4/4 通过；仓库门禁通过（19 项根测试）；
  SBOM/锁快照校验通过。

## 进展（截至 2026-12-16）

2026-12-11 文档同步（#62）之后有 15 次提交：

- **0.12.0 候选版（#78）与 0.13.0 发布（#82）。** `VERSION` 为 `0.13.0`，
  `jcheng-interfaces` v0.9.0 固定不变；变更日志章节晋升，硬件验收单独记录在
  `ACCEPTANCE.md` 与 `evidence/`。
- **受监督回放验收通过（#81），此前预检失败（#80）。** 2026-12-16 首次尝试在未运动前
  返回 HTTP 409 `INTENT_REJECTED` / `NOT_LEASE_HOLDER`（无 execute、无操作记录、总线
  计数不变、关节位移 0.0°）；在 `jcheng-system` PR #168 以 `9011a28` 合并、网关按
  v0.9.0 重新构建后，重试完成 8 秒烟测回放（`COMPLETED`、`bus_verified=true`）及执行中
  Studio 系统停止（`STOP_LATCHED`，execute `ABORTED` / `SAFETY_STOP_LATCHED`，停止后
  采样位移 0.0°，复位到 `DISARMED`）。ST-23 为 `FIXED_VERIFIED`。范围为单次受监督
  会话、单条从臂、低速烟测，无夹爪/负载；停止是受控实测位姿软件停止，不是物理急停，
  未触发 `UNKNOWN` 恢复。证据见
  [`evidence/20261216_piper_replay_v013_acceptance/README.md`](evidence/20261216_piper_replay_v013_acceptance/README.md)
  与
  [`evidence/20261216_piper_replay_v013_hardware_acceptance/README.md`](evidence/20261216_piper_replay_v013_hardware_acceptance/README.md)。
- **审查修复与 0.13.0 候选更新（#77、#79）。** 修复回放、认证、路由、LAN、工作站与
  界面缺陷；回放命令对齐已发布 v0.9.0 schema（真实有限差分速度/加速度，去除非契约
  `holder`）；后端路由与前端类型/CSS 模块拆分；扫描器依赖升级到 `Pillow==13.0.0`、
  `pyarrow==23.0.1`；事件行键盘操作、模态 Escape/焦点恢复与路由级错误边界；更新
  findings ledger 并新增
  [`docs/operations/REPLAY-ACCEPTANCE-v0.13.md`](docs/operations/REPLAY-ACCEPTANCE-v0.13.md)。
  除单独的实机回放验收外，均为离线/mock 验证。
- **LAN 采集入库、共享审查与发布校验（#74）。** 统一 LAN 账号、采集批次登记、回执
  入库、共享源扫描登记、审查进度/交付、训练资格只读审计，以及可复现、可回滚的 LAN
  发布激活。均为离线/mock 验证；实验台接口验证属于 2026-12-13 的记录，未主张实机
  运动、新录制或生态部署。
- **PiPER 采集证据与导航统一（#72、#67、#75、#76）。** Studio 审查快照保留 PiPER
  采集元数据；旧 Studio 入口统一到一个已登录工作区，任务链接稳定，工作区间导航间距
  与排版一致。仅离线/mock 验证。
- **真实 PiPER X + DexHand021 S 台架工作站（#69、#70、#71）。** 独立本机台架服务
  （[`tools/workstation/workstation_service.py`](tools/workstation/workstation_service.py)）
  实现臂手状态、connect/prepare/execute/stop 及联动 CAN 斜坡，位于 Studio 代理之后。
  PR #69 记录 2026-12-14 在受测台架上的臂手运动，#70 将其范围限定在该台架；#71 增加
  2 秒看门狗，在 `0x281` 反馈流停止时重发非运动的 DexHand 自动反馈配置帧。本仓库未
  附台架证据目录，服务需单独部署；生产部署、与生态运动权威规则对齐及其他固件仍未
  验证。
- **LAN 工作台与桌面分支退役（#68）。** 文档明确 LAN 工作台作为浏览器入口，以及桌面
  打包分支的退役；无新的硬件主张。

2026-12-16 在本树重新验证：仓库门禁通过（17 项根测试）、后端套件 497 通过 / 2 跳过、
前端单测 35 通过、生产构建成功（index 430.38 kB / gzip 136.13 kB）、一致性、构建
密钥与门禁逻辑检查通过、mock 浏览器 E2E 28/28 通过、pose/task 套件 4/4 通过、
离线工作站测试 37 通过。以上均为离线/mock 结果；唯一新增硬件主张为上文的限定范围
受监督回放验收。

## PiPER X 与 DexHand 台架证据（2026-12-14）

[Studio #69](https://github.com/JCHENG-Robotics/jcheng-studio/pull/69)加入独立的本机 PiPER X 和 DexHand021 S 台架工作站。PR 记录了 2026-12-14 在该台架上的臂手联动。该服务需单独部署，与生态运动权威规则的对齐仍待审查。生产部署和其他固件保持未验证。PR #70 将记录范围限定在受测台架；PR #71 增加 DexHand 反馈重新武装看门狗。本仓库未附台架证据目录。

## Studio 局域网工作台（2026-12-13）

[Studio #65](https://github.com/JCHENG-Robotics/jcheng-studio/pull/65) 和 [#66](https://github.com/JCHENG-Robotics/jcheng-studio/pull/66) 将[局域网浏览器工作台](https://github.com/JCHENG-Robotics/jcheng-studio/blob/f463704578485779e91a0fb7b041d8070e1ab3ac/docs/LAN_WORKBENCH.md)合入主线，统一设备、采集及评审入口，并纳入 Thor 评审桥接。设备权限仍由网关控制。[#64](https://github.com/JCHENG-Robotics/jcheng-studio/pull/64) 已在历史打包分支移除桌面包入口。

## Ubuntu 桌面包分支（2026-12-12）

[Studio #63](https://github.com/JCHENG-Robotics/jcheng-studio/pull/63) 于 2026-12-12 合并到 `codex/studio-unified-current`。12 月 12 日的固定提交包含 [Ubuntu 24.04 桌面启动器、仅回环访问的用户服务和 `jcheng` .deb 构建器](https://github.com/JCHENG-Robotics/jcheng-studio/tree/cb38bf2626f8f794fcf68151e183f8e410b9ab80/desktop)。该软件包未公开发布，[Studio #64](https://github.com/JCHENG-Robotics/jcheng-studio/pull/64) 于 12 月 13 日移除了打包入口。

## 进展（截至 2026-12-11）

2026-12-10 文档同步之后有三次提交：

- **数据采集与审查工作台**（[#59](https://github.com/JCHENG-Robotics/jcheng-studio/pull/59)）：
  新增 `/#/capture-workbench`、`/#/data-review` 与本地回合审查页 `/#/data-review/ckw`。
  采集主机可按目标选择，后端提供 `GET /api/capture/targets`，采集调用可带 `target`；
  采集组把所有目标均未报告连接状态视为错误，供回放写者门禁使用。审查工作台浏览
  内置生态目录、播放短片段并记录结论；本地 ckw 回合结论写入独立 SQLite 并做乐观
  修订校验。`/#/data-analysis` 与 `/#/data-collection` 重定向到审查页。专用采集台
  复用 PiPER 采集中继；旧构建退化为只读状态。本项为离线/mock 验证；提交信息描述了
  本机 AGX 与 RealSense 采集工作，但本仓库未附实机证据，故不主张真实采集。
- **PiPER X + DexHand021 S 工作站**（[#60](https://github.com/JCHENG-Robotics/jcheng-studio/pull/60)）：
  新增目录设备 `agilex.piper-x-dexhand021s`（`local_workstation` 绑定）及工作站界面，
  通过固定白名单代理到本机回环工作站服务：状态读取、RGB/深度/红外/USB 画面、深度
  取点，以及 connect/arm/prepare/execute/stop。代理不是通用转发：拒绝非同源请求与
  超过 4 KiB 的请求体，非回环页面被强制为只读（`remote_read_only=true`）。本项为
  mock/离线验证，未运行工作站服务或机械臂。
- **统一样式与页面退役**（[#57](https://github.com/JCHENG-Robotics/jcheng-studio/pull/57)）：
  工作台主题应用到外壳与设备页；移除旧 `/#/data-collection` 清单页，退役 PiPER 示教页
  （`/#/devices/agilex.piper-x/teach`）。旧链接重定向，前端会过滤旧后端仍声明的
  `teach` 功能。
- **AGX 与 DexHand S-T 工作区统一**（[#61](https://github.com/JCHENG-Robotics/jcheng-studio/pull/61)）：
  新增 AGX NRP/operator/workbench 适配器、DexHand mock 被控对象与数据集质量预览，
  在采集/评审控制台上统一 S-T 工作区，并允许采集工作台选择采集主机；设备目录随之合并。
  本项为 mock/离线验证，未运行 AGX 单元、DexHand 或真实网关。

2026-12-11 在本树上重新运行离线门禁：仓库门禁通过、15 项根/契约测试、383 项后端
测试、14 项前端单测、生产构建成功（index 566.97 kB / gzip 169.03 kB，仍有 >500 kB
分块警告）；一致性、构建密钥与门禁逻辑检查通过。mock 浏览器 E2E 本次可运行：
**16/16 通过**。Replay 执行仍被 ST-23 拒绝（`REPLAY_CONTRACT_INVALID`）；未打开
任何硬件、设备、真实网关或采集会话。

## 进展（截至 2026-12-10）

2026-12-09 文档同步（`ac14599`）之后没有新提交。2026-12-10 重新运行离线门禁：仓库门禁通过（文档集、清单、无密钥、链接可解析）、15 项根/契约测试、366 项后端测试、14 项前端单测、生产构建成功（JS 562.72 kB，gzip 166.36 kB）；一致性、构建密钥与门禁逻辑检查均通过。mock 浏览器 E2E 在本环境无法运行：Playwright 的 Chromium 未安装且下载失败，16 个用例中 13 个在启动浏览器时失败、3 个通过。这是环境缺失，不是产品结果，此前的“16 项 mock 浏览器测试”记录本次未获复核。Replay 执行仍被拒绝（`REPLAY_CONTRACT_INVALID`，ST-23），未打开任何硬件、设备或真实网关。

## 设备优先控制台（2026-11-28）

控制台从 `/` 的设备选择页进入。每台已登记设备有独立工作区，工作区只显示该设备
能力档案启用的功能。目录位于
[`configs/devices/catalog.yaml`](configs/devices/catalog.yaml)，由
`GET /api/devices` 只读提供；它是 Studio 的展示投影，不是设备事实源、不是契约，
也不是运行时权威。

| 设备 | 状态 | 绑定 | 工作区 |
|---|---|---|---|
| `hiwonder.armpi-ultra` | Frozen（2026-11-28） | 本地 ArmPi 适配器 | 原有 11 个页面，只读/门禁行为不变 |
| `agilex.piper-x` | Experimental，Partially verified（Orin 实机单元；登记限位为官方数据） | 系统 `/v1`（P2 只读 + P3 回放网关，需单独部署） | 总览、关节与限位、设备档案、诊断、回放（P3b）、执行（P3c 回放面）；`teach` 页已退役并重定向 |
| `agilex.piper-x-dexhand021s` | Experimental，台架范围验证（本机工作站服务；PR #69 记录 2026-12-14 受测台架臂手运动，#70 限定范围；本仓库未附证据目录；档案固定值为官方数据） | `local_workstation`（到本机 PiPER X + DexHand 服务的回环桥；单臂动作只经其专用安全网关） | 工作站（connect/arm/prepare/execute/stop、位姿预设、RGB/深度/红外/USB 画面与反馈） |
| `rokae.ar5` | Planned，P4 身份门禁 | 无 | 仅总览与设备档案 |

一个后端通过 `ARMPI_DEVICE` 绑定一台设备，切换后需重启；选择页只切换查看，不切换
运行时绑定。未绑定的设备仍可查看档案，所有实时入口显示 `not_connected` 并写明
当前绑定设备。旧的一级路径会重定向到 ArmPi 工作区。

完整目录结构、状态规则、绑定模型与已知缺口见
[`docs/DEVICE_WORKSPACES.md`](docs/DEVICE_WORKSPACES.md)。PiPER X 的运行面在
`jcheng-system`（P2 只读反馈与 P3 回放网关），不在本仓库。未配置网关时实时入口
显示 `not_configured`；只有在 `ARMPI_PIPER_REPLAY=1` 且网关就绪时 `execute`
回放面才为 `available`。实机路径状态为 **Partially verified**：2026-11-29/30
的受监督会话（回放、示教 episode、注册位姿、停止）、2026-12-01 的 M2b/M4 会话和
2026-12-02 的伺服最小会话已记录证据；物理停止不是保持、也不是急停，2026-11-30
停止后 j2/j3 在包络外，下一次运动前必须人工复位。登记限位仍是官方数据交集，
关节极限未在本单元实测。

## 范围与边界

| 项目 | 本仓库 |
|---|---|
| 层级 | L4 操作应用（操作台），按仓库分类法 |
| 运行位置 | 操作员笔记本：浏览器界面与本地后端；从不在机器人上运行 |
| 输入 | 网关 HTTP/WS 响应（`/v1/state`、`/v1/safety`、`/v1/contract`、事件）与操作员输入 |
| 输出 | 当前提供只读 `/v1` 诊断；操作会话记录与导出证据存放在仓库外；运动**意图**从 M2 起转发给系统网关 |
| 运动权限 | 无。控制租约、deadman、关节/底盘限位、停止锁存与 `ExecuteMotion` 归系统层 |
| 硬件访问 | `none` |
| 拥有设备 | 无 |
| 禁止 | 加入 DDS 域 0/41/42、访问设备、厂商话题、`rclpy`、厂商 SDK 调用、直接 `ExecuteMotion` 或 `/cmd_vel`、SSH 到机器人、把令牌写入 git、伪造或插值机器人状态 |

系统层是唯一的运动起点，感知层是唯一的建议目标来源。控制台只显示网关报告的
内容，把 commanded 与 measured 分开标注，绝不把厂商栈里的 `/joint_states`
（命令缓存）当作测量值。控制台不是急停：平台没有急停、抱闸、编码器或自碰撞
模型。

## 已迁移内容

已迁移的控制台是冻结基线的 G1–G8.1 功能面，并按本仓库边界做了适配。完整来源
与排除记录见 [docs/MIGRATION.md](docs/MIGRATION.md)。

| 资产 | 位置 | 状态 |
|---|---|---|
| FastAPI 后端、mock 适配器与 legacy HTTP 适配器 | `backend/` | 已迁移；离线测试通过 |
| 只读 `/v1` REST 客户端与诊断 | `backend/app/adapters/gateway_v1.py`；诊断页 | M1a 完成；已用 mock 网关验证 |
| 只读 `/v1/ws/state` 订阅 | `backend/app/adapters/gateway_v1_stream.py`；诊断页 | M1b 完成；mock 与真实 `jcheng-system` 网关验证 |
| M2a 操作会话存储与授权门禁 | `backend/app/sessions/`；诊断页 | 完成；SQLite 在仓库外，封存/导出已测试 |
| M2b 关节/夹爪意图转发 | `backend/app/adapters/gateway_v1_intent.py`；诊断页 | 完成；系统 lease（操作员提供或 Studio 每次意图自行申请）；mock 校验/执行以及一次真实 PiPER 关节步进（L5，2026-12-01）已验证 |
| M3 离线会话回放与 commanded/measured 分析 | `backend/app/analysis/session_replay.py`；诊断页 | 完成；带 provenance 的回放与哈希导出 |
| PiPER X 回放中继（`validate` + `execute`，一键） | `backend/app/adapters/piper_replay.py`；`backend/app/application/piper_replay_ops.py`；`/joints` 页回放面板 | mock 网关已验证；首次实机会话为部分验证（系统证据） |
| PiPER X 注册位姿与受监督到达 | `configs/devices/catalog.yaml`；`POST /api/piper/replay/poses/{id}/plan` | 部分验证（视野垂直位，2026-11-30）；点击只规划，执行仍由系统层校验租约 |
| 真实示教 episode 导出与回放 | `tools/piper/export_episode.py` | 部分验证（一条 EP50 片段，2026-11-29） |
| PiPER X 采集（示教）面 | `backend/app/adapters/capture_web.py`；`/#/capture-workbench` 采集工作台；`docs/CAPTURE.md` | mock/离线已验证；2026-11-30 首次真实会话（1 条 episode + 排除 + 转换） |
| 一键采集栈 | `tools/studio/start_capture.sh` | 仅操作员运行；在 tmux 启动 Orin 服务、回环隧道与采集版 Studio |
| React/TypeScript 控制台（十一个页面、设备选择页与设备工作区） | `frontend/` | 已迁移；生产构建通过 |
| 能力总览（所有功能始终可见的状态清单） | `backend/app/application/capability_ops.py`；`/capabilities` 页面 | 完成；实机只读与演示模式探针已记录 |
| 离线演示模式 | `tools/studio/start_studio.sh --demo`；`ARMPI_DEMO=1` | 完成；Mock 数据标记 `SIMULATION`，不下发运动 |
| 关节映射、位姿/任务契约与视觉模型 | `configs/` | 已迁移 |
| 任务契约使用的手眼标定 | `configs/calibration/` | 已迁移（2026-11-18 TSAI 结果） |
| 操作员运行脚本 | `tools/` 与 `tools/studio/` | 已迁移；仅操作员手动运行 |
| G1–G8.1 与 E7 设计记录 | `docs/legacy/` | 迁移记录；链接指向基线仓库 |
| 产品需求文档 | `docs/PRD.md` | 已迁移 PRD v1.0 |

[`docs/CAPABILITIES.md`](docs/CAPABILITIES.md) 记录了“始终可见”的四条保证、
演示模式与看护常驻方式。

未迁移：机器人侧 `ros2_gateway/`（ROS 2/DDS，L2）、运行时 `data/studio.db`、硬件
证据包，以及厂商派生的 URDF。legacy HTTP 适配器面向冻结网关（`/health`、
`X-Armpi-Token`），不是生态的 `/v1` 契约。`/v1` REST 与 WebSocket 客户端都是
只读的；M2a 会话存储对机器人运动仍是只读，M2b 使用**系统层签发的 lease**
（操作员提供，或 Studio 每次意图自行申请并释放）转发关节/夹爪意图；Studio
不持有租约权威。

## 仓库结构

```text
jcheng-studio/
├── backend/
│   ├── app/                     # FastAPI 应用、适配器、安全核心、领域与持久化
│   └── tests/                   # 262 passed（2026-11-30）
├── packages/jcheng_core/        # 共享的纯 Python 统计与点云原语
├── configs/                     # 关节映射、接管契约、视觉模型、标定、设备目录
├── configs/devices/catalog.yaml # 已登记设备、功能与来源哈希
├── frontend/
│   ├── src/                     # React 控制台页面与类型化 API 客户端
│   └── e2e/                     # Playwright 规格；CI 只跑 mock 套件
├── tools/
│   ├── studio/                  # 启动脚本与 G7/G8 操作员运行脚本
│   └── ...                      # TF 快照辅助与 S 曲线参考实现
├── docs/
│   ├── ARCHITECTURE.md          # 控制台、后端、会话与网关平面
│   ├── DEVICE_WORKSPACES.md     # 设备目录、选择页、绑定与状态规则
│   ├── INTEGRATION.md           # 网关契约、准入与故障语义
│   ├── SESSIONS.md              # 操作会话、授权与记录
│   ├── MIGRATION.md             # 来源、排除项与边界适配
│   ├── GATEWAY_V1.md            # 只读 /v1 客户端（M1a）
│   ├── CAPTURE.md               # PiPER 采集（示教）面与操作员服务
│   ├── PIPER_REPLAY.md          # PiPER 回放中继与写者门禁
│   ├── PRD.md                   # 产品需求
│   └── legacy/                  # G1–G8.1 与 E7 记录
├── capability.yaml              # 准入清单（observer，hardware_access: none）
├── tests/                       # 清单、文档集与无硬件检查
├── scripts/check_repo_gate.sh   # 仓库门禁（本地与 CI）
├── evidence/20261126_scaffold/  # M0 证据记录
├── evidence/20261126_console_port/  # v0.2.0 迁移证据
├── evidence/20261126_gateway_v1/    # M1a 只读 REST 客户端证据
├── evidence/20261126_gateway_ws/    # M1b 只读 WS 客户端证据
├── evidence/20261126_sessions/      # M2a 会话存储证据
├── evidence/20261126_intent/        # M2b 意图证据
├── evidence/20261126_replay/        # M3 回放/分析证据
├── evidence/20261127_capabilities/  # 能力总览与演示证据
├── evidence/20261128_device_workspaces/ # 设备优先控制台证据
├── evidence/20261129_console_router/    # router 与采集写者门禁证据
├── evidence/20261129_piper_replay/      # 首次受监督回放记录
├── VERSION
├── README.md / README.zh-CN.md
├── ROADMAP.md / CHANGELOG.md / ACCEPTANCE.md
└── LICENSE-REVIEW.md
```

## 环境要求

- Python 3.11–3.12 与 `pip`；后端固定 FastAPI、uvicorn、pydantic、PyYAML、
  numpy 与 websockets。`pytest` 与 `httpx` 是测试依赖。本地 `packages/jcheng_core`
  提供共享的统计与点云原语，需单独以 editable 方式安装（不是 PyPI 依赖）。
- Node.js 20 与 npm；`npm ci` 安装锁定版本的前端工具链。
- 任何阶段都不需要 ROS：控制台是 HTTP/WS 客户端，不加入 DDS 图。
- 运行时需要操作员网络可达的 `jcheng-system` 网关；门禁本身不需要机器人，也不
  监听网络。只读 `/v1` 诊断使用 `ARMPI_GATEWAY_V1_URL` 与
  `ARMPI_GATEWAY_V1_TOKEN`（见 [GATEWAY_V1.md](docs/GATEWAY_V1.md)）；legacy
  适配器使用独立的 `ARMPI_GATEWAY_URL` / `ARMPI_GATEWAY_TOKEN`。
- 操作会话记录与导出存放在仓库外（`~/.local/state/armpi-studio/`）。M2a 存储默认
  为 `sessions.db`；可用 `ARMPI_SESSION_DB` / `ARMPI_SESSION_EXPORTS` 覆盖。
  网关凭据只放在 `~/.config/armpi-studio/studio.env`（0600），绝不进入 git。
- 生产 URDF 是厂商派生资产，本仓库不附带。视觉工作台需要时用
  `ARMPI_URDF_PATH` 指向只读副本；测试使用项目自建的运动学夹具。

## 快速开始

```bash
# 静态门禁、准入清单与文档集。
python3 -m pytest -q tests
bash scripts/check_repo_gate.sh

# 后端（mock 模式；无机器人、无网关）。
python3 -m venv backend/.venv
cd backend
.venv/bin/pip install -e '.[dev]'
.venv/bin/pip install -e ../packages/jcheng_core --no-deps
.venv/bin/python -m pytest tests
cd ..

# 前端构建。
cd frontend && npm ci && npm run build; cd ..

# 启动控制台（默认 mock）。
tools/studio/start_studio.sh

# 离线演示：用 Mock 数据展示全部页面，标记 DEMO，不下发运动。
tools/studio/start_studio.sh --demo
```

门禁检查文档集、准入清单、相对链接、密钥、会话数据库、操作员 env 文件、模型
权重、记录数据与测试模块。它不接触机器人、不打开设备、不加入 DDS 域。

## 验证状态

| 声明 | 状态 | 证据 |
|---|---|---|
| 仓库门禁、准入清单与文档集通过 | 已验证（L0，2026-11-26） | [`evidence/20261126_replay/`](evidence/20261126_replay/README.md) |
| 后端套件 | 已验证（L1，2026-12-16：497 passed、2 skipped；2026-12-11：383 passed） | `backend/tests/`；本地 backend venv |
| 能力总览在实机只读和演示模式下都保留全部 19 行 | 已验证（L2，实机只读 + 演示，2026-11-27） | [`backend/tests/test_capabilities.py`](backend/tests/test_capabilities.py)；[证据](evidence/20261127_capabilities/README.md) |
| 离线演示模式要求 mock、标记 DEMO 且不下发运动 | 已验证（L1，2026-11-27） | [`backend/tests/test_capabilities.py`](backend/tests/test_capabilities.py)；[演示响应](evidence/20261127_capabilities/demo-capabilities.json) |
| 只读 `/v1` REST 客户端（health、contract、state、safety） | 已验证（L2，mock 网关，2026-11-26） | [`backend/tests/test_gateway_v1.py`](backend/tests/test_gateway_v1.py)；[证据](evidence/20261126_gateway_v1/README.md) |
| 只读 `/v1/ws/state` 订阅 | 已验证（L2，mock 网关，2026-11-26） | [`backend/tests/test_gateway_v1_stream.py`](backend/tests/test_gateway_v1_stream.py)；[证据](evidence/20261126_gateway_ws/README.md) |
| 真实 `jcheng-system` 只读网关的 WS 联调 | 已验证（L2，loopback，2026-11-26） | [`evidence/20261126_gateway_ws/integration.txt`](evidence/20261126_gateway_ws/integration.txt) |
| M2a 会话生命周期、授权拒绝、封存/导出哈希与脱敏 | 已验证（L2，mock 网关，2026-11-26） | [`backend/tests/test_sessions.py`](backend/tests/test_sessions.py)；[证据](evidence/20261126_sessions/README.md) |
| M2b 关节意图校验+执行：系统 lease 由操作员提供，或 Studio 每次意图自行申请并释放；一次真实 PiPER 关节步进完成 | 已验证（L2 mock，2026-11-26；自动租约 2026-11-30；L5 真实网关，2026-12-01） | [`backend/tests/test_gateway_v1_intent.py`](backend/tests/test_gateway_v1_intent.py)（12 项）；[证据](evidence/20261201_piper_m2b_step/README.md) |
| M2b execute 超时按命令时长计算（`max(timeout_s, duration_s + 10 s)`） | 已验证（L2，mock，2026-11-30；随后一次受监督的 3.0 s step 完成，L5 真实网关，2026-12-01） | [`backend/tests/test_gateway_v1_intent.py`](backend/tests/test_gateway_v1_intent.py)；[证据](evidence/20261201_piper_m2b_step/README.md) |
| M3 离线回放：commanded 与 measured 分离；仅在记录 joint_order 时计算关节 Δ；导出带哈希 | 已验证（L2，离线，2026-11-26） | [`backend/tests/test_session_replay.py`](backend/tests/test_session_replay.py)；[证据](evidence/20261126_replay/README.md) |
| PiPER X 回放中继：每次调用向系统申请短租约（显式提供 lease/holder 时仍优先使用）并在结束后释放、Studio 预览令牌、确认短语 | 已验证（L2 mock，2026-11-29；L5 真实网关冒烟，2026-11-30） | [`backend/tests/test_piper_replay.py`](backend/tests/test_piper_replay.py)；[证据](evidence/20261130_piper_auto_lease/README.md) |
| 设备控制台 router：目录/设备转发、受门禁切换、忙租约拒绝、WebSocket 代理与控制台配置校验 | 已验证（L1/L2，mock，2026-11-29） | [`backend/tests/test_console_router.py`](backend/tests/test_console_router.py) |
| PiPER 采集-回放写者门禁：`capture_connected`、`ready=false`、`REPLAY_CAPTURE_CONNECTED` | 已验证（L1，mock，2026-11-29） | [`backend/tests/test_piper_replay.py`](backend/tests/test_piper_replay.py) |
| PiPER 采集面：回环客户端、令牌中继、相机 MJPEG 中继、episode 编辑/排除与转换触发 | 已验证（L1/L2，mock/dry-run，2026-11-29） | [`backend/tests/test_capture_web.py`](backend/tests/test_capture_web.py)；[`docs/CAPTURE.md`](docs/CAPTURE.md) |
| 首次真实采集会话：连接 + 双相机、63.6 s episode、备注编辑、2 s 排除测试 episode、转换保留 `[0]` / 丢弃 `[1]` | 部分验证（L5，实机，2026-11-30；采集面验证，非训练数据） | [`evidence/20261130_piper_capture_session/`](evidence/20261130_piper_capture_session/README.md) |
| 一键采集栈：首次真实 service/tunnel/Studio 启动；`ORIN_HOST`/`ORIN_SSH_PORT` host-port 修复 | 部分验证（L0/L5，实机，2026-11-30；仅 happy path） | [`tools/studio/start_capture.sh`](tools/studio/start_capture.sh)；[`evidence/20261130_piper_capture_session/`](evidence/20261130_piper_capture_session/README.md) |
| PiPER 一键回放：一次操作先申请短租约、`validate` 再 `execute`，系统短语由界面内部传递，预览令牌绑定轨迹 hash 与 holder | 已验证（L2，mock 网关，2026-11-30；L5 真实网关，2026-11-30） | [`backend/tests/test_piper_replay.py`](backend/tests/test_piper_replay.py)；[`docs/PIPER_REPLAY.md`](docs/PIPER_REPLAY.md) |
| PiPER 注册位姿与规划：类型化目录项；从实测位姿生成两点、≤3°/s、检查固件包络的轨迹，不自行下发运动 | 已验证（L1，mock，2026-11-30） | [`backend/tests/test_piper_replay.py`](backend/tests/test_piper_replay.py)；[`backend/tests/test_devices.py`](backend/tests/test_devices.py) |
| 真实示教 episode 导出/回放：EP50，20 点 / 24.0 s，`COMPLETED`，总线校验终点，末误差 ≤0.14°，leader tx 不变 | 部分验证（L5，实机，2026-11-29） | [`evidence/20261129_piper_teach_replay/`](evidence/20261129_piper_teach_replay/README.md) |
| 注册位姿到达：视野垂直位，2 点 / 25.0 s，`COMPLETED`，总线校验终点，末误差 ≤0.08° | 部分验证（L5，实机，2026-11-30） | [`evidence/20261130_piper_pose_arrival/`](evidence/20261130_piper_pose_arrival/README.md) |
| 物理停止测量：`STOP_LATCHED` + `ABORTED`（HTTP 停止 23 ms），固件 emergency_stop/standby，停止后无抱闸臂移动 j2 −10.3° / j3 +6.6° / j4 +15.1°，最终超出包络；一帧 resume 可清除急停 | 部分验证（L5，实机，2026-11-30；不是保持，也不是物理急停） | [`evidence/20261130_piper_stop_measurement/`](evidence/20261130_piper_stop_measurement/README.md) |
| 前端生产构建通过 | 已验证（L0，2026-12-16：index 430.38 kB / gzip 136.13 kB；2026-12-11：566.97 kB / 169.03 kB） | `npm run build` |
| 扫描范围内无设备路径、DDS/ROS 接口、厂商话题或运动调用 | 已验证（L0，2026-11-26） | `tests/test_no_hardware.py`；[门禁记录](evidence/20261126_replay/gate.txt) |
| Mock HTTP API 路径（预览、执行、外设、任务规划） | 已验证（L2，仅 mock，2026-11-26） | `backend/tests/` |
| T12-A 仅仿真执行路径 | 已验证（L1，mock，2026-12-03） | [`backend/tests/test_simulation_decoupling.py`](backend/tests/test_simulation_decoupling.py)；[`backend/tests/test_task.py`](backend/tests/test_task.py) |
| T12-B 旧运动传输退役 | 已验证（L1/L2，mock，2026-12-03）：`/api/motion/execute`、`/stop`、`/api/chassis/pulse` 返回 410 `LEGACY_MOTION_DISABLED`；硬件旧派发移除；内部 Mock 仿真保留 | [`backend/tests/test_legacy_motion_disabled.py`](backend/tests/test_legacy_motion_disabled.py)；[`docs/engineering/T12-B-LEGACY-MOTION-RETIREMENT.md`](docs/engineering/T12-B-LEGACY-MOTION-RETIREMENT.md)；[`docs/engineering/T12-B-LEGACY-MOTION-RETIREMENT.json`](docs/engineering/T12-B-LEGACY-MOTION-RETIREMENT.json) |
| PiPER 总览相机画面与合并档案 | 已验证（L1/L2，mock，2026-12-03）：总览页承载两路相机画面；完整档案移到诊断页之后 | `frontend/src/pages/devices/PiperOverview.tsx`、`PiperProfile.tsx`、`PiperTeach.tsx`；`configs/devices/catalog.yaml` |
| 独立相机预览 relay | 已移除（2026-12-03）：同日加入的 relay 已退役；Studio 不直接打开或预览 PiPER 相机 | `CHANGELOG.md`；`frontend/src/pages/devices/PiperOverview.tsx` |
| Playwright 浏览器 E2E（mock 套件） | 已验证（L2，mock，2026-12-16：mock 28/28 通过，pose/task 4/4 通过；2026-12-11：16/16） | `frontend/e2e/`；本地 `npx playwright test` |
| PiPER X + DexHand021 S 台架工作站服务（#69、#71） | 台架限定记录：PR #69/#70 记录 2026-12-14 受测台架臂手运动；离线测试 37 通过（2026-12-16）；本仓库未附台架证据目录，生产/其他固件未验证 | `tools/workstation/workstation_service.py`；`tools/workstation/test_workstation_offline.py` |
| 0.12.0 LAN 采集入库、共享审查、登记、审计与发布校验（#74） | 已验证（L1/L2，mock/离线，2026-12-16）；未主张实机运动、新录制或生态部署 | `backend/app/lan/`；`backend/app/dataset_review/`；`backend/app/review_intake/`；`tools/studio/lan_release.py`；`tests/test_lan_release.py`；[`docs/LAN_WORKBENCH.md`](docs/LAN_WORKBENCH.md) |
| Studio 导航与入口统一（#67、#75、#76） | 已验证（L0/L1，mock/离线，2026-12-16）；无硬件 | `frontend/src/workbenchNavigation.ts`；`frontend/e2e/workbench.spec.ts`；`backend/tests/test_studio_entry.py` |
| 受监督回放验收（ST-23） | 已验证（L5，单次受监督会话、单条从臂，2026-12-16）：8 秒烟测 `COMPLETED` / `bus_verified=true`；执行中 Studio 停止 `STOP_LATCHED` + `ABORTED`，停止后采样位移 0.0°，复位到 `DISARMED`；软件停止，非物理急停 | [`evidence/20261216_piper_replay_v013_hardware_acceptance/`](evidence/20261216_piper_replay_v013_hardware_acceptance/README.md)；[`evidence/20261216_piper_replay_v013_acceptance/`](evidence/20261216_piper_replay_v013_acceptance/README.md) |
| Legacy 网关集成（只读或运动） | 未验证 | 本仓库未实际调用 legacy 适配器 |
| 硬件验收（M4） | 已验证（L5，一次受监督会话，2026-12-01）；停止锁存已启用但未触发 | [`evidence/20261201_piper_m4/`](evidence/20261201_piper_m4/README.md) |
| 实机运动 | 部分验证（受监督回放与停止测试 2026-11-29；真实 EP50 示教回放 2026-11-29；注册位姿到达 2026-11-30；物理停止测量 2026-11-30；M2b 关节步进 2026-12-01；M4 验收 2026-12-01；2026-12-16 受监督回放验收：单臂烟测 + 执行中软件停止） | `jcheng-system/e2e/reports/20261129_piper_replay/`；[`evidence/20261129_piper_teach_replay/`](evidence/20261129_piper_teach_replay/README.md)；[`evidence/20261130_piper_pose_arrival/`](evidence/20261130_piper_pose_arrival/README.md)；[`evidence/20261130_piper_stop_measurement/`](evidence/20261130_piper_stop_measurement/README.md)；[`evidence/20261201_piper_m4/`](evidence/20261201_piper_m4/README.md)；停止不是保持、也不是物理急停；2026-11-30 停止后 j2/j3 曾超出固件包络 |

完整报告见 [ACCEPTANCE.md](ACCEPTANCE.md)。

## 相关仓库

- [`jcheng-interfaces`](https://github.com/JCHENG-Robotics/jcheng-interfaces) — 网关 OpenAPI、WS 信封、消息 schema 与契约哈希。
- [`jcheng-system`](https://github.com/JCHENG-Robotics/jcheng-system) — 特权运行时；网关所有者与唯一运动起点。
- [`jcheng-perception`](https://github.com/JCHENG-Robotics/jcheng-perception) — 建议性感知目标，经网关呈现。
- [`jcheng-ops`](https://github.com/JCHENG-Robotics/jcheng-ops) — Studio 看门狗与无人值守健康检查，归本仓库之外。
- [`jcheng-manipulation`](https://github.com/JerichoCheng/jcheng-manipulation) — 冻结的 `v1.0.0` 基线，提供迁移的控制台，仍承载机器人侧网关与硬件证据。
- [`.github`](https://github.com/JCHENG-Robotics/.github) — 生态路线图、变更日志、验收与仓库分类法。

## 许可证

MIT 许可证 — 版权 (c) 2026 Kewei (Jericho) Cheng。见 [`LICENSE`](LICENSE) 与
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。第三方依赖保留各自许可证，
完整清单见发布 [SBOM](release/1.0.0/sbom.cdx.json)；两张厂商设备缩略图（HiWonder
ArmPi Ultra 与 AgileX PiPER X）按声明不包含在 MIT 许可内。会话记录、数据集、模型
权重与导出操作证据存放在仓库之外，不受本许可证覆盖。审查记录见
[LICENSE-REVIEW.md](LICENSE-REVIEW.md)。

> 2026-12-08 加固：采集/契约/安全态不确定时回放 fail-closed；UNKNOWN 结果持久化并
> 需显式恢复；写请求绑定设备上下文；离线门禁汇总仓库、后端、前端、构建、mock E2E
> 与一致性检查。详见
> [`docs/audits/STUDIO-HARDENING-20261207.md`](docs/audits/STUDIO-HARDENING-20261207.md)。
>
> 2026-12-08 第二轮：未配置采集服务（`NOT_CONFIGURED`）默认拒绝回放，只有部署方
> 写下明确的唯一写者声明才允许；进行中的 `SUBMITTING`/`RUNNING` 操作不能被恢复或
> 释放（SQL CAS + 操作锁）；Cookie 写请求和 WebSocket 要求合法同源（或显式允许的
> 反向代理源），脚本请求头认证不受影响；预览 TTL 使用单调时钟。实际回放命令按
> `jcheng-interfaces` v0.9.0 精确 schema 校验，当前因缺少逐点 velocities/accelerations
> 且带有契约外的 `holder` 字段而被拒绝（`REPLAY_CONTRACT_INVALID`）。在契约负责人
> 与部署网关达成一致（ST-23）前，回放执行保持不可用；Studio 不补零、不改运动语义。
> 20 条前端 Dependabot 告警已由 PR #51 解决（合并为 `2e6c8bb`）；合并后重新读取
> 为 0 条 open 告警、npm audit 0 漏洞。
>
> 2026-12-08 定向收尾：回放 `validate` 在**任何租约写入之前**做本地命令形状校验；
> 非法命令不会 `POST/DELETE /v1/leases`，也不会调用运动 validate/execute。Origin
> 按完整 `(scheme, host, 有效端口)` 比较，处理默认端口与 WS/WSS 归一化；带路径/
> 查询/fragment/userinfo 的 Origin 和 cross-site 元数据被拒绝，header-token 脚本
> 保持可用。回放测试使用显式的合法命令替身验证状态机；真实构造器单独测试且仍被
> 拒绝。ST-23 决策材料见
> [`docs/operations/ST-23-CONTRACT-DECISION.md`](docs/operations/ST-23-CONTRACT-DECISION.md)。
> 2026-12-16 审查修复：回放命令构造器现在满足已发布 `jcheng-interfaces` v0.9.0
> MotionCommand 形状——逐点使用真实有限差分 `velocities`/`accelerations`（不补零），
> 并去掉契约外的 `holder` 字段（DDS 运行时节点从 `lease_id` 绑定租约持有者；HTTP 网关
> 的缺失 holder 绑定修复见 jcheng-system PR #168）。Studio 自己的
> 轨迹不再触发 `REPLAY_CONTRACT_INVALID`；仍不满足固定 schema 的命令照旧被拒绝。
> 该对齐仅离线/mock 验证，部署网关契约与实机验收另行进行。同时修复了回放
> validate/TIMEOUT 租约处理、预览 token 消费、网关离线时控制台切换、遥操作停止
> 上下文栅栏、非 ASCII token、LAN 账号强制、工作站短帧/停止、设备页懒加载和过时文档。
>
> 2026-12-16 实机预检与重试：首次预检在未发生任何运动前以 `NOT_LEASE_HOLDER` 失败——
> 已部署的 HTTP 网关要求 `holder`，而只有 DDS 运行时节点会从 `lease_id` 绑定它，且 v0.9
> schema 禁止 `holder` 字段（[失败证据](evidence/20261216_piper_replay_v013_acceptance/README.md)）。
> 在 jcheng-system PR #168 以 `9011a28` 合并、网关按 v0.9.0 重新构建后，受监督重试通过：
> 8 秒烟测回放 `COMPLETED` / `bus_verified=true`；执行中的 Studio 系统停止锁存
> `STOP_LATCHED`，execute `ABORTED` / `SAFETY_STOP_LATCHED`，停止后采样位移 `0.0°`，并复位
> 到 `DISARMED`（[验收证据](evidence/20261216_piper_replay_v013_hardware_acceptance/README.md)）。
> 范围为单次受监督会话、单条从臂；停止是软件停止，不是物理急停。0.12.0 候选版（#78）
> 与 0.13.0 发布（#82）已从本树准备；LAN 激活与部署另行进行。
>
