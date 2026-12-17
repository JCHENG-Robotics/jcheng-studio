# PiPER capture surface (teach)

> Status: **Partially verified**, 2026-11-30. Backend and surface are covered by
> the mock/offline suite. The first real capture session (2026-11-30) exercised
> connect, both MJPEG cameras, teleop, one 63.6 s episode, a 2 s exclusion-test
> episode, note editing, exclusion and the training conversion against the real
> service (`evidence/20261130_piper_capture_session/`). It is a surface
> validation, not training data; the wrist-camera power-cycle failure mode was
> not exercised.

Start at `/#/capture-workbench` in Studio for the dedicated
collection console. The earlier PiPER X `teach` route is retired; old links redirect to the
device overview. Both use the operator-side capture service (`piper_web.py` on the Orin). Studio never
opens a camera, CAN bus or DDS domain; every action is HTTP on loopback with a
shared token.

## Data path

```text
browser (Studio surface)
  GET  /api/capture/status|tasks|episodes      (2 s poll / on action)
  GET  /api/capture/stream/top|left_wrist      (MJPEG relay)
  POST /api/capture/episode/start|stop         (recording control)
  PATCH/DELETE /api/capture/episodes/{i}       (edit / exclude one episode)
  POST /api/capture/convert                    (build the training dataset)
  POST /api/capture/preview|pause|quit         (dedicated console controls)
        │  Studio backend (urllib, loopback + X-Piper-Token)
        ▼
  capture service (piper_web.py, Orin)
        │  cameras + leader/follower CAN + LeRobot dataset
        ▼
  dataset root / training/<dataset>_train_<ts>/ (manifest.json)
```

The capture service is the only owner of the cameras and the arm. The leader
stays read-only; the follower executes the taught motion. Studio has no local
device or motion path; replay intent is forwarded to the system PiPER gateway
by the separate replay surface ([PIPER_REPLAY.md](PIPER_REPLAY.md)). The
capture service must be stopped or disconnected before the system gateway
writes `can_follower1`: only one process may own the arm.

## Configuration

| Variable | Meaning | Default |
|---|---|---|
| `JCHENG_CAPTURE_URL` | capture service base URL; must be loopback with an explicit port | unset (surface shows 503 guidance) |
| `JCHENG_CAPTURE_TOKEN` | shared token sent as `X-Piper-Token` (and `?token=` for streams) | unset |
| `JCHENG_CAPTURE_TIMEOUT_S` | JSON request timeout | `2.0` |

The service is reached through an SSH tunnel, which is why the loopback rule is
enforced. Port **8081** is the default: 8080 is the Orin's llama-server.

```bash
ssh -N -L 8081:127.0.0.1:8081 ckw@192.168.5.31
# non-default port: ssh -p 2222 -N -L 8081:127.0.0.1:8081 ckw@192.168.5.31
export JCHENG_CAPTURE_URL=http://127.0.0.1:8081
export JCHENG_CAPTURE_TOKEN=change-me
```

## One-command start/stop

```bash
# service on the Orin + SSH tunnel + Studio, all wired
tools/studio/start_capture.sh

# without hardware (service preview/dry-run only)
tools/studio/start_capture.sh --dry-run

# status / graceful stop (finalize + convert) / stop without converting
tools/studio/start_capture.sh --status
tools/studio/start_capture.sh --stop
tools/studio/start_capture.sh --stop --no-convert

# replace a Studio that was started before /api/capture existed (same repo only)
tools/studio/start_capture.sh --restart-studio
```

The capture stack starts the **console router** with
`ARMPI_DEVICE=agilex.piper-x` as the initial console, so the PiPER workspace is
active and the picker can switch to another device console without a restart.
Each console has its own adapter, state and DB; a switch is refused while the
current console has a UI lease, active motion or a latched stop. The PiPER
console carries both teach and replay clients, but replay is refused while the
capture service reports connected (`REPLAY_CAPTURE_CONNECTED`): the capture
service and the system gateway must not write the same CAN channel. The router
base is mock; the child console settings come from the console file and the raw
`JCHENG_CAPTURE_URL/TOKEN`, `ARMPI_GATEWAY_V1_URL/TOKEN` environment.

The script keeps the token in `~/.config/jcheng/capture-token` (0600), state
and logs in `~/.local/state/jcheng-capture/`, and refuses to touch a port that
belongs to another service (the llama-server on 8080). A remote service that is
already running is reused; a service with a different token is reported, never
overwritten.

## Operator service

```bash
# on the Orin: same cameras/serials as the record CLI, plus the web port
PIPER_WEB_TOKEN=change-me ~/Projects/piper-collection/bin/piper_web_start.sh 8081
```

`--auto-convert` (default on) builds the training dataset when the service is
asked to quit; `--no-auto-convert` keeps only the raw dataset.

## Surface behaviour

- **Two camera tiles**: top (fixed base) and left wrist, relayed MJPEG.
- **Start / stop**: start records one episode with the chosen task label;
  stop can save or discard the in-flight episode.
- **Episode table**: per-episode task label and note editing; delete marks the
  episode `excluded` and keeps the raw data. Excluded episodes are dropped from
  the next training export.
- **Convert**: asks the service to build `training/<dataset>_train_<ts>/` with
  task overrides applied, exact quantiles recomputed, a `manifest.json`, and a
  validation load of the output dataset. Conversion is terminal: restart the
  service before recording again.

## Real session notes (2026-11-30)

- **Connect is asynchronous**: `/api/capture/connect` returns `ok` in
  milliseconds and the service reports `connected` with the cameras a few
  seconds later. The surface polls; an API caller must poll too.
- **Save is asynchronous**: `/api/capture/episode/stop` returns before the
  dataset write; the episode appears in the list when `save_episode` finishes.
- **Convert is queued**: the service handles the command between phases, so
  with teleop active `/api/convert` returns 202 but `conversion.state` stays
  `idle` until teleop stops. Stop teleop before converting.
- **Quit leaves the follower in CAN mode with torque**: the arm holds the last
  pose instead of going limp. The first session ended inside the envelope.
- **`start_capture.sh` host form**: `ORIN_HOST` is now `user@host` (no port);
  a legacy `user@host:port` is split into `ORIN_SSH_PORT` (default 22), because
  ssh rejects `192.168.5.31:22` as a hostname.

## Episode identity, quality and export linkage

The capture service API v1 still identifies an episode by its **list index**
and the deployed operator-side `piper_web.py` does not publish a stable
`episode_id`, `saved_at`, quality report or export manifest. Studio now makes
that index safe to edit without treating it as a permanent identity:

- `GET /api/capture/episodes` attaches a `revision` to every row. It is
  `sha256:` over the canonical observable episode fields (`episode_id`,
  `saved_at`, `index`, `task`, `frames`, `duration_s`, `excluded`, `note`), so
  a renumbered, reordered or edited list never reuses the previous revision.
- `PATCH` and `DELETE` require the caller's `If-Match` revision. A missing
  header is refused with HTTP 428 `CAPTURE_EPISODE_REVISION_REQUIRED`; a stale
  revision after a refresh, renumber or concurrent edit is refused with HTTP
  409 `CAPTURE_EPISODE_CHANGED` before any upstream mutation. The browser
  resends the revision it selected, so a refresh between selection and save
  cannot edit a different episode.
- The episode table shows the upstream quality value when supplied and shows
  “未评估” when it is absent (`quality: null` is not a passing score). It also
  shows an `export_manifest` reference when the upstream supplies one.
- “排除” remains exclusion from the next training export, not a physical
  deletion; conversion output and progress are relayed only as received.

Stable upstream episode ids, quality assessment and export-manifest generation
remain an operator-side capture-service integration dependency. Studio-side
revision checks close the index-renumbering race and never invent quality; the
external gap is recorded in `ST-15` and remains explicit.

## Boundaries and honesty

- Delete is an export-time exclusion, not an in-place rewrite of the raw
  dataset. The raw recording stays auditable.
- Conversion runs on the operator side; Studio only relays the trigger and the
  progress. Quantiles are exact only when
  `~/lerobot-setup/bin/recompute_dataset_stats.py` exists.
- A green mock suite is not hardware validation. Real capture evidence belongs
  in the repository's `evidence/`/`e2e/` records; the first session is
  `evidence/20261130_piper_capture_session/`.

## 原始数据与逐帧记录

默认的 Orin 启动流程保留 LeRobot 原始会话，包含已配置摄像头的视频、回合和任务索引、
从臂观测与录制动作。保存后的回合还在 `meta/capture_trace/episode-NNNNNN.jsonl`
保留从臂反馈、主臂输入、传给从臂驱动的请求、驱动返回目标及同一宿主时钟的阶段时间。
驱动暴露 PiPER SDK 接口时，也记录关节和夹爪 SDK 调用的实参。摄像头记录可关联到
具体图像的宿主缓冲区就绪时间。空值表示无法建立这种关联。
SDK 调用参数和驱动返回值可用于追溯命令。从臂反馈用于核验执行结果。
宿主缓冲区时间与物理曝光时间是不同的观测量。

以原始会话为提取源。再编码、筛选或重排回合时，使用源会话、回合编号和帧号回查
逐帧记录。可选择 `--stop --no-convert` 直接保留原始会话。
已运行的旧采集服务需在结束当前会话后用新启动流程重新启动，才会生成逐帧记录。

## 在工作台选择采集主机

「采集主机」下拉框切换采集服务。每台主机配置独立的本机 SSH 转发端口，视频和采集命令
随所选的服务地址发送。设备连接仍从页面中的「连接设备」启动。

| 入口 | Studio 服务端 URL 环境变量 | 令牌环境变量 |
| --- | --- | --- |
| 钛虎 AGX | `JCHENG_CAPTURE_TITAN_AGX_URL` | `JCHENG_CAPTURE_TITAN_AGX_TOKEN` |
| Thor | `JCHENG_CAPTURE_THOR_URL` | `JCHENG_CAPTURE_THOR_TOKEN` |
| 本机 · ckw | `JCHENG_CAPTURE_ORIN_CKW_URL` | `JCHENG_CAPTURE_ORIN_CKW_TOKEN` |
| Orin · ti5robot | `JCHENG_CAPTURE_ORIN_TI5ROBOT_URL` | `JCHENG_CAPTURE_ORIN_TI5ROBOT_TOKEN` |

URL 使用 `http://127.0.0.1:<本机转发端口>`。未配置的主机会显示「待接入」。
两个 SSH 账号如果指向同一台设备，可以指向同一个采集服务和令牌。
钛虎 AGX 的 ERCS 采集端需先提供此文档中的采集 API，才能接入页面。
本机 · ckw 使用明确配置的本机录制服务。旧的默认采集地址可能指向远程 Orin，
所以该地址不会自动作为本机入口使用。

本机 · ckw 是一套 PiPER 单臂和 DexHand。PiPER 的经典 CAN 与 DexHand 的 CAN FD
分开接入录制器，界面以一台设备显示。DexHand 自带的 UVC 相机在采集 API 中使用
`hand`，页面显示为「手部相机」。当前俯视使用 RealSense D435i RGB，序列号
`108223052644`，采集 API 中使用 `top`。录制器在同一会话时间轴上记录手臂、
灵巧手与两路相机。

Thor 的 Studio 入口使用本机 `127.0.0.1:18084` 转发至 Thor 的 `127.0.0.1:18086`。
FlowDAgger 继续使用 `8081`。Thor 上的 `jcheng-studio-thor-capture.service` 目前
以待机模式运行。端口独立，机械臂和相机仍须独占使用。在开启实采前先交接设备，
确认其他任务已释放 CAN 控制和相机，再启动采集硬件体检。

### 本机 · ckw 的同步原始回合

由采集主机独立运行录制服务。Studio 只使用 HTTP 采集契约，设置
`JCHENG_CAPTURE_ORIN_CKW_URL=http://127.0.0.1:18087` 即可连接已安装的本机服务。
CAN、V4L2 和 IIO 的部署及访问权限由采集主机负责。

录制器被动读取 CAN，使用主机单调时钟标记收到的反馈和读出的相机图像。
`observations` 每行包含一张手部 JPEG、六轴反馈角度（毫度）、四路手部传感器
原始角度，以及带时间戳的关节、电机和触觉 CAN 反馈。每路状态均须在相机读出
之前到达，且距相机读出不超过 150 ms，否则该图像计入回合元数据中的丢帧数。
配置 `--top` 后，录制开始前两路相机都要就绪。每行额外保存最近且不晚于手部图像
的俯视 JPEG 和主机读出时间，两张图像的读出时间相差最多 150 ms。俯视信号中断
时暂停写入同步帧并累计丢帧。
`can_frames` 独立保留回合中的原始标准数据帧。时间戳表示主机观测时间，
相机曝光和设备内部采样时间需要硬件时钟才能测得。

每次保存生成一个 `episode-*.sqlite3` 文件，回合列表在服务重启后从这些文件加载。
原始观察回合可用于提取和后续整理。训练动作、外部控制指令及特定训练格式转换
需要独立的采集或转换流程。

### 钛虎 AGX 的独立采集入口

Studio 通过 `JCHENG_CAPTURE_TITAN_AGX_URL=http://127.0.0.1:18088` 访问 SSH
转发到 AGX 的 `127.0.0.1:18088`。AGX 上的
`jcheng-studio-agx-capture.service` 运行 `tools/studio/ercs_capture.py`，
使用 NRP 自带的录制与素材打包功能。NRP 原服务继续监听 `8766`，Operator 服务继续
监听 `8765`。适配层从现有 Operator 相机数据流读取预览。

工作台提供「观测采集」和「遥操作采集」。两种模式都保存头部、左腕、右腕的 RGB
视频以及 ERCS 机器人状态。遥操作模式使用原生 NRP `dual` 回合。先在 AGX 原
操作台开启遥操作并等到 `RUNNING`，再在 Studio 选择「遥操作采集」并开始录制。
Studio 负责录制的开始、保存和丢弃，遥操作的启停由原操作台负责。

状态、动作事件与素材沿用 AGX 的原生数据目录。回合列表显示三路相机中最少的帧数，
每路的计数保存在素材清单中。遥操作回合还核对原生 `events.jsonl` 中来源为
`TELEOP`、有下发时间且至少一个控制域接收的指令事件。回合列表显示核对数量，
为零时提示无已接收动作，原始记录仍可供审查。

两个网页入口共享同一个 NRP 录制器。Studio 在检测到其他活动回合时拒绝开始，
结束和丢弃前核对当前回合的编号。请从启动本回合的入口结束录制。


### Orin · ti5robot 的单臂采集

Studio 本机 `127.0.0.1:8081` 转发到 Orin 的 `127.0.0.1:18089`。该服务用
由 Orin 独立运行单臂录制器，通过 `can_follower1` 读取关节反馈，并通过
`--top` 和 `--camera` 按序列号绑定俯视 Gemini 335L 和腕部 Gemini 305。
`can_follower1` 是这台 Orin 上单臂适配器的现有接口名。录制器被动读取反馈，并把
两路图像和关节状态写入同一回合。两路相机都出帧后，工作台才开放同步录制。

#### ckw 的 RealSense 扩展数据

本机可用 `--realsense 108223052644 --top <RGB> --depth <Z16> --ir <GREY> --realsense-imu`
配置 D435i。录制服务独占打开图像节点，独立操作台使用 `--recorder-port 18087`
共享彩色画面。深度和红外预览使用 JPEG，保存的深度和红外为无损 PNG。
深度是相机原生 16 位计数，未经彩色配准或米制标定。

同一 SQLite 回合保留 `observations`、`can_frames`、`realsense_frames`、
`imu`。观察行中的 `top_monotonic_ns` 和 `realsense_refs` 对应
`realsense_frames.monotonic_ns`。IMU 分别读取 D435i 的 IIO 加速度和角速度，
保留原始整数、缩放和轴读取起止时间，转换值单位为 m/s² 和 rad/s。
各路使用主机单调时间戳进行关联。IIO 三轴通过轮询先后读取，时间戳表示主机读出，
相机帧的曝光时刻和 IMU 设备采样时刻需要硬件同步另行校验。

#### 从 Studio 审核本机 ckw 回合

「数据审查工作台」中的「本机 ckw 回合审核」会列出本机已经保存的 SQLite 回合。
保存后也可以直接点击采集工作台回合列表里的审核链接。Studio 后端默认只读
`~/.local/share/jcheng/ckw-capture`，可通过 `JCHENG_CKW_REVIEW_ROOT` 指定目录。
回放以手部相机帧为时间轴，画面按回合内的配对引用读取，IMU 使用 150 ms 内最近的
采样。审核结论和备注存于服务端同目录的 `reviews.sqlite3`，按回合编号和保存时间关联。
工作台可筛选「仅看通过」。旧浏览器审核记录在服务端尚无该回合结论时可载入为草稿，
由审核人点击保存后同步到服务端。深度图增强亮度用于回看，原始 16 位图保存在回合中。
