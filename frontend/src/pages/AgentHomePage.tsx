import { useEffect, useState, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "framer-motion";
import { ChartNoAxesCombined, DatabaseZap, FileText } from "lucide-react";

import { API_BASE_URL, apiErrorFromResponse } from "../api/http";
import type {
  AgentCatalogResponse,
  AgentDescriptor,
  AgentId,
  AgentStatus,
} from "../features/fetch-agent/types";
import "../styles/agent-home.css";

const FETCH_ROUTE = "/agents/fetch";
const AGENT_IDS: AgentId[] = ["fetch", "analysis", "report"];
const AGENT_STATUSES: AgentStatus[] = ["available", "coming_soon"];
const CATALOG_KEYS = new Set(["model", "items"]);
const DESCRIPTOR_KEYS = new Set(["id", "name", "status", "route"]);
const EXPECTED_AGENT_NAMES: Record<AgentId, string> = {
  fetch: "取数 Agent",
  analysis: "分析 Agent",
  report: "报告 Agent",
};
const AGENT_HOME_STYLE = {
  "--agent-service-background": "#fafcfd",
  "--agent-status-loading": "#744400",
  "--agent-status-online": "#08643f",
  "--agent-status-offline": "#a8293a",
  "--agent-badge-available-text": "#075d39",
  "--agent-badge-available-background": "#e3f2e9",
} as CSSProperties;

const AGENT_PRODUCTS = [
  {
    id: "fetch",
    name: "取数 Agent",
    label: "材料结构化",
    description:
      "识别企业财务报表、交易流水与经营材料，输出可核验的结构化数据。",
    icon: DatabaseZap,
  },
  {
    id: "analysis",
    name: "分析 Agent",
    label: "风险研判",
    description:
      "围绕已提供的信贷材料开展独立分析，形成清晰、可追溯的研判依据。",
    icon: ChartNoAxesCombined,
  },
  {
    id: "report",
    name: "报告 Agent",
    label: "专业表达",
    description:
      "根据明确输入生成专业信贷报告，帮助业务人员高效整理关键结论。",
    icon: FileText,
  },
] as const;

type CatalogState =
  | { kind: "loading" }
  | { kind: "ready"; fetchAvailable: boolean }
  | { kind: "offline" };

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const hasOnlyKeys = (
  value: Record<string, unknown>,
  allowedKeys: ReadonlySet<string>,
): boolean => Object.keys(value).every((key) => allowedKeys.has(key));

const isBoundedString = (
  value: unknown,
  minLength: number,
  maxLength: number,
): value is string => {
  if (typeof value !== "string") {
    return false;
  }
  const codePointLength = Array.from(value).length;
  return (
    value.trim().length >= minLength &&
    codePointLength >= minLength &&
    codePointLength <= maxLength
  );
};

const isAgentId = (value: unknown): value is AgentId =>
  typeof value === "string" && AGENT_IDS.includes(value as AgentId);

const isAgentStatus = (value: unknown): value is AgentStatus =>
  typeof value === "string" &&
  AGENT_STATUSES.includes(value as AgentStatus);

const isDescriptor = (value: unknown): value is AgentDescriptor =>
  isRecord(value) &&
  hasOnlyKeys(value, DESCRIPTOR_KEYS) &&
  isAgentId(value.id) &&
  isBoundedString(value.name, 1, 100) &&
  isAgentStatus(value.status) &&
  (typeof value.route === "string" || value.route === null);

const parseCatalog = (value: unknown): AgentCatalogResponse | null => {
  if (
    !isRecord(value) ||
    !hasOnlyKeys(value, CATALOG_KEYS) ||
    !isBoundedString(value.model, 1, 200) ||
    !Array.isArray(value.items) ||
    value.items.length !== AGENT_IDS.length ||
    !value.items.every(isDescriptor)
  ) {
    return null;
  }

  const items = value.items;
  const byId = new Map(items.map((item) => [item.id, item]));
  if (byId.size !== AGENT_IDS.length || AGENT_IDS.some((id) => !byId.has(id))) {
    return null;
  }

  const fetchAgent = byId.get("fetch");
  const analysisAgent = byId.get("analysis");
  const reportAgent = byId.get("report");
  if (
    !fetchAgent ||
    !analysisAgent ||
    !reportAgent ||
    fetchAgent.name !== EXPECTED_AGENT_NAMES.fetch ||
    analysisAgent.name !== EXPECTED_AGENT_NAMES.analysis ||
    reportAgent.name !== EXPECTED_AGENT_NAMES.report ||
    (fetchAgent.status === "available"
      ? fetchAgent.route !== FETCH_ROUTE
      : fetchAgent.route !== null) ||
    analysisAgent.status !== "coming_soon" ||
    analysisAgent.route !== null ||
    reportAgent.status !== "coming_soon" ||
    reportAgent.route !== null
  ) {
    return null;
  }

  return { model: value.model, items };
};

const isAbortError = (error: unknown): boolean =>
  (error instanceof DOMException && error.name === "AbortError") ||
  (isRecord(error) && error.name === "AbortError");

const fetchIsAvailable = (catalog: AgentCatalogResponse): boolean => {
  const fetchAgent = catalog.items.find((item) => item.id === "fetch");
  return fetchAgent?.status === "available" && fetchAgent.route === FETCH_ROUTE;
};

export const AgentHomePage = () => {
  const [catalogState, setCatalogState] = useState<CatalogState>({
    kind: "loading",
  });
  const prefersReducedMotion = useReducedMotion();

  useEffect(() => {
    const controller = new AbortController();

    const loadCatalog = async () => {
      try {
        const response = await fetch(`${API_BASE_URL}/agents`, {
          signal: controller.signal,
        });
        if (!response.ok) {
          throw await apiErrorFromResponse(response);
        }

        const catalog = parseCatalog(await response.json());
        if (!catalog) {
          throw new Error("Invalid agent catalog");
        }

        if (!controller.signal.aborted) {
          setCatalogState({
            kind: "ready",
            fetchAvailable: fetchIsAvailable(catalog),
          });
        }
      } catch (error) {
        if (!controller.signal.aborted && !isAbortError(error)) {
          setCatalogState({ kind: "offline" });
        }
      }
    };

    void loadCatalog();
    return () => controller.abort();
  }, []);

  const fetchAvailable =
    catalogState.kind === "ready" && catalogState.fetchAvailable;

  return (
    <main className="agent-home" style={AGENT_HOME_STYLE}>
      <section className="agent-home__intro" aria-labelledby="agent-home-title">
        <p className="agent-home__eyebrow">信贷智能工作台</p>
        <h1 id="agent-home-title">选择一个独立 Agent 开始工作</h1>
        <p className="agent-home__summary">
          三个 Agent 分别服务于不同任务，可按当前工作需要直接选择，不组成自动流水线。
        </p>
        {catalogState.kind === "loading" && (
          <p className="agent-home__service agent-home__service--loading" role="status">
            <span aria-hidden="true" />
            正在连接 Agent 服务…
          </p>
        )}
        {catalogState.kind === "ready" && (
          <p className="agent-home__service agent-home__service--online" role="status">
            <span aria-hidden="true" />
            Agent 服务已连接
          </p>
        )}
        {catalogState.kind === "offline" && (
          <p className="agent-home__service agent-home__service--offline" role="alert">
            <span aria-hidden="true" />
            Agent 服务暂时离线，请稍后重试
          </p>
        )}
      </section>

      <section className="agent-home__grid" aria-label="独立 Agent 列表">
        {AGENT_PRODUCTS.map((product) => {
          const Icon = product.icon;
          const isFetch = product.id === "fetch";
          const badge = isFetch
            ? catalogState.kind === "loading"
              ? "连接中"
              : fetchAvailable
                ? "服务可用"
                : catalogState.kind === "offline"
                  ? "服务离线"
                  : "暂不可用"
            : "即将支持";

          return (
            <motion.article
              className={`agent-card${isFetch ? " agent-card--primary" : ""}`}
              key={product.id}
              whileHover={
                isFetch && fetchAvailable && !prefersReducedMotion
                  ? { y: -4 }
                  : undefined
              }
              transition={{ duration: 0.18, ease: "easeOut" }}
            >
              <div className="agent-card__topline">
                <span className="agent-card__icon" aria-hidden="true">
                  <Icon size={23} strokeWidth={1.8} />
                </span>
                <span
                  className={`agent-card__badge${
                    fetchAvailable && isFetch ? " agent-card__badge--available" : ""
                  }`}
                >
                  {badge}
                </span>
              </div>
              <p className="agent-card__label">{product.label}</p>
              <h2>{product.name}</h2>
              <p className="agent-card__description">{product.description}</p>
              {isFetch && fetchAvailable && (
                <Link className="agent-card__link" to={FETCH_ROUTE}>
                  进入取数 Agent
                  <span aria-hidden="true">→</span>
                </Link>
              )}
            </motion.article>
          );
        })}
      </section>
    </main>
  );
};
