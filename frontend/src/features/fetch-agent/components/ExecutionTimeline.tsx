import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, CircleCheck, CircleX, LoaderCircle } from "lucide-react";

import type {
  FetchConnectionStatus,
  FetchRunStatus,
} from "../hooks/useFetchRun";
import type { RunMetrics, RunProcessItem } from "../services/streamProtocol";
import type { PublicError, RunEventType, RunStageName } from "../types";

interface ExecutionTimelineProps {
  process: RunProcessItem[];
  status: FetchRunStatus;
  metrics: RunMetrics;
  error?: PublicError;
  connectionStatus?: FetchConnectionStatus;
}

const STAGE_LABELS: Record<RunStageName, string> = {
  run: "完成",
  intent: "意图识别",
  router: "Skill 加载",
  extraction: "结构化提取",
};

const phaseLabel = (item: RunProcessItem): string => {
  if (item.type === "direct_answer.completed") {
    return "直接回答";
  }
  if (item.type === "skill.selected" || item.type === "capability.loaded") {
    return "Skill 加载";
  }
  return STAGE_LABELS[item.stage];
};

const eventDescription = (type: RunEventType, label: string): string => {
  switch (type) {
    case "stage.started":
      return `${label}进行中`;
    case "intent.completed":
      return "意图识别完成";
    case "direct_answer.completed":
      return "已生成自然语言回复";
    case "skill.selected":
      return "业务 Skill 已选择";
    case "capability.loaded":
      return "业务能力已加载";
    case "model.request.completed":
      return "模型请求完成";
    case "stage.completed":
      return `${label}完成`;
    default:
      return label;
  }
};

const durationText = (durationMs: number | undefined): string =>
  `${((durationMs ?? 0) / 1000).toFixed(2)} 秒`;

const summaryText = (
  status: FetchRunStatus,
  metrics: RunMetrics,
  process: RunProcessItem[],
  connectionStatus: FetchConnectionStatus,
): string => {
  if (status === "success") {
    return `处理完成 · ${metrics.runCount ?? 0} 次 Run · ${durationText(metrics.durationMs)}`;
  }
  if (status === "failed") {
    return "处理失败 · 请检查失败阶段";
  }
  if (status === "cancelled") {
    return "处理已取消";
  }
  const currentStage = process.length > 0
    ? phaseLabel(process[process.length - 1])
    : "准备运行";
  const connectionText = connectionStatus === "healthy"
    ? "连接正常"
    : "正在确认运行状态";
  return `当前阶段：${currentStage} · 已运行 ${durationText(metrics.durationMs)} · ${connectionText}`;
};

export const ExecutionTimeline = ({
  process,
  status,
  metrics,
  error,
  connectionStatus = "healthy",
}: ExecutionTimelineProps) => {
  const [expanded, setExpanded] = useState(status === "running" || status === "failed");
  const previousStatus = useRef<FetchRunStatus>(status);
  const latestItem = useRef<HTMLLIElement>(null);
  const failedItem = useRef<HTMLLIElement>(null);
  const uniqueProcess = useMemo(() => {
    const seen = new Set<string>();
    return process.filter((item) => {
      if (seen.has(item.eventId)) {
        return false;
      }
      seen.add(item.eventId);
      return true;
    });
  }, [process]);
  const isDirectAnswer = uniqueProcess.some(
    (item) => item.type === "direct_answer.completed",
  );

  useEffect(() => {
    if (previousStatus.current === status) {
      return;
    }
    previousStatus.current = status;
    if (status === "running" || status === "failed") {
      setExpanded(true);
    } else if (status === "success") {
      setExpanded(false);
    }
  }, [status]);

  useEffect(() => {
    if (status === "running" && expanded) {
      latestItem.current?.scrollIntoView?.({ block: "nearest" });
    } else if (status === "failed" && expanded) {
      failedItem.current?.scrollIntoView?.({ block: "nearest" });
    }
  }, [expanded, status, uniqueProcess.length]);

  const failedStage = error?.stage ?? "run";
  const failedLabel = STAGE_LABELS[failedStage];

  return (
    <section className={`execution-timeline execution-timeline--${status}`} aria-label="执行过程">
      <div className="execution-timeline__header">
        <button
          type="button"
          aria-expanded={expanded}
          onClick={() => setExpanded((current) => !current)}
        >
          {status === "running" && <LoaderCircle className="execution-timeline__spinner" size={17} aria-hidden="true" />}
          {status === "success" && <CircleCheck size={17} aria-hidden="true" />}
          {(status === "failed" || status === "cancelled") && <CircleX size={17} aria-hidden="true" />}
          <span role="status" aria-live="polite" aria-atomic="true">
            {summaryText(status, metrics, uniqueProcess, connectionStatus)}
          </span>
          <ChevronDown className="execution-timeline__chevron" size={17} aria-hidden="true" />
        </button>
        <small>{metrics.modelRequestCount ?? 0} 次模型请求</small>
      </div>

      <div className="execution-timeline__content" hidden={!expanded}>
        <ol>
          {uniqueProcess.map((item, index) => {
            const label = phaseLabel(item);
            return (
              <li
                key={item.eventId}
                ref={index === uniqueProcess.length - 1 ? latestItem : undefined}
                data-testid="execution-event"
                className={`execution-timeline__item execution-timeline__item--${item.status}`}
              >
                <span className="execution-timeline__dot" aria-hidden="true" />
                <div>
                  <strong>{label}</strong>
                  <span>{eventDescription(item.type, label)}</span>
                </div>
              </li>
            );
          })}
          {status === "success" && (
            <li className="execution-timeline__item execution-timeline__item--completed">
              <span className="execution-timeline__dot" aria-hidden="true" />
              <div>
                <strong>完成</strong>
                <span>
                  {isDirectAnswer ? "处理完成" : "结构化结果已生成"}
                </span>
              </div>
            </li>
          )}
          {status === "failed" && (
            <li
              ref={failedItem}
              className="execution-timeline__item execution-timeline__item--failed"
              aria-label={`失败阶段：${failedLabel}`}
            >
              <span className="execution-timeline__dot" aria-hidden="true" />
              <div><strong>{failedLabel}</strong><span>该阶段执行失败</span></div>
            </li>
          )}
        </ol>
      </div>
    </section>
  );
};
