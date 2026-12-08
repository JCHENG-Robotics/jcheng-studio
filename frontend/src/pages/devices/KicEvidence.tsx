import { useId, useRef, useState, type ChangeEvent } from "react";
import { z } from "zod";
import { Button, Card, ErrorBanner, KeyValue, StatusChip } from "../../components/ui";

const maximumReportBytes = 1024 * 1024;
const text = z.string().min(1);
const fingerprint = z.string().regex(/^sha256:[a-f0-9]{64}$/);
const count = z.number().int().nonnegative();
const magnitude = z.number().nonnegative();
const engine = z.object({
  provided: z.boolean(),
  verdict: z.enum(["PASS", "FAIL", "BLOCKED", "NOT_PROVIDED"]),
  test_kind: text.nullish(),
  max_translation_m: magnitude.nullish(),
  max_orientation_rad: magnitude.nullish(),
});

const diagnosticSchema = z.object({
  schema: z.literal("jcheng.kic.diagnostic.v1"),
  offline_only: z.literal(true),
  hardware_access: z.literal(false),
  motion_authority: z.literal("none"),
  dataset: z.object({
    fingerprint: fingerprint.nullish(),
    representation: text,
    episodes: count.nullish(),
    frames: count.nullish(),
    detected_state_names: z.array(text).nullish(),
  }),
  mapping: z.object({
    preferred: text,
    applicability: text,
    source_unit: text.nullish(),
    gripper_inverted: z.boolean().nullish(),
  }),
  model: z.object({
    fingerprint: fingerprint.nullish(),
    joint_count: count,
    zero_link6_m: z.tuple([z.number(), z.number(), z.number()]).nullish(),
  }),
  engines: z.object({ mujoco: engine, gazebo: engine }),
  uncertainty: z.object({
    provided: z.boolean(),
    monte_carlo_1deg_p95_m: magnitude.nullish(),
    tcp_candidates: z.object({ candidates_m: z.array(magnitude) }).nullish(),
  }),
  blocked: z.array(text),
  status: z.object({
    data_semantics: z.enum(["INFERRED", "VERIFIED"]),
    reference_fk: z.enum(["READY", "BLOCKED"]),
    physical_calibration: z.literal("NO"),
  }),
}).refine((report) => {
  const referenceReady = report.status.reference_fk === "READY";
  const referenceHasModel = report.model.fingerprint && report.model.joint_count > 0 && report.model.zero_link6_m;
  return (
    (!referenceReady || Boolean(referenceHasModel)) &&
    (report.status.data_semantics !== "VERIFIED" ||
      (report.mapping.applicability === "VERIFIED" && Boolean(report.dataset.fingerprint))) &&
    Object.values(report.engines).every(
      (result) => result.verdict !== "PASS" || (result.provided && referenceReady),
    ) &&
    (report.engines.gazebo.verdict !== "PASS" || Boolean(report.engines.gazebo.test_kind))
  );
});

type Report = z.infer<typeof diagnosticSchema>;
type Engine = z.infer<typeof engine>;
type ImportState =
  | { kind: "empty" }
  | { kind: "reading" }
  | { kind: "error"; message: string }
  | { kind: "loaded"; fileName: string; report: Report };

function EngineResult({ result }: { result: Engine }) {
  const tone = result.verdict === "PASS" ? "ok" : result.verdict === "FAIL" ? "fault" : "warning";
  return (
    <>
      <StatusChip tone={tone} label={result.verdict} />
      {result.test_kind && <span className="mono kic-evidence-token">{result.test_kind}</span>}
    </>
  );
}

function EngineResidual({ result }: { result: Engine }) {
  if (
    !result.provided || result.verdict === "BLOCKED" || result.verdict === "NOT_PROVIDED"
    || (result.max_translation_m == null && result.max_orientation_rad == null)
  ) {
    return "未提供";
  }
  const position = result.max_translation_m == null ? "—" : `${result.max_translation_m.toExponential(2)} m`;
  const orientation = result.max_orientation_rad == null ? "—" : `${result.max_orientation_rad.toExponential(2)} rad`;
  return `${position} / ${orientation}`;
}

export function KicEvidence() {
  const hintId = useId();
  const fileInput = useRef<HTMLInputElement>(null);
  const [state, setState] = useState<ImportState>({ kind: "empty" });

  async function openReport(event: ChangeEvent<HTMLInputElement>) {
    const file = event.currentTarget.files?.[0];
    event.currentTarget.value = "";
    if (!file) return;
    if (file.size > maximumReportBytes) {
      setState({ kind: "error", message: "报告超过 1 MiB。请选择 KIC 导出的诊断 JSON。" });
      return;
    }
    setState({ kind: "reading" });
    let contents: unknown;
    try {
      contents = JSON.parse(await file.text());
    } catch (error) {
      const message = error instanceof SyntaxError ? "JSON 格式无效。请选择有效的报告。" : "无法读取选中的文件。";
      setState({ kind: "error", message });
      return;
    }

    const result = diagnosticSchema.safeParse(contents);
    if (!result.success) {
      setState({ kind: "error", message: "报告格式不受支持，或诊断状态与证据字段不一致。" });
      return;
    }
    setState({ kind: "loaded", fileName: file.name, report: result.data });
  }

  return (
    <Card title="KIC 离线运动学诊断" className="kic-evidence">
      <div className="kic-evidence-picker">
        <Button
          aria-describedby={hintId}
          disabled={state.kind === "reading"}
          onClick={() => fileInput.current?.click()}
        >
          打开 KIC 诊断 JSON
        </Button>
        <input
          ref={fileInput}
          type="file"
          accept=".json,application/json"
          hidden
          onChange={openReport}
        />
        <p className="muted" id={hintId}>
          选择 <code>kic_diagnose.py</code> 导出的文件。报告在当前浏览器中读取。
        </p>
      </div>
      {state.kind === "empty" && <StatusChip tone="neutral" label="NOT_PROVIDED" />}
      {state.kind === "reading" && <p role="status">正在读取报告…</p>}
      {state.kind === "error" && <ErrorBanner message={state.message} />}
      {state.kind === "loaded" && (
        <>
          <p className="kic-evidence-token" role="status">已打开 {state.fileName}</p>
          <ReportContents report={state.report} />
        </>
      )}
    </Card>
  );
}

function ReportContents({ report }: { report: Report }) {
  const { dataset, mapping, model, engines, uncertainty, blocked, status } = report;
  const tcpCandidates = uncertainty.provided ? uncertainty.tcp_candidates?.candidates_m : undefined;
  const p95 = uncertainty.provided ? uncertainty.monte_carlo_1deg_p95_m : null;
  return (
    <>
      <div className="grid grid-2">
        <div className="kv-list">
          <KeyValue label="物理校准"><StatusChip tone="warning" label={status.physical_calibration} /></KeyValue>
          <KeyValue label="数据语义">
            <StatusChip tone={status.data_semantics === "VERIFIED" ? "ok" : "warning"} label={status.data_semantics} />
          </KeyValue>
          <KeyValue label="参考 FK">
            <StatusChip tone={status.reference_fk === "READY" ? "info" : "warning"} label={status.reference_fk} />
          </KeyValue>
        </div>
        <div className="kv-list">
          <KeyValue label="MuJoCo"><EngineResult result={engines.mujoco} /></KeyValue>
          <KeyValue label="Gazebo"><EngineResult result={engines.gazebo} /></KeyValue>
        </div>
      </div>
      <h3 className="kic-evidence-heading">阻断项</h3>
      {blocked.length ? (
        <ul className="device-source-list mono kic-evidence-token">
          {blocked.map((item, index) => <li key={index}>{item}</li>)}
        </ul>
      ) : <p className="muted">报告未记录阻断项。</p>}
      <details className="kic-evidence-details">
        <summary>模型、映射与不确定性</summary>
        <div className="kv-list">
          <KeyValue label="状态表示">{dataset.representation}</KeyValue>
          <KeyValue label="Episode / 帧">{dataset.episodes ?? "—"} / {dataset.frames ?? "—"}</KeyValue>
          <KeyValue label="数据指纹"><span className="mono">{dataset.fingerprint ?? "未提供"}</span></KeyValue>
          <KeyValue label="状态字段">{dataset.detected_state_names?.join(", ") || "未提供"}</KeyValue>
          <KeyValue label="映射"><span className="mono">{mapping.preferred}</span></KeyValue>
          <KeyValue label="映射适用性">{mapping.applicability}</KeyValue>
          <KeyValue label="来源单位">{mapping.source_unit ?? "未提供"}</KeyValue>
          <KeyValue label="夹爪反向">
            {mapping.gripper_inverted == null ? "未提供" : mapping.gripper_inverted ? "是" : "否"}
          </KeyValue>
          <KeyValue label="模型指纹"><span className="mono">{model.fingerprint ?? "未提供"}</span></KeyValue>
          <KeyValue label="模型关节数">{model.joint_count}</KeyValue>
          <KeyValue label="零位 link6">
            {model.zero_link6_m ? `${model.zero_link6_m.map((value) => value.toFixed(4)).join(", ")} m` : "未提供"}
          </KeyValue>
          <KeyValue label="MuJoCo 最大误差"><EngineResidual result={engines.mujoco} /></KeyValue>
          <KeyValue label="Gazebo 最大误差"><EngineResidual result={engines.gazebo} /></KeyValue>
          <KeyValue label="TCP 候选">
            {tcpCandidates?.length
              ? `${tcpCandidates.map((value) => (value * 1000).toFixed(1)).join(", ")} mm`
              : "未提供"}
          </KeyValue>
          <KeyValue label="1° 零位偏移的 TCP P95">
            {p95 == null ? "未提供" : `${(p95 * 1000).toFixed(2)} mm`}
          </KeyValue>
        </div>
      </details>
    </>
  );
}
