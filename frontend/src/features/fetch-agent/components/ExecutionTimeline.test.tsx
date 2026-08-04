import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import {
  consumeRunEvent,
  initialRunState,
  type RunProcessItem,
} from "../services/streamProtocol";
import type { RunEvent } from "../types";
import { ExecutionTimeline } from "./ExecutionTimeline";

const process: RunProcessItem[] = [
  {
    eventId: "event-intent",
    type: "decision.completed",
    stage: "intent",
    status: "completed",
    message: "provider raw reasoning must not appear",
    timestamp: "2026-08-01T08:00:00Z",
  },
  {
    eventId: "event-skill",
    type: "capability.loaded",
    stage: "extraction",
    status: "completed",
    message: "internal capability message",
    timestamp: "2026-08-01T08:00:01Z",
  },
];

const runEvent = (
  eventId: string,
  eventType: RunEvent["event_type"],
  overrides: Partial<RunEvent>,
): RunEvent => ({
  event_id: eventId,
  run_id: "11111111-1111-4111-8111-111111111111",
  timestamp: "2026-08-01T08:00:00Z",
  event_type: eventType,
  stage: "run",
  status: "running",
  message: "安全的公共事件",
  ...overrides,
});
describe("ExecutionTimeline", () => {
  it("shows intent immediately and describes an unfinished model request without a zero count", () => {
    render(
      <ExecutionTimeline
        process={[]}
        status="running"
        metrics={{}}
      />,
    );

    expect(screen.getByRole("button", {
      name: /当前阶段：意图识别/,
    })).toBeInTheDocument();
    expect(screen.getByText("模型请求进行中")).toBeInTheDocument();
    expect(screen.queryByText("0 次模型请求")).not.toBeInTheDocument();
  });

  it("shows partial request progress and keeps the trace entry in the process header", () => {
    render(
      <MemoryRouter>
        <ExecutionTimeline
          process={process}
          status="running"
          metrics={{ modelRequestCount: 1 }}
          traceRunId="11111111-1111-4111-8111-111111111111"
        />
      </MemoryRouter>,
    );

    expect(screen.getByText("已完成 1 次 · 请求进行中")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "查看链路" })).toHaveAttribute(
      "href",
      "/runs/11111111-1111-4111-8111-111111111111",
    );
    expect(screen.getByRole("region", { name: "执行过程" })).toContainElement(
      screen.getByRole("link", { name: "查看链路" }),
    );
  });

  it("opens while running, deduplicates event ids, and shows stable phases instead of raw reasoning", () => {
    render(
      <ExecutionTimeline
        process={[process[0], process[0], process[1]]}
        status="running"
        metrics={{ modelRequestCount: 2, durationMs: 3_200 }}
        connectionStatus="healthy"
      />,
    );

    expect(screen.getByRole("button", { name: /当前阶段/ })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getAllByTestId("execution-event")).toHaveLength(2);
    expect(screen.getByText("意图识别")).toBeInTheDocument();
    expect(screen.getByText("Skill 加载")).toBeInTheDocument();
    expect(screen.getByText("已完成 2 次 · 请求进行中")).toBeInTheDocument();
    expect(screen.getByRole("button", {
      name: "当前阶段：Skill 加载 · 已运行 3.20 秒 · 连接正常",
    })).toBeInTheDocument();
    expect(screen.queryByText(/provider raw reasoning|internal capability message/)).not.toBeInTheDocument();
  });

  it("shows that the client is confirming the authoritative run state after stream inactivity", () => {
    render(
      <ExecutionTimeline
        process={process}
        status="running"
        metrics={{ modelRequestCount: 2, durationMs: 20_000 }}
        connectionStatus="checking"
      />,
    );

    expect(screen.getByRole("button", {
      name: "当前阶段：Skill 加载 · 已运行 20.00 秒 · 正在确认运行状态",
    })).toBeInTheDocument();
  });

  it("auto-collapses on completion with the required summary and preserves a manual reopen", async () => {
    const user = userEvent.setup();
    const view = render(
      <ExecutionTimeline
        process={process}
        status="running"
        metrics={{ modelRequestCount: 3 }}
      />,
    );

    view.rerender(
      <ExecutionTimeline
        process={process}
        status="success"
        metrics={{ modelRequestCount: 3, runCount: 2, durationMs: 1530 }}
      />,
    );
    const summary = screen.getByRole("button", { name: "处理完成 · 2 次 Run · 1.53 秒" });
    expect(summary).toHaveAttribute("aria-expanded", "false");

    await user.click(summary);
    expect(summary).toHaveAttribute("aria-expanded", "true");
    view.rerender(
      <ExecutionTimeline
        process={[...process, process[1]]}
        status="success"
        metrics={{ modelRequestCount: 3, runCount: 2, durationMs: 1530 }}
      />,
    );
    expect(summary).toHaveAttribute("aria-expanded", "true");
    expect(screen.getAllByTestId("execution-event")).toHaveLength(2);
    expect(screen.getByText("业务结果已生成")).toBeInTheDocument();
  });

  it("shows other classification continuing through Run2", () => {
    const started = runEvent(
      "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
      "run.started",
      {
        data: {
          model: "deepseek-v4-flash",
          requested_thinking: "low",
        },
      },
    );
    const decisionCompleted = runEvent(
      "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
      "decision.completed",
      {
        stage: "intent",
        status: "completed",
        message: "意图识别完成",
        data: {
          decision: {
            decision: "route",
            intent: { document_type: "other", tag: "" },
          },
        },
      },
    );
    const extractionStarted = runEvent(
      "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
      "stage.started",
      {
        stage: "extraction",
        status: "running",
        message: "开始匹配业务 Skill",
      },
    );
    const runCompleted = runEvent(
      "dddddddd-dddd-4ddd-8ddd-dddddddddddd",
      "run.completed",
      {
        status: "completed",
        data: {
          conversation_id: "22222222-2222-4222-8222-222222222222",
          model: "deepseek-v4-flash",
          requested_thinking: "low",
          model_request_count: 2,
          run_count: 2,
          duration_ms: 800,
          result_format: "text",
          result: "已识别但暂不支持 other。",
        },
      },
    );
    const state = [started, decisionCompleted, extractionStarted, runCompleted].reduce(
      consumeRunEvent,
      initialRunState(),
    );

    render(
      <ExecutionTimeline
        process={state.process}
        status={state.status}
        metrics={state.metrics}
      />,
    );

    expect(screen.getByText("意图识别完成")).toBeInTheDocument();
    expect(screen.getByText("结构化提取进行中")).toBeInTheDocument();
    expect(screen.getByText("业务结果已生成")).toBeInTheDocument();
    expect(screen.queryByText("Skill 加载")).not.toBeInTheDocument();
    expect(screen.queryByText("直接回答")).not.toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveAttribute("aria-live", "polite");
  });

  it("stays expanded on failure and accessibly highlights the actual failed stage", () => {
    render(
      <ExecutionTimeline
        process={process}
        status="failed"
        metrics={{ modelRequestCount: 2 }}
        error={{ code: "extraction_run_failed", message: "输出生成失败", stage: "extraction" }}
      />,
    );

    expect(screen.getByRole("button", { name: /处理失败/ })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByLabelText("失败阶段：结构化提取")).toHaveClass("execution-timeline__item--failed");
    expect(screen.getByLabelText("失败阶段：结构化提取")).toHaveTextContent("输出生成失败");
    expect(screen.getByText("2 次模型请求")).toBeInTheDocument();
  });

  it("scrolls only the internal process list after a manually collapsed run fails", async () => {
    const user = userEvent.setup();
    const scrollIntoView = vi.fn();
    const originalScrollIntoView = Element.prototype.scrollIntoView;
    Object.defineProperty(Element.prototype, "scrollIntoView", {
      configurable: true,
      value: scrollIntoView,
    });
    try {
      const view = render(
        <ExecutionTimeline
          process={process}
          status="running"
          metrics={{ modelRequestCount: 2 }}
        />,
      );
      const summary = screen.getByRole("button", { name: /当前阶段/ });
      const timelineContent = view.container.querySelector<HTMLElement>(
        ".execution-timeline__content",
      );
      expect(timelineContent).not.toBeNull();
      Object.defineProperty(timelineContent!, "scrollHeight", {
        configurable: true,
        value: 640,
      });
      await user.click(summary);
      expect(summary).toHaveAttribute("aria-expanded", "false");
      scrollIntoView.mockClear();

      view.rerender(
        <ExecutionTimeline
          process={process}
          status="failed"
          metrics={{ modelRequestCount: 2 }}
          error={{ code: "extraction_run_failed", message: "输出生成失败", stage: "extraction" }}
        />,
      );

      await waitFor(() => expect(summary).toHaveAttribute("aria-expanded", "true"));
      await waitFor(() => expect(timelineContent?.scrollTop).toBe(640));
      expect(scrollIntoView).not.toHaveBeenCalled();
    } finally {
      if (originalScrollIntoView) {
        Object.defineProperty(Element.prototype, "scrollIntoView", {
          configurable: true,
          value: originalScrollIntoView,
        });
      } else {
        delete (Element.prototype as { scrollIntoView?: Element["scrollIntoView"] }).scrollIntoView;
      }
    }
  });
});
