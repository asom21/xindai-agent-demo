import { useState } from "react";
import { Link } from "react-router-dom";
import { ChevronDown, ExternalLink } from "lucide-react";

import type { RunMetrics as RunMetricsValue } from "../services/streamProtocol";
import type { EffectiveThinking, ThinkingLevel } from "../types";

interface RunMetricsProps {
  traceRunId?: string;
  model?: string;
  requestedThinking?: ThinkingLevel;
  effectiveThinking?: EffectiveThinking;
  metrics: RunMetricsValue;
}

const formatDuration = (durationMs: number | undefined): string =>
  durationMs === undefined ? "—" : `${(durationMs / 1000).toFixed(2)} 秒`;

export const RunMetrics = ({
  traceRunId,
  model,
  requestedThinking,
  effectiveThinking,
  metrics,
}: RunMetricsProps) => {
  const [expanded, setExpanded] = useState(false);
  const usage = metrics.usage;
  return (
    <section className="run-metrics" aria-label="运行信息">
      <header className="run-metrics__header">
        <div className="run-metrics__title">
          <p>平台指标</p>
          <h2>运行信息</h2>
        </div>
        <div className="run-metrics__summary" aria-label="运行摘要">
          <span><small>模型请求数</small><strong>{metrics.modelRequestCount ?? "—"}</strong></span>
          <span><small>总 Token</small><strong>{usage?.total_tokens ?? "—"}</strong></span>
          <span><small>耗时</small><strong>{formatDuration(metrics.durationMs)}</strong></span>
        </div>
        <div className="run-metrics__actions">
          {traceRunId ? (
          <Link to={`/runs/${traceRunId}`}>
            查看链路 <ExternalLink size={14} aria-hidden="true" />
          </Link>
          ) : <span className="run-metrics__trace-unavailable">查看链路</span>}
          <button
            type="button"
            aria-expanded={expanded}
            aria-label={expanded ? "收起运行详情" : "展开运行详情"}
            onClick={() => setExpanded((current) => !current)}
          >
            <ChevronDown className="run-metrics__chevron" size={17} aria-hidden="true" />
          </button>
        </div>
      </header>
      {expanded && (
        <dl className="run-metrics__details">
          <div><dt>run_id</dt><dd>{traceRunId ?? metrics.runId ?? "—"}</dd></div>
          <div><dt>模型</dt><dd>{model ?? "—"}</dd></div>
          <div><dt>Requested / Effective Thinking</dt><dd>{requestedThinking ?? "—"} / {effectiveThinking ?? "—"}</dd></div>
          <div><dt>Run 数</dt><dd>{metrics.runCount ?? "—"}</dd></div>
          <div><dt>输入 / 输出 Token</dt><dd>{usage ? `${usage.input_tokens} / ${usage.output_tokens}` : "—"}</dd></div>
          <div><dt>缓存 Token</dt><dd>{usage ? `读取 ${usage.cache_read_tokens} · 写入 ${usage.cache_write_tokens}` : "—"}</dd></div>
        </dl>
      )}
    </section>
  );
};
