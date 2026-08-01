import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, Bot, LockKeyhole, Sparkles, UserRound } from "lucide-react";

import { ChatComposer } from "../features/fetch-agent/components/ChatComposer";
import { ExecutionTimeline } from "../features/fetch-agent/components/ExecutionTimeline";
import { JsonInputPanel } from "../features/fetch-agent/components/JsonInputPanel";
import { ResultPanel } from "../features/fetch-agent/components/ResultPanel";
import { RunMetrics } from "../features/fetch-agent/components/RunMetrics";
import { SkillDrawer } from "../features/fetch-agent/components/SkillDrawer";
import { ThinkingSelector } from "../features/fetch-agent/components/ThinkingSelector";
import { useFetchRun } from "../features/fetch-agent/hooks/useFetchRun";
import { fetchHealthStatus } from "../features/fetch-agent/services/fetchAgentApi";
import type { HealthStatus, ThinkingLevel } from "../features/fetch-agent/types";
import "../styles/fetch-agent.css";

type HealthState =
  | { kind: "loading" }
  | { kind: "online"; health: HealthStatus }
  | { kind: "offline" };

const isAbortError = (error: unknown): boolean =>
  error instanceof DOMException && error.name === "AbortError";

const isValidDocumentJson = (value: string): boolean => {
  try {
    const parsed: unknown = JSON.parse(value);
    return typeof parsed === "object" && parsed !== null;
  } catch {
    return false;
  }
};

export const FetchAgentPage = () => {
  const [jsonInput, setJsonInput] = useState("[]");
  const [thinking, setThinking] = useState<ThinkingLevel>("medium");
  const [message, setMessage] = useState("");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [healthState, setHealthState] = useState<HealthState>({ kind: "loading" });
  const fetchRun = useFetchRun();

  useEffect(() => {
    const controller = new AbortController();
    const loadHealth = async () => {
      try {
        const health = await fetchHealthStatus(controller.signal);
        if (!controller.signal.aborted) {
          setHealthState({ kind: "online", health });
        }
      } catch (error) {
        if (!controller.signal.aborted && !isAbortError(error)) {
          setHealthState({ kind: "offline" });
        }
      }
    };
    void loadHealth();
    return () => controller.abort();
  }, []);

  const modelName = healthState.kind === "online" ? healthState.health.model : "模型信息待服务确认";
  const running = fetchRun.status === "running";
  const serviceReady =
    healthState.kind === "online" && healthState.health.model_configured;
  const canSend =
    serviceReady &&
    !running &&
    message.trim().length > 0 &&
    isValidDocumentJson(jsonInput);

  const sendMessage = () => {
    if (!canSend) {
      return;
    }
    const outgoing = message;
    setMessage("");
    void fetchRun.start({
      message: outgoing,
      documentText: jsonInput,
      thinkingLevel: thinking,
    }).then((accepted) => {
      if (!accepted) {
        setMessage((current) => current || outgoing);
      }
    });
  };

  return (
    <main className="fetch-agent-page">
      <header className="fetch-agent-header">
        <div>
          <Link className="fetch-agent-header__back" to="/">
            <ArrowLeft size={17} aria-hidden="true" />
            返回首页
          </Link>
          <p className="fetch-agent-header__eyebrow">结构化材料工作台</p>
          <h1>取数 Agent</h1>
        </div>
        <div className="fetch-agent-header__meta">
          <span className="fetch-agent-model" title="模型由服务配置，只读展示">
            <LockKeyhole size={15} aria-hidden="true" />
            <span>{modelName}</span>
          </span>
          <button className="fetch-agent-skill-button" type="button" onClick={() => setDrawerOpen(true)}>
            <Sparkles size={16} aria-hidden="true" />
            查看 Skill
          </button>
          {healthState.kind === "loading" && (
            <p className="fetch-agent-service fetch-agent-service--loading" role="status">
              <span aria-hidden="true" />服务连接中
            </p>
          )}
          {healthState.kind === "online" && healthState.health.model_configured && (
            <p className="fetch-agent-service fetch-agent-service--online" role="status">
              <span aria-hidden="true" />服务在线
            </p>
          )}
          {healthState.kind === "online" && !healthState.health.model_configured && (
            <p className="fetch-agent-service fetch-agent-service--warning" role="alert">
              <span aria-hidden="true" />服务在线，模型未配置
            </p>
          )}
          {healthState.kind === "offline" && (
            <p className="fetch-agent-service fetch-agent-service--offline" role="alert">
              <span aria-hidden="true" />服务离线
            </p>
          )}
        </div>
      </header>

      <div className="fetch-agent-layout">
        <aside className="fetch-agent-controls" aria-label="测试 JSON 与 Thinking 设置">
          <JsonInputPanel value={jsonInput} onChange={setJsonInput} disabled={running} />
          <ThinkingSelector value={thinking} onChange={setThinking} disabled={running} />
        </aside>

        <section className="fetch-agent-chat" aria-label="取数对话区">
          <div className="fetch-agent-chat__body">
            {fetchRun.messages.length === 0 && fetchRun.status === "idle" && (
              <div className="fetch-agent-chat__empty">
                <span aria-hidden="true"><Sparkles size={22} /></span>
                <h2>准备开始取数对话</h2>
                <p>输入业务问题后，系统会依次完成意图识别、Skill 加载、结构化提取和输出校验。</p>
              </div>
            )}

            {fetchRun.messages.length > 0 && (
              <div className="fetch-chat-history" aria-label="对话历史">
                {fetchRun.messages.map((chatMessage) => (
                  <article
                    key={chatMessage.id}
                    className={`fetch-chat-message fetch-chat-message--${chatMessage.role}`}
                  >
                    <span aria-hidden="true">
                      {chatMessage.role === "user" ? <UserRound size={16} /> : <Bot size={16} />}
                    </span>
                    <div>
                      <small>{chatMessage.role === "user" ? "你" : "取数 Agent"}</small>
                      <p>{chatMessage.content}</p>
                    </div>
                  </article>
                ))}
              </div>
            )}

            {fetchRun.status !== "idle" && (
              <ExecutionTimeline
                process={fetchRun.process}
                status={fetchRun.status}
                metrics={fetchRun.metrics}
                error={fetchRun.error}
              />
            )}

            {fetchRun.error && (
              <p className="fetch-run-feedback" role="alert">
                {fetchRun.error.message}
              </p>
            )}

            {fetchRun.result && (
              <ResultPanel
                result={fetchRun.result}
                resultIdentity={fetchRun.metrics.runId}
              />
            )}
            {(fetchRun.traceRunId || fetchRun.metrics.runId || fetchRun.metrics.usage) && (
              <RunMetrics
                traceRunId={fetchRun.traceRunId}
                model={fetchRun.model}
                requestedThinking={fetchRun.requestedThinking}
                effectiveThinking={fetchRun.effectiveThinking}
                metrics={fetchRun.metrics}
              />
            )}

            {!serviceReady && healthState.kind !== "loading" && (
              <p className="fetch-agent-readiness" role="status">
                {healthState.kind === "offline"
                  ? "当前无法连接取数服务，请稍后再试。"
                  : "当前模型尚未配置，配置完成后即可发起运行。"}
              </p>
            )}
          </div>
          <ChatComposer
            value={message}
            onChange={setMessage}
            onSend={sendMessage}
            onCancel={fetchRun.cancel}
            canSend={canSend}
            running={running}
          />
        </section>
      </div>

      <SkillDrawer open={drawerOpen} onClose={() => setDrawerOpen(false)} />
    </main>
  );
};
