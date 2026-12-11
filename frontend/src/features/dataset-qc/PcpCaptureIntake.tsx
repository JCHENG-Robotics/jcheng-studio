import { useRef, useState, type ChangeEvent } from "react";
import {
  PCP_AUDIT_LIMIT, PCP_SOURCE_FPS, pcpConversionReportSchema, pcpSourceAuditSchema, pcpSourceChecks,
  type PcpConversionReport, type PcpSourceAudit,
} from "./pcpCapture";

export function PcpCaptureIntake({ enabled, onChange, onUsePlan }: {
  enabled: boolean;
  onChange: (enabled: boolean) => void;
  onUsePlan: () => void;
}) {
  const [audit, setAudit] = useState<PcpSourceAudit>();
  const [conversion, setConversion] = useState<PcpConversionReport>();
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const request = useRef(0);
  const checks = audit && pcpSourceChecks(audit);
  const passed = checks && Object.values(checks).every(Boolean);
  const conversionMatches = passed && conversion && conversion.raw_manifest_sha256 === audit?.raw_manifest_sha256 &&
    conversion.episodes <= audit.episodes && conversion.frames <= audit.indexed_rows;
  const conversionTitle = conversion?.mode === "r50" ? "原生 RAW16 报告显示官方读取通过" :
    conversion?.mode === "r50_requested_targets" ? "请求目标离线变体报告显示官方读取通过" :
      "合成测试报告显示官方读取通过";

  async function importReport(event: ChangeEvent<HTMLInputElement>, kind: "source" | "conversion") {
    const input = event.currentTarget;
    const file = input.files?.[0];
    input.value = "";
    if (!file) return;
    const sequence = ++request.current;
    if (kind === "source") setAudit(undefined);
    else setConversion(undefined);
    setError("");
    setMessage("正在读取报告…");
    try {
      const maxBytes = kind === "source" ? PCP_AUDIT_LIMIT : 8 * 1024 * 1024;
      if (file.size > maxBytes) throw new Error("report size");
      const raw: unknown = JSON.parse(await file.text());
      if (sequence !== request.current) return;
      if (kind === "source") setAudit(pcpSourceAuditSchema.parse(raw));
      else setConversion(pcpConversionReportSchema.parse(raw));
    } catch {
      if (sequence === request.current) setError(kind === "source"
        ? "请导入托盘项目生成的 audit.json。报告必须完整且小于 256 KB。"
        : "请导入包含官方读取结果的 conversion_report.json，大小需小于 8 MB。");
    } finally {
      if (sequence === request.current) setMessage("");
    }
  }

  return <section className="qc-panel qc-ops-panel" aria-labelledby="pcp-capture-heading">
    <div className="qc-ops-heading">
      <div>
        <h2 id="pcp-capture-heading">PixelCodePolicy 素材采集</h2>
        <p className="qc-form-note">托盘插入 · 俯视和左腕 RGB · {PCP_SOURCE_FPS} Hz 原始录制</p>
      </div>
      <label className="qc-pcp-switch">
        <input type="checkbox" checked={enabled} onChange={(event) => onChange(event.target.checked)} />
        启用双视角录制检查
      </label>
    </div>
    {enabled && <div className="qc-ops-body qc-pcp-intake">
      <p className="qc-form-note">开始录制前检查 Orin 上报的两路相机。帧率、回合边界和录像索引在导出后核验。</p>
      <div className="qc-collection-actions">
        <button type="button" className="qc-button" onClick={onUsePlan}>套用托盘采集计划</button>
        <label className="qc-button qc-import-snapshot">导入结构审计报告
          <input type="file" aria-label="导入结构审计报告" accept=".json,application/json" disabled={!!message}
            onChange={(event) => void importReport(event, "source")} />
        </label>
        <label className="qc-button qc-import-snapshot">导入 RAW16 转换报告
          <input type="file" aria-label="导入 RAW16 转换报告" accept=".json,application/json" disabled={!!message}
            onChange={(event) => void importReport(event, "conversion")} />
        </label>
      </div>
      {message && <p className="qc-form-note" role="status">{message}</p>}
      {error && <p className="qc-alert" role="alert">{error}</p>}
      {audit && checks && <div className="qc-pcp-audit" role="status">
        <p><strong>{passed ? "报告显示源素材结构通过" : "报告显示源素材需检查"}</strong> · {audit.dataset}</p>
        <p className="qc-form-note">{audit.episodes} 个回合 · {audit.indexed_rows.toLocaleString("zh-CN")} 个索引帧 · {audit.fps} Hz</p>
        <dl className="qc-pcp-audit-checks">
          <div><dt>LeRobot v3 与回合索引</dt><dd>{checks.layout ? "通过" : "需检查"}</dd></div>
          <div><dt>俯视与左腕录像索引</dt><dd>{checks.cameras ? "通过" : "缺少视角或解码记录"}</dd></div>
          <div><dt>30 Hz 录制配置</dt><dd>{checks.cadence ? "通过" : "帧率不符"}</dd></div>
        </dl>
        <p className="qc-form-note qc-capture-path">源文件清单 SHA-256 · {audit.raw_manifest_sha256}</p>
      </div>}
      {conversion && !conversionMatches && <p className="qc-alert" role="status">
        先导入同一份源数据的合格结构报告。两个报告的源文件清单摘要必须一致。
      </p>}
      <div>
        <strong>{conversionMatches ? conversionTitle : "原生 RAW16 转换待核验"}</strong>
        {conversionMatches ? <p className="qc-form-note">{conversion.episodes} 个回合 · {conversion.frames} 帧 · 15 Hz · {conversion.method.source_action_provenance}</p> :
          <p className="qc-form-note">需要逐帧实发目标、从臂反馈与双摄采样时间，以及经核对的 TCP 和夹爪标定。</p>}
      </div>
    </div>}
  </section>;
}
