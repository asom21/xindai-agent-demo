import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowLeft,
  Bot,
  ChevronRight,
  FileText,
  LockKeyhole,
  Sparkles,
  UserRound,
} from "lucide-react";

import { ChatComposer } from "../features/fetch-agent/components/ChatComposer";
import { CollapsibleMessage } from "../features/fetch-agent/components/CollapsibleMessage";
import { ExecutionTimeline } from "../features/fetch-agent/components/ExecutionTimeline";
import { FormattedResultMessage } from "../features/fetch-agent/components/FormattedResultMessage";
import { RunMetrics } from "../features/fetch-agent/components/RunMetrics";
import { SkillDrawer } from "../features/fetch-agent/components/SkillDrawer";
import {
  TestCaseDialog,
  type TestCaseDraft,
} from "../features/fetch-agent/components/TestCaseDialog";
import { ThinkingSelector } from "../features/fetch-agent/components/ThinkingSelector";
import { useFetchRun } from "../features/fetch-agent/hooks/useFetchRun";
import {
  fetchHealthStatus,
  fetchTestCase,
  fetchTestCaseCatalog,
} from "../features/fetch-agent/services/fetchAgentApi";
import type {
  FetchTestCaseMetadata,
  HealthStatus,
} from "../features/fetch-agent/types";
import { countCodePoints } from "../features/fetch-agent/utils/text";
import "../styles/fetch-agent.css";

type HealthState =
  | { kind: "loading" }
  | { kind: "online"; health: HealthStatus }
  | { kind: "offline" };

type VisibleThinkingLevel = "low" | "high";

const CUSTOM_DRAFT: TestCaseDraft = {
  caseId: null,
  name: "自定义输入",
  text: "",
  originalText: null,
};

const isAbortError = (error: unknown): boolean =>
  error instanceof DOMException && error.name === "AbortError";

export const FetchAgentPage = () => {
  const [testCases, setTestCases] = useState<FetchTestCaseMetadata[]>([]);
  const [caseDraft, setCaseDraft] = useState<TestCaseDraft>(CUSTOM_DRAFT);
  const [caseDialogOpen, setCaseDialogOpen] = useState(false);
  const [caseCatalogError, setCaseCatalogError] = useState<string | undefined>();
  const [caseBodyError, setCaseBodyError] = useState<string | undefined>();
  const [caseLoading, setCaseLoading] = useState(true);
  const [thinking, setThinking] = useState<VisibleThinkingLevel>("low");
  const [message, setMessage] = useState("");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [healthState, setHealthState] = useState<HealthState>({ kind: "loading" });
  const fetchRun = useFetchRun(
    healthState.kind === "online" ? healthState.health.streaming : undefined,
  );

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

  useEffect(() => {
    const controller = new AbortController();
    const loadInitialCase = async () => {
      setCaseLoading(true);
      try {
        const catalog = await fetchTestCaseCatalog(controller.signal);
        if (controller.signal.aborted) {
          return;
        }
        setTestCases(catalog.items);
        setCaseCatalogError(undefined);
        const first = catalog.items[0];
        if (!first) {
          setCaseDraft(CUSTOM_DRAFT);
          return;
        }
        try {
          const body = await fetchTestCase(first.id, controller.signal);
          if (!controller.signal.aborted) {
            setCaseBodyError(undefined);
            setCaseDraft({
              caseId: body.id,
              name: body.name,
              text: body.content,
              originalText: body.content,
            });
          }
        } catch (error) {
          if (!controller.signal.aborted && !isAbortError(error)) {
            setCaseBodyError("默认案例正文加载失败，可选择其他案例或使用自定义输入。");
            setCaseDraft(CUSTOM_DRAFT);
          }
        }
      } catch (error) {
        if (!controller.signal.aborted && !isAbortError(error)) {
          setTestCases([]);
          setCaseCatalogError("测试案例目录加载失败，请使用自定义输入。");
          setCaseBodyError(undefined);
          setCaseDraft(CUSTOM_DRAFT);
        }
      } finally {
        if (!controller.signal.aborted) {
          setCaseLoading(false);
        }
      }
    };
    void loadInitialCase();
    return () => controller.abort();
  }, []);

  const modelName = healthState.kind === "online"
    ? healthState.health.model
    : "模型信息待服务确认";
  const running = fetchRun.status === "running";
  const serviceReady =
    healthState.kind === "online" && healthState.health.model_configured;
  const canSend =
    serviceReady &&
    !running &&
    message.trim().length > 0;
  const caseModified =
    caseDraft.caseId !== null &&
    caseDraft.originalText !== null &&
    caseDraft.text !== caseDraft.originalText;
  const previewContent = fetchRun.result === undefined
    ? undefined
    : typeof fetchRun.result === "string"
      ? fetchRun.result
      : JSON.stringify(fetchRun.result, null, 2);

  const sendMessage = () => {
    if (!canSend) {
      return;
    }
    const outgoing = message;
    setMessage("");
    void fetchRun.start({
      message: outgoing,
      documentText: caseDraft.text.trim().length > 0 ? caseDraft.text : null,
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
        <section className="fetch-agent-chat" aria-label="取数对话区">
          <div className="fetch-agent-chat__toolbar">
            <button
              type="button"
              className="fetch-agent-case-entry"
              disabled={running || caseLoading}
              onClick={() => setCaseDialogOpen(true)}
            >
              <span className="fetch-agent-case-entry__icon" aria-hidden="true">
                <FileText size={18} />
              </span>
              <span className="fetch-agent-case-entry__body">
                <small>测试案例</small>
                <strong>{caseLoading ? "正在加载测试案例" : caseDraft.name}</strong>
                <span>
                  {countCodePoints(caseDraft.text)} 个字符
                  {caseModified && <em>已修改</em>}
                </span>
              </span>
              <ChevronRight size={18} aria-hidden="true" />
            </button>
            <ThinkingSelector value={thinking} onChange={setThinking} disabled={running} />
          </div>

          <div className="fetch-agent-chat__body">
            {fetchRun.messages.length === 0 && fetchRun.status === "idle" && (
              <div className="fetch-agent-chat__empty">
                <span aria-hidden="true"><Sparkles size={22} /></span>
                <h2>准备开始取数对话</h2>
                <p>
                  输入问题即可开始；需要取数时可选择测试案例，系统会先判断是直接回答还是加载 Skill
                  生成 Skill 约定的 JSON、Markdown 或文本结果。
                </p>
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
                      {chatMessage.role === "assistant" && chatMessage.format ? (
                        <FormattedResultMessage
                          content={chatMessage.content}
                          format={chatMessage.format}
                        />
                      ) : (
                        <CollapsibleMessage content={chatMessage.content} />
                      )}
                    </div>
                  </article>
                ))}
                {previewContent !== undefined && fetchRun.resultFormat && (
                  <article className="fetch-chat-message fetch-chat-message--assistant fetch-chat-message--preview">
                    <span aria-hidden="true"><Bot size={16} /></span>
                    <div>
                      <small>取数 Agent</small>
                      <FormattedResultMessage
                        content={previewContent}
                        format={fetchRun.resultFormat}
                        partial={fetchRun.resultPartial}
                        incomplete={fetchRun.previewIncomplete}
                      />
                    </div>
                  </article>
                )}
              </div>
            )}

            {fetchRun.hasEvents && (
              <ExecutionTimeline
                process={fetchRun.process}
                status={fetchRun.status}
                metrics={fetchRun.metrics}
                error={fetchRun.error}
                connectionStatus={fetchRun.connectionStatus}
              />
            )}

            {fetchRun.error && (
              <p className="fetch-run-feedback" role="alert">
                {fetchRun.error.message}
              </p>
            )}

            {fetchRun.hasEvents &&
              (fetchRun.traceRunId || fetchRun.metrics.runId || fetchRun.metrics.usage) && (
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

      <TestCaseDialog
        open={caseDialogOpen}
        running={running}
        items={testCases}
        current={caseDraft}
        catalogError={caseCatalogError ?? caseBodyError}
        onCancel={() => setCaseDialogOpen(false)}
        onCaseLoaded={() => setCaseBodyError(undefined)}
        onUse={(draft) => {
          setCaseDraft(draft);
          setCaseBodyError(undefined);
          setCaseDialogOpen(false);
        }}
      />
      <SkillDrawer open={drawerOpen} onClose={() => setDrawerOpen(false)} />
    </main>
  );
};
