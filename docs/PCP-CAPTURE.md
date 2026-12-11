# PixelCodePolicy 的 PiPER 托盘素材

Studio 的「数据采集工作台」可检查托盘素材采集和导出的结构。源素材保留为
LeRobot v3，PixelCodePolicy 使用托盘项目核验并转换得到的
`demonstrations.zarr`。

| 阶段 | 托盘项目要求 | 可核验的结果 |
| --- | --- | --- |
| 采集 | 左侧单臂从臂、640×480@30 Hz、俯视 `top` 和左腕 `left_wrist`，完整示教分成独立回合 | 开始录制前检查服务已就绪且上报两路相机。采集完成后检查帧率和录像对应关系。 |
| 源素材 | LeRobot v3，状态和动作列与回合、帧号和两路视频对应 | 导入 `lab_pcp audit-data` 生成的 `audit.json`。检查回合边界和数据索引、两路视频解码、30 Hz 名义帧率和源文件清单摘要。 |
| 原生转换 | 同一索引的实发绝对目标、从臂实测反馈、双摄采样时间及经核对的关节、TCP、夹爪和相机标定 | 由托盘项目核验采集证据并冻结合格分区，再运行 `lab_pcp convert`。导入与源清单摘要一致的 `conversion_report.json` 可查看官方读取结果。 |

[上游示教读取器](https://github.com/Jianghanxiao/PixelCodePolicy/blob/40cc4d5e27d2d4557546d7d0b4d50d5721dd3703/pixel_policy/demonstrations.py)
要求 `data/state`、`data/action` 和 `data/head_camera` 与
`meta/episode_ends` 同步。腕部视角是上游可选项，PiPER 托盘项目使用左腕视角。
[上游技术接口](https://github.com/Jianghanxiao/PixelCodePolicy/blob/40cc4d5e27d2d4557546d7d0b4d50d5721dd3703/prompt/technical_interface.md)
定义的 RAW16 由左右臂各 8 个数构成，依次为末端绝对位置（米）、wxyz 单位四元数
和归一化夹爪状态。托盘项目把俯视映射为 `head_camera`，左腕映射为
`wrist_1_camera`，输出 15 Hz、320×240、HWC uint8 的 RGB。单臂配置使用经核对的
右臂占位值。托盘 R50 的 50 个回合来自冻结的合格分区。

## 采集、收尾和审计

使用固定的 PiPER 左臂启动配置。开始新的素材会话时运行以下命令，页面会打开
「启用双视角录制检查」。两路相机仍由 Orin 启动器的设备配置绑定。

```sh
tools/studio/start_capture.sh --pcp-source --open
```

录完后在采集页「收尾并退出」，或运行
`tools/studio/start_capture.sh --stop --no-convert`，保留原始会话数据。
在保存数据的主机或审核副本所在机器上，用托盘项目解析好的 Python 环境运行审计。
审计输出目录应在源数据目录之外。

```sh
python -m lab_pcp audit-data /path/to/raw-lerobot /path/to/source-audit
```

将输出的 `audit.json` 导入采集工作台。审核过实发目标、反馈、时间关系、标定及分区后，
仍由托盘项目执行正式转换并验证官方读取器。

```sh
python -m lab_pcp convert \
  --raw-root /path/to/raw-lerobot \
  --manifest /path/to/source-audit/raw_manifest.json \
  --split-file /path/to/frozen-split.json \
  --config /path/to/reviewed-conversion.json \
  --out /path/to/new-pcp-export
```

Orin 目前的录制循环把遥操作请求保存在原有 `action` 列。其发送路径还会限幅和
量化，导出时间轴由帧号与名义帧率生成。原生采集端需要在同一回合和帧号下保存
实际提交给设备接口的绝对关节及夹爪目标、该帧的实测反馈，并带上两台相机的帧序号、
采样时刻与用于核对时钟关系的记录。物理到位结果由独立评价给出。此前批准的历史
请求目标变体有自己的数据范围、来源标签和分区。
