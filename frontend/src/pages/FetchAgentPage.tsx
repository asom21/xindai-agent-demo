import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, LockKeyhole, Send, Sparkles } from "lucide-react";

import { JsonInputPanel } from "../features/fetch-agent/components/JsonInputPanel";
import { SkillDrawer } from "../features/fetch-agent/components/SkillDrawer";
import { ThinkingSelector } from "../features/fetch-agent/components/ThinkingSelector";
import { fetchHealthStatus } from "../features/fetch-agent/services/fetchAgentApi";
import type { HealthStatus, ThinkingLevel } from "../features/fetch-agent/types";
import "../styles/fetch-agent.css";

type HealthState =
  | { kind: "loading" }
  | { kind: "online"; health: HealthStatus }
  | { kind: "offline" };

const isAbortError = (error: unknown): boolean =>
  error instanceof DOMException && error.name === "AbortError";

export const FetchAgentPage = () => {
  const [jsonInput, setJsonInput] = useState("[]");
  const [thinking, setThinking] = useState<ThinkingLevel>("medium");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [healthState, setHealthState] = useState<HealthState>({ kind: "loading" });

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
          <JsonInputPanel value={jsonInput} onChange={setJsonInput} />
          <ThinkingSelector value={thinking} onChange={setThinking} />
        </aside>

        <section className="fetch-agent-chat" aria-label="取数对话区">
          <div className="fetch-agent-chat__empty">
            <span aria-hidden="true"><Sparkles size={22} /></span>
            <h2>准备开始取数对话</h2>
            <p>运行过程与结构化结果将在下一步接入。当前可先检查测试 JSON、Thinking 和只读 Skill。</p>
          </div>
          <div className="fetch-agent-composer" aria-label="消息输入容器">
            <textarea
              aria-label="消息输入（下一步接入）"
              placeholder="下一步接入消息发送"
              disabled
              rows={3}
            />
            <button type="button" disabled aria-label="发送（下一步接入）">
              <Send size={18} aria-hidden="true" />
              发送
            </button>
          </div>
        </section>
      </div>

      <SkillDrawer open={drawerOpen} onClose={() => setDrawerOpen(false)} />
    </main>
  );
};
