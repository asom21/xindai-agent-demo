import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { RunMetrics } from "./RunMetrics";

describe("RunMetrics", () => {
  it("shows the summary while details are collapsed, then expands by native button keyboard activation", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <RunMetrics
          traceRunId="11111111-1111-4111-8111-111111111111"
          model="deepseek-v4-flash"
          requestedThinking="low"
          effectiveThinking="low"
          metrics={{
            runId: "11111111-1111-4111-8111-111111111111",
            runCount: 2,
            modelRequestCount: 3,
            durationMs: 1530,
            usage: {
              requests: 3,
              tool_calls: 1,
              input_tokens: 120,
              output_tokens: 30,
              cache_read_tokens: 10,
              cache_write_tokens: 4,
              total_tokens: 150,
            },
          }}
        />
      </MemoryRouter>,
    );

    const toggle = screen.getByRole("button", { name: "展开运行详情" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByText("模型请求数")).toBeInTheDocument();
    expect(screen.getByText("总 Token")).toBeInTheDocument();
    expect(screen.getByText("耗时")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "查看链路" })).toBeInTheDocument();
    expect(screen.queryByText("Requested / Effective Thinking")).not.toBeInTheDocument();
    expect(screen.queryByText("run_id")).not.toBeInTheDocument();

    toggle.focus();
    await user.keyboard("{Enter}");

    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Requested / Effective Thinking")).toBeInTheDocument();
    expect(screen.getByText("run_id")).toBeInTheDocument();
    expect(screen.getByText("缓存 Token")).toBeInTheDocument();
  });
});


