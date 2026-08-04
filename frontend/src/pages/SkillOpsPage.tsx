import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  Braces,
  Bug,
  CirclePlus,
  FileCode2,
  LoaderCircle,
  RefreshCcw,
  Save,
  Settings2,
  Trash2,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import { Link } from "react-router-dom";
import remarkGfm from "remark-gfm";

import { ApiError } from "../api/http";
import { DecisionCard } from "../features/fetch-agent/components/DecisionCard";
import { ExecutionTimeline } from "../features/fetch-agent/components/ExecutionTimeline";
import { FormattedResultMessage } from "../features/fetch-agent/components/FormattedResultMessage";
import {
  consumeRunEvent,
  initialRunState,
  type FetchRunState,
} from "../features/fetch-agent/services/streamProtocol";
import type { SkillRole, ThinkingLevel } from "../features/fetch-agent/types";
import {
  createFetchSkill,
  deleteFetchSkill,
  fetchOpsSkill,
  fetchOpsSkillCatalog,
  openFetchDebugRun,
  restoreBuiltinSkill,
  saveFetchSkill,
} from "../features/skill-ops/services/skillOpsApi";
import type { OpsSkillCatalog, OpsSkillDetail } from "../features/skill-ops/types";
import "../styles/skill-ops.css";

type WorkspaceTab = "skill" | "debug";

interface SkillDraft {
  id: string;
  description: string;
  body: string;
  role: SkillRole;
  enabled: boolean;
  contentHash: string | null;
  builtin: boolean;
  creating: boolean;
}

const draftFromDetail = (detail: OpsSkillDetail): SkillDraft => ({
  id: detail.id,
  description: detail.description,
  body: detail.body,
  role: detail.role,
  enabled: detail.enabled,
  contentHash: detail.content_hash,
  builtin: detail.builtin,
  creating: false,
});

const errorMessage = (error: unknown): string =>
  error instanceof ApiError ? error.message : "操作失败，请稍后重试";

const resultContent = (state: FetchRunState): string | undefined => {
  return state.result;
};

export const SkillOpsPage = () => {
  const [catalog, setCatalog] = useState<OpsSkillCatalog | null>(null);
  const [selectedSkillId, setSelectedSkillId] = useState<string | null>(null);
  const [draft, setDraft] = useState<SkillDraft | null>(null);
  const [savedDraft, setSavedDraft] = useState<SkillDraft | null>(null);
  const [tab, setTab] = useState<WorkspaceTab>("skill");
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [debugMessage, setDebugMessage] = useState("");
  const [debugThinking, setDebugThinking] = useState<Extract<ThinkingLevel, "low" | "high">>("low");
  const [debugState, setDebugState] = useState<FetchRunState>(initialRunState);
  const [debugRunning, setDebugRunning] = useState(false);
  const debugController = useRef<AbortController | null>(null);

  const dirty = useMemo(
    () => draft !== null && JSON.stringify(draft) !== JSON.stringify(savedDraft),
    [draft, savedDraft],
  );

  useEffect(() => {
    const controller = new AbortController();
    void fetchOpsSkillCatalog(controller.signal)
      .then((nextCatalog) => {
        setCatalog(nextCatalog);
        setSelectedSkillId(nextCatalog.intent_skill_id);
        setError(null);
      })
      .catch((loadError) => {
        if (!controller.signal.aborted) {
          setError(errorMessage(loadError));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });
    return () => {
      controller.abort();
      debugController.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (!selectedSkillId) {
      return undefined;
    }
    const controller = new AbortController();
    setDetailLoading(true);
    void fetchOpsSkill(selectedSkillId, controller.signal)
      .then((detail) => {
        if (!controller.signal.aborted) {
          const nextDraft = draftFromDetail(detail);
          setDraft(nextDraft);
          setSavedDraft(nextDraft);
          setError(null);
        }
      })
      .catch((loadError) => {
        if (!controller.signal.aborted) {
          setError(errorMessage(loadError));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setDetailLoading(false);
        }
      });
    return () => controller.abort();
  }, [selectedSkillId]);

  const refreshCatalog = (detail: OpsSkillDetail) => {
    setCatalog((current) => current && ({
      ...current,
      items: current.items.some((item) => item.id === detail.id)
        ? current.items.map((item) => item.id === detail.id ? detail : item)
        : [...current.items, detail],
    }));
  };

  const save = async () => {
    if (!draft || !draft.id.trim() || !draft.description.trim() || !draft.body.trim()) {
      setError("Skill ID、描述和正文不能为空");
      return;
    }
    setSaving(true);
    setError(null);
    setFeedback(null);
    try {
      const saved = draft.creating
        ? await createFetchSkill({
            skill_id: draft.id,
            description: draft.description,
            body: draft.body,
            enabled: draft.enabled,
          })
        : await saveFetchSkill(draft.id, {
            description: draft.description,
            body: draft.body,
            enabled: draft.enabled,
            expected_hash: draft.contentHash ?? "",
          });
      const nextDraft = draftFromDetail(saved);
      setDraft(nextDraft);
      setSavedDraft(nextDraft);
      setSelectedSkillId(saved.id);
      refreshCatalog(saved);
      setFeedback("已保存，下一次请求使用新快照");
    } catch (saveError) {
      setError(errorMessage(saveError));
    } finally {
      setSaving(false);
    }
  };

  const startCreate = () => {
    setSelectedSkillId(null);
    setDraft({
      id: "",
      description: "",
      body: "# 新业务 Skill\n\n在这里编写完整业务处理规则。",
      role: "business",
      enabled: false,
      contentHash: null,
      builtin: false,
      creating: true,
    });
    setSavedDraft(null);
    setTab("skill");
    setFeedback(null);
    setError(null);
  };

  const remove = async () => {
    if (!draft?.contentHash || draft.creating || draft.role === "intent") {
      return;
    }
    if (!window.confirm(`确认删除 ${draft.id}？`)) {
      return;
    }
    setSaving(true);
    try {
      await deleteFetchSkill(draft.id, draft.contentHash);
      const items = catalog?.items.filter((item) => item.id !== draft.id) ?? [];
      setCatalog((current) => current && ({ ...current, items }));
      setSelectedSkillId(catalog?.intent_skill_id ?? items[0]?.id ?? null);
      setFeedback("Skill 已删除");
    } catch (deleteError) {
      setError(errorMessage(deleteError));
    } finally {
      setSaving(false);
    }
  };

  const restore = async () => {
    if (!draft?.contentHash || !draft.builtin || draft.creating) {
      return;
    }
    setSaving(true);
    try {
      const restored = await restoreBuiltinSkill(draft.id, draft.contentHash);
      const nextDraft = draftFromDetail(restored);
      setDraft(nextDraft);
      setSavedDraft(nextDraft);
      refreshCatalog(restored);
      setFeedback("已恢复内置版本");
    } catch (restoreError) {
      setError(errorMessage(restoreError));
    } finally {
      setSaving(false);
    }
  };

  const runDebug = async () => {
    if (!debugMessage.trim() || debugRunning) {
      return;
    }
    const controller = new AbortController();
    debugController.current = controller;
    setDebugState(initialRunState());
    setDebugRunning(true);
    setError(null);
    try {
      await openFetchDebugRun({
        message: debugMessage,
        thinking_level: debugThinking,
        skill_override: draft?.id.trim()
          ? {
              skill_id: draft.id,
              description: draft.description,
              body: draft.body,
              enabled: draft.enabled,
            }
          : null,
      }, (event) => setDebugState((current) => consumeRunEvent(current, event)), controller.signal);
    } catch (debugError) {
      if (!(debugError instanceof DOMException && debugError.name === "AbortError")) {
        setError(errorMessage(debugError));
      }
    } finally {
      if (debugController.current === controller) {
        debugController.current = null;
        setDebugRunning(false);
      }
    }
  };

  const items = catalog?.items ?? [];
  const debugContent = resultContent(debugState);

  return (
    <main className="skill-ops-page">
      <header className="skill-ops-header">
        <div>
          <Link to="/agents/fetch"><ArrowLeft size={17} />返回取数页</Link>
          <p>本机 / 受控内网配置工具</p>
          <h1>Skill 配置中心</h1>
          <span>保存后影响后续请求</span>
        </div>
        <div className="skill-ops-header__status"><Settings2 size={18} />动态 Skill 快照</div>
      </header>

      {loading ? (
        <section className="skill-ops-loading" role="status">
          <LoaderCircle className="skill-ops-spin" />正在加载 Skill 工作区
        </section>
      ) : (
        <div className="skill-ops-shell">
          <aside className="skill-ops-sidebar" aria-label="Skill 列表">
            <div className="skill-ops-sidebar__heading">
              <div><small>Fetch Agent</small><strong>{items.length} 个 Skill</strong></div>
              <button type="button" onClick={startCreate}><CirclePlus size={16} />新增 Skill</button>
            </div>
            <nav>
              {items.map((item) => (
                <button
                  type="button"
                  key={item.id}
                  className={selectedSkillId === item.id ? "is-active" : ""}
                  onClick={() => { setSelectedSkillId(item.id); setTab("skill"); }}
                >
                  <span>{item.role === "intent" ? <Braces size={16} /> : <FileCode2 size={16} />}</span>
                  <span><strong>{item.id}</strong><small>{item.description}</small></span>
                  <em>{item.enabled ? (item.role === "intent" ? "意图" : "启用") : "停用"}</em>
                </button>
              ))}
            </nav>
          </aside>

          <section className="skill-ops-workspace">
            <div className="skill-ops-tabs" role="tablist" aria-label="Skill 配置功能">
              <button type="button" role="tab" aria-selected={tab === "skill"} onClick={() => setTab("skill")}>Skill 配置</button>
              <button type="button" role="tab" aria-selected={tab === "debug"} onClick={() => setTab("debug")}>在线调试</button>
            </div>
            {error && <p className="skill-ops-feedback skill-ops-feedback--error" role="alert">{error}</p>}
            {feedback && <p className="skill-ops-feedback" role="status">{feedback}</p>}

            {tab === "skill" && (
              <div className="skill-editor">
                {detailLoading ? <p role="status">正在加载 Skill 正文</p> : draft ? (
                  <>
                    <header className="skill-editor__header">
                      <div><p>{draft.role === "intent" ? "意图 Skill" : "业务 Skill"}</p><h2>{draft.creating ? "新增业务 Skill" : draft.id}</h2>{dirty && <span>未保存</span>}</div>
                      <div>
                        {draft.builtin && !draft.creating && <button type="button" onClick={() => void restore()} disabled={saving}><RefreshCcw size={15} />恢复内置</button>}
                        <button type="button" className="skill-ops-danger" onClick={() => void remove()} disabled={saving || draft.role === "intent" || draft.creating}><Trash2 size={15} />删除</button>
                        <button type="button" className="skill-ops-primary" onClick={() => void save()} disabled={saving || !dirty}><Save size={15} />保存 Skill</button>
                      </div>
                    </header>
                    <div className="skill-editor__meta">
                      <label><span>稳定 ID</span><input aria-label="稳定 ID" value={draft.id} disabled={!draft.creating} onChange={(event) => setDraft((current) => current && ({ ...current, id: event.target.value }))} /></label>
                      <label><span>Skill 描述</span><input aria-label="Skill 描述" value={draft.description} onChange={(event) => setDraft((current) => current && ({ ...current, description: event.target.value }))} /></label>
                      <label><span>启用状态</span><select aria-label="启用状态" value={draft.enabled ? "enabled" : "disabled"} disabled={draft.role === "intent"} onChange={(event) => setDraft((current) => current && ({ ...current, enabled: event.target.value === "enabled" }))}><option value="enabled">启用</option><option value="disabled">停用</option></select></label>
                    </div>
                    <div className="skill-editor__body">
                      <label><span>Skill Markdown 正文</span><textarea aria-label="Skill Markdown 正文" value={draft.body} onChange={(event) => setDraft((current) => current && ({ ...current, body: event.target.value }))} /></label>
                      <section aria-label="Markdown 预览"><div className="skill-editor__preview-label">Markdown 预览</div><div className="skill-editor__preview"><ReactMarkdown remarkPlugins={[remarkGfm]}>{draft.body}</ReactMarkdown></div></section>
                    </div>
                  </>
                ) : <p>请选择一个 Skill</p>}
              </div>
            )}

            {tab === "debug" && (
              <div className="debug-workbench">
                <header><div><p>一次性快照</p><h2>在线调试</h2></div><span>使用当前未保存草稿</span></header>
                <div className="debug-workbench__input">
                  <label><span>调试输入</span><textarea aria-label="调试输入" value={debugMessage} onChange={(event) => setDebugMessage(event.target.value)} /></label>
                  <div className="debug-workbench__controls">
                    <div role="group" aria-label="调试思考深度"><button type="button" aria-pressed={debugThinking === "low"} onClick={() => setDebugThinking("low")}>普通思考</button><button type="button" aria-pressed={debugThinking === "high"} onClick={() => setDebugThinking("high")}>深度思考</button></div>
                    {debugRunning ? <button type="button" className="skill-ops-danger" onClick={() => debugController.current?.abort()}>停止调试</button> : <button type="button" className="skill-ops-primary" disabled={!debugMessage.trim()} onClick={() => void runDebug()}><Bug size={15} />开始调试</button>}
                  </div>
                </div>
                <div className="debug-workbench__result">
                  {debugState.decision && <DecisionCard decision={debugState.decision} defaultOpen />}
                  {debugState.process.length > 0 && <ExecutionTimeline process={debugState.process} status={debugState.status} metrics={debugState.metrics} error={debugState.error} />}
                  {debugContent && debugState.resultFormat && <section className="debug-output" aria-label="Run2 输出"><header><strong>Run2 输出</strong><span>{debugState.resultPartial ? "生成中" : "最终结果"}</span></header><FormattedResultMessage content={debugContent} format={debugState.resultFormat} partial={debugState.resultPartial} incomplete={debugState.previewIncomplete} /></section>}
                  {!debugState.decision && !debugContent && !debugRunning && <div className="debug-workbench__empty"><Bug size={22} /><p>等待调试运行</p></div>}
                </div>
              </div>
            )}
          </section>
        </div>
      )}
    </main>
  );
};
