import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  ArrowLeft,
  ExternalLink,
  GitBranch,
  ShieldCheck,
  Sparkles,
} from "lucide-react";

import { ApiError } from "../api/http";
import { fetchRunTrace } from "../features/fetch-agent/services/fetchAgentApi";
import type {
  RunEvent,
  RunRecordResponse,
  StageSnapshot,
  UsageSnapshot,
  ValidationCheck,
} from "../features/fetch-agent/types";
import "../styles/run-trace.css";

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const RUN_STATUS_LABELS: Record<RunRecordResponse["status"], string> = {
  pending: "等待中",
  running: "运行中",
  completed: "已完成",
  failed: "失败",
  cancelled: "已取消",
};

const STAGE_STATUS_LABELS: Record<StageSnapshot["status"], string> = {
  pending: "等待中",
  running: "运行中",
  completed: "已完成",
  failed: "失败",
  cancelled: "已取消",
};

const VALIDATION_STATUS_LABELS: Record<ValidationCheck["status"], string> = {
  passed: "通过",
  failed: "失败",
  skipped: "跳过",
};

type RouterState = "pending" | "running" | "completed" | "failed" | "cancelled";

const ROUTER_STATE_LABELS: Record<RouterState, string> = {
  pending: "未执行",
  running: "执行中",
  completed: "已执行",
  failed: "失败",
  cancelled: "已取消",
};

const USAGE_COLUMNS: Array<{ key: keyof UsageSnapshot; label: string }> = [
  { key: "requests", label: "请求数" },
  { key: "tool_calls", label: "工具调用" },
  { key: "input_tokens", label: "输入 Token" },
  { key: "output_tokens", label: "输出 Token" },
  { key: "cache_read_tokens", label: "缓存读取 Token" },
  { key: "cache_write_tokens", label: "缓存写入 Token" },
  { key: "total_tokens", label: "总 Token" },
];

type PageState =
  | { kind: "loading" }
  | { kind: "ready"; record: RunRecordResponse }
  | { kind: "not-found" }
  | { kind: "invalid-run-id" }
  | { kind: "error"; code: string | null };

const isAbortError = (error: unknown): boolean =>
  (error instanceof DOMException && error.name === "AbortError") ||
  (typeof error === "object" &&
    error !== null &&
    "name" in error &&
    error.name === "AbortError");

const formatDuration = (durationMs: number | null): string => {
  if (durationMs === null) {
    return "未完成";
  }
  if (durationMs < 1_000) {
    return `${Math.round(durationMs)} ms`;
  }
  return `${(durationMs / 1_000).toFixed(2).replace(/\.00$/, "")} 秒`;
};

const formatStartedAt = (value: string): string => {
  try {
    return new Intl.DateTimeFormat("zh-CN", {
      dateStyle: "medium",
      timeStyle: "medium",
      hour12: false,
    }).format(new Date(value));
  } catch {
    return "时间不可用";
  }
};

const uniqueEvents = (events: RunEvent[]): RunEvent[] => {
  const seen = new Set<string>();
  return events.filter((event) => {
    if (seen.has(event.event_id)) {
      return false;
    }
    seen.add(event.event_id);
    return true;
  });
};

const stageEvents = (events: RunEvent[], stage: "intent" | "extraction") => ({
  capabilities: [
    ...new Set(
      events
        .filter(
          (event) =>
            event.stage === stage && event.event_type === "capability.loaded",
        )
        .map((event) => event.data?.capability_id)
        .filter((capability): capability is string => Boolean(capability)),
    ),
  ],
  requests: events.filter(
    (event) =>
      event.stage === stage && event.event_type === "model.request.completed",
  ),
});

const usageMismatches = (record: RunRecordResponse): string[] => {
  if (record.status === "pending" || record.status === "running") {
    return [];
  }
  const stageUsages = [record.intent_stage?.usage, record.extraction_stage?.usage];
  return USAGE_COLUMNS.filter(({ key }) => {
    const stageTotal = stageUsages.reduce(
      (total, stageUsage) => total + (stageUsage?.[key] ?? 0),
      0,
    );
    return stageTotal !== record.usage[key];
  }).map(({ label }) => label);
};

const deriveRouterState = (record: RunRecordResponse): RouterState => {
  if (record.error?.stage === "router") {
    return record.status === "cancelled" ? "cancelled" : "failed";
  }
  if (record.selected_skill_id) {
    return "completed";
  }
  if (record.intent_stage?.status !== "completed") {
    return "pending";
  }
  if (record.status === "cancelled") {
    return "cancelled";
  }
  if (record.status === "running") {
    return "running";
  }
  return "pending";
};

interface StageCardProps {
  title: string;
  subtitle: string;
  snapshot: StageSnapshot | null;
  capabilities: string[];
  requests: RunEvent[];
}

const RunStageCard = ({
  title,
  subtitle,
  snapshot,
  capabilities,
  requests,
}: StageCardProps) => (
  <article className="run-trace-step">
    <header>
      <div>
        <p>{subtitle}</p>
        <h2>{title}</h2>
      </div>
      <span
        className={`run-trace-badge run-trace-badge--${snapshot?.status ?? "pending"}`}
      >
        {snapshot ? STAGE_STATUS_LABELS[snapshot.status] : "未开始"}
      </span>
    </header>
    <dl className="run-trace-step__meta">
      <div>
        <dt>耗时</dt>
        <dd>{formatDuration(snapshot?.duration_ms ?? null)}</dd>
      </div>
      <div>
        <dt>模型请求</dt>
        <dd>{requests.length}</dd>
      </div>
    </dl>
    <div className="run-trace-capabilities">
      <h3>Capability</h3>
      {capabilities.length > 0 ? (
        <ul>
          {capabilities.map((capability) => (
            <li key={capability}>{capability}</li>
          ))}
        </ul>
      ) : (
        <p>无 Capability 加载记录</p>
      )}
    </div>
    <div className="run-trace-requests">
      <h3>模型请求</h3>
      {requests.length > 0 ? (
        <ol>
          {requests.map((request, index) => (
            <li key={request.event_id}>
              <strong>
                模型请求 {request.data?.model_request_count ?? index + 1}
              </strong>
              {request.usage_delta ? (
                <span>
                  输入 {request.usage_delta.input_tokens} · 输出{" "}
                  {request.usage_delta.output_tokens} · 总计{" "}
                  {request.usage_delta.total_tokens} Token
                </span>
              ) : (
                <span>未记录 Usage</span>
              )}
            </li>
          ))}
        </ol>
      ) : (
        <p>无模型请求记录</p>
      )}
    </div>
  </article>
);

const LoadingOrError = ({ state }: { state: Exclude<PageState, { kind: "ready" }> }) => {
  let message = "";
  if (state.kind === "not-found") {
    message = "该运行不存在或服务已重启";
  } else if (state.kind === "invalid-run-id") {
    message = "运行标识无效，无法加载链路";
  } else if (state.kind === "error") {
    message = "暂时无法加载运行链路，请稍后重试";
  }

  return (
    <main className="run-trace-page run-trace-page--state">
      <section className="run-trace-state" aria-labelledby="run-trace-title">
        <p className="run-trace-eyebrow">内置可观测性</p>
        <h1 id="run-trace-title">运行链路</h1>
        {state.kind === "loading" ? (
          <p role="status">正在加载运行链路</p>
        ) : (
          <div role="alert">
            <p>{message}</p>
            {state.kind === "error" && state.code && (
              <code>{state.code}</code>
            )}
          </div>
        )}
        <Link to="/agents/fetch">返回取数页</Link>
      </section>
    </main>
  );
};

export const RunTracePage = () => {
  const { runId } = useParams<{ runId: string }>();
  const [state, setState] = useState<PageState>({ kind: "loading" });

  useEffect(() => {
    if (!runId || !UUID_PATTERN.test(runId)) {
      setState({ kind: "invalid-run-id" });
      return undefined;
    }

    const controller = new AbortController();
    setState({ kind: "loading" });
    void fetchRunTrace(runId, controller.signal)
      .then((record) => {
        if (!controller.signal.aborted) {
          setState({ kind: "ready", record });
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted || isAbortError(error)) {
          return;
        }
        if (
          error instanceof ApiError &&
          error.status === 404 &&
          error.code === "run_not_found"
        ) {
          setState({ kind: "not-found" });
          return;
        }
        setState({
          kind: "error",
          code: error instanceof ApiError ? error.code : null,
        });
      });

    return () => controller.abort();
  }, [runId]);

  if (state.kind !== "ready") {
    return <LoadingOrError state={state} />;
  }

  const { record } = state;
  const events = uniqueEvents(record.events);
  const view = {
    intent: stageEvents(events, "intent"),
    extraction: stageEvents(events, "extraction"),
    mismatches: usageMismatches(record),
  };
  const routerState = deriveRouterState(record);
  const usageRows: Array<{ label: string; usage: UsageSnapshot | null }> = [
    { label: "Run 1 · 意图识别", usage: record.intent_stage?.usage ?? null },
    { label: "Run 2 · 结构化提取", usage: record.extraction_stage?.usage ?? null },
    { label: "运行总计", usage: record.usage },
  ];

  return (
    <main className="run-trace-page">
      <header className="run-trace-header">
        <div>
          <Link className="run-trace-back" to="/agents/fetch">
            <ArrowLeft size={17} aria-hidden="true" />
            返回取数页
          </Link>
          <p className="run-trace-eyebrow">内置可观测性</p>
          <h1>运行链路</h1>
          <p className="run-trace-id">Run ID：{record.run_id}</p>
        </div>
        <div className="run-trace-header__actions">
          <span
            className={`run-trace-badge run-trace-badge--${record.status}`}
            aria-label={`运行状态：${RUN_STATUS_LABELS[record.status]}`}
          >
            {RUN_STATUS_LABELS[record.status]}
          </span>
          {record.logfire_url && (
            <a
              href={record.logfire_url}
              target="_blank"
              rel="noopener noreferrer"
            >
              在 Logfire 中查看
              <ExternalLink size={15} aria-hidden="true" />
            </a>
          )}
        </div>
      </header>

      <section className="run-trace-summary" aria-label="运行概览">
        <dl>
          <div>
            <dt>模型</dt>
            <dd>{record.model_name}</dd>
          </div>
          <div>
            <dt>Requested Thinking</dt>
            <dd>{record.requested_thinking}</dd>
          </div>
          <div>
            <dt>Effective Thinking</dt>
            <dd>{record.effective_thinking ?? "未确认"}</dd>
          </div>
          <div>
            <dt>开始时间</dt>
            <dd>{formatStartedAt(record.started_at)}</dd>
          </div>
          <div>
            <dt>总耗时</dt>
            <dd>{formatDuration(record.duration_ms)}</dd>
          </div>
          <div>
            <dt>材料类型</dt>
            <dd>{record.intent?.document_type ?? "未识别"}</dd>
          </div>
        </dl>
      </section>

      <section className="run-trace-timeline" aria-labelledby="timeline-heading">
        <div className="run-trace-section-heading">
          <GitBranch size={20} aria-hidden="true" />
          <div>
            <p>执行时间线</p>
            <h2 id="timeline-heading">两次 Run 与 Python 阶段</h2>
          </div>
        </div>
        <div className="run-trace-timeline__grid">
          <RunStageCard
            title="Run 1 · 意图识别"
            subtitle="PydanticAI Run"
            snapshot={record.intent_stage}
            capabilities={view.intent.capabilities}
            requests={view.intent.requests}
          />
          <article className="run-trace-step run-trace-step--python">
            <header>
              <div>
                <p>确定性业务逻辑</p>
                <h2>Python Router</h2>
              </div>
              <span className={`run-trace-badge run-trace-badge--${routerState}`}>
                {ROUTER_STATE_LABELS[routerState]}
              </span>
            </header>
            <dl className="run-trace-step__meta">
              <div>
                <dt>Intent</dt>
                <dd>{record.intent?.document_type ?? "未识别"}</dd>
              </div>
              <div>
                <dt>Selected Skill</dt>
                <dd>{record.selected_skill_id ?? "未选择"}</dd>
              </div>
            </dl>
          </article>
          <RunStageCard
            title="Run 2 · 结构化提取"
            subtitle="PydanticAI Run"
            snapshot={record.extraction_stage}
            capabilities={view.extraction.capabilities}
            requests={view.extraction.requests}
          />
          <article className="run-trace-step run-trace-step--python">
            <header>
              <div>
                <p>确定性业务逻辑</p>
                <h2>Python validation</h2>
              </div>
              <span className={`run-trace-badge run-trace-badge--${record.validation?.status ?? "pending"}`}>
                {record.validation?.status === "passed"
                  ? "通过"
                  : record.validation?.status === "failed"
                    ? "失败"
                    : record.validation?.status === "partial"
                      ? "部分通过"
                      : "未执行"}
              </span>
            </header>
            <p className="run-trace-step__description">
              Python 规则校验独立于模型推理，结果见下方校验明细。
            </p>
          </article>
        </div>
      </section>

      <section className="run-trace-panel" aria-labelledby="usage-heading">
        <div className="run-trace-section-heading">
          <Sparkles size={20} aria-hidden="true" />
          <div>
            <p>资源用量</p>
            <h2 id="usage-heading">Usage 明细</h2>
          </div>
        </div>
        {view.mismatches.length > 0 && (
          <p
            className="run-trace-warning"
            role="alert"
            aria-label="Usage 合计警告"
          >
            阶段 Usage 合计与运行总计不一致：{view.mismatches.join("、")}
          </p>
        )}
        <div className="run-trace-table-scroll">
          <table>
            <caption>两个运行阶段与运行总计的 Usage 对比</caption>
            <thead>
              <tr>
                <th scope="col">阶段</th>
                {USAGE_COLUMNS.map(({ key, label }) => (
                  <th key={key} scope="col">{label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {usageRows.map((row) => (
                <tr key={row.label}>
                  <th scope="row">{row.label}</th>
                  {USAGE_COLUMNS.map(({ key }) => (
                    <td key={key}>{row.usage?.[key] ?? "—"}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="run-trace-panel" aria-labelledby="validation-heading">
        <div className="run-trace-section-heading">
          <ShieldCheck size={20} aria-hidden="true" />
          <div>
            <p>确定性检查</p>
            <h2 id="validation-heading">校验结果</h2>
          </div>
        </div>
        {record.validation ? (
          <div className="run-trace-table-scroll">
            <table>
              <caption>Python 校验规则及其结构化结果</caption>
              <thead>
                <tr>
                  <th scope="col">校验项</th>
                  <th scope="col">状态</th>
                  <th scope="col">Expected</th>
                  <th scope="col">Actual</th>
                  <th scope="col">Difference</th>
                  <th scope="col">Missing fields</th>
                </tr>
              </thead>
              <tbody>
                {record.validation.checks.map((check, index) => (
                  <tr key={`${check.name}-${index}`}>
                    <th scope="row">{check.name}</th>
                    <td>
                      <span className={`run-trace-check run-trace-check--${check.status}`}>
                        {VALIDATION_STATUS_LABELS[check.status]}
                      </span>
                    </td>
                    <td>{check.expected ?? "—"}</td>
                    <td>{check.actual ?? "—"}</td>
                    <td>{check.difference ?? "—"}</td>
                    <td>{check.missing_fields.join("、") || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="run-trace-empty">当前运行没有校验记录。</p>
        )}
      </section>

      {record.error && (
        <section className="run-trace-error" aria-label="运行错误">
          <h2>运行错误</h2>
          <dl>
            <div>
              <dt>失败阶段</dt>
              <dd>{record.error.stage ?? "run"}</dd>
            </div>
            <div>
              <dt>公开错误码</dt>
              <dd><code>{record.error.code}</code></dd>
            </div>
            <div>
              <dt>公开消息</dt>
              <dd>{record.error.message}</dd>
            </div>
          </dl>
        </section>
      )}
    </main>
  );
};
