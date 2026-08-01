import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { RunProcessItem } from "../services/streamProtocol";
import { ExecutionTimeline } from "./ExecutionTimeline";

const process: RunProcessItem[] = [
  {
    eventId: "event-intent",
    type: "intent.completed",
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

describe("ExecutionTimeline", () => {
  it("opens while running, deduplicates event ids, and shows stable phases instead of raw reasoning", () => {
    render(
      <ExecutionTimeline
        process={[process[0], process[0], process[1]]}
        status="running"
        metrics={{ modelRequestCount: 2 }}
      />,
    );

    expect(screen.getByRole("button", { name: /正在处理/ })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getAllByTestId("execution-event")).toHaveLength(2);
    expect(screen.getByText("意图识别")).toBeInTheDocument();
    expect(screen.getByText("Skill 加载")).toBeInTheDocument();
    expect(screen.getByText("2 次模型请求")).toBeInTheDocument();
    expect(screen.queryByText(/provider raw reasoning|internal capability message/)).not.toBeInTheDocument();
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
  });

  it("stays expanded on failure and accessibly highlights the actual failed stage", () => {
    render(
      <ExecutionTimeline
        process={process}
        status="failed"
        metrics={{ modelRequestCount: 2 }}
        error={{ code: "validation_failed", message: "输出校验失败", stage: "validation" }}
      />,
    );

    expect(screen.getByRole("button", { name: /处理失败/ })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByLabelText("失败阶段：输出校验")).toHaveClass("execution-timeline__item--failed");
  });

  it("scrolls the appended failure item into view after a manually collapsed run fails", async () => {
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
      const summary = screen.getByRole("button", { name: /正在处理/ });
      await user.click(summary);
      expect(summary).toHaveAttribute("aria-expanded", "false");
      scrollIntoView.mockClear();

      view.rerender(
        <ExecutionTimeline
          process={process}
          status="failed"
          metrics={{ modelRequestCount: 2 }}
          error={{ code: "validation_failed", message: "输出校验失败", stage: "validation" }}
        />,
      );

      await waitFor(() => expect(summary).toHaveAttribute("aria-expanded", "true"));
      expect(scrollIntoView).toHaveBeenCalledWith({ block: "nearest" });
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
