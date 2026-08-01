import { Link } from "react-router-dom";
import { ExternalLink } from "lucide-react";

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
  const usage = metrics.usage;
  return (
    <section className="run-metrics" aria-label="运行信息">
      <header>
        <div>
          <p>平台指标</p>
          <h2>运行信息</h2>
        </div>
        {traceRunId && (
          <Link to={`/runs/${traceRunId}`}>
            查看链路 <ExternalLink size={14} aria-hidden="true" />
          </Link>
        )}
      </header>
      <dl>
        <div><dt>run_id</dt><dd>{traceRunId ?? metrics.runId ?? "—"}</dd></div>
        <div><dt>模型</dt><dd>{model ?? "—"}</dd></div>
        <div><dt>Requested / Effective Thinking</dt><dd>{requestedThinking ?? "—"} / {effectiveThinking ?? "—"}</dd></div>
        <div><dt>Run 数</dt><dd>{metrics.runCount ?? "—"}</dd></div>
        <div><dt>模型请求数</dt><dd>{metrics.modelRequestCount ?? "—"}</dd></div>
        <div><dt>输入 / 输出 / 总 Token</dt><dd>{usage ? `${usage.input_tokens} / ${usage.output_tokens} / ${usage.total_tokens}` : "—"}</dd></div>
        <div><dt>缓存 Token</dt><dd>{usage ? `读取 ${usage.cache_read_tokens} · 写入 ${usage.cache_write_tokens}` : "—"}</dd></div>
        <div><dt>耗时</dt><dd>{formatDuration(metrics.durationMs)}</dd></div>
      </dl>
    </section>
  );
};
