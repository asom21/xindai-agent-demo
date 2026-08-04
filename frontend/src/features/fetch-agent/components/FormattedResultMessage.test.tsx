import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { FormattedResultMessage } from "./FormattedResultMessage";

describe("FormattedResultMessage", () => {
  it("pretty prints JSON and copies the exact formatted result", async () => {
    const user = userEvent.setup();
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    });
    const content = JSON.stringify({ status: "success", data: { amount: 100 } });

    render(<FormattedResultMessage content={content} format="text" />);

    const code = screen.getByText(/"amount": 100/);
    expect(code.textContent).toContain('\n  "data": {');
    await user.click(screen.getByRole("button", { name: "复制 JSON" }));
    expect(writeText).toHaveBeenCalledWith(
      JSON.stringify({ status: "success", data: { amount: 100 } }, null, 2),
    );
  });

  it("keeps malformed JSON-like text as a successful raw message", () => {
    render(<FormattedResultMessage content={'{"status":'} format="text" />);

    expect(screen.queryByText("JSON 结果")).not.toBeInTheDocument();
    expect(screen.getByText('{"status":')).toBeInTheDocument();
  });

  it("renders GFM Markdown without enabling raw HTML", () => {
    const { container } = render(
      <FormattedResultMessage
        content={"## 流水结果\n\n| 日期 | 金额 |\n| --- | ---: |\n| 2026-08-01 | 100 |\n\n<script>alert(1)</script>"}
        format="text"
      />,
    );

    expect(screen.getByRole("heading", { name: "流水结果" })).toBeInTheDocument();
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(container.querySelector("script")).toBeNull();
  });

  it("collapses a long text result and can reveal the full content", async () => {
    const user = userEvent.setup();
    const content = Array.from({ length: 12 }, (_, index) => `第 ${index + 1} 行`).join("\n");

    render(<FormattedResultMessage content={content} format="text" />);

    const region = screen.getByTestId("formatted-result-content");
    expect(region).toHaveClass("formatted-result-message__content--collapsed");
    await user.click(screen.getByRole("button", { name: "展开完整结果" }));
    expect(region).not.toHaveClass("formatted-result-message__content--collapsed");
    expect(screen.getByRole("button", { name: "收起结果" })).toBeInTheDocument();
  });

  it("shows a truncation warning inside the final Agent message", () => {
    render(
      <FormattedResultMessage
        content="模型原始字符串"
        format="text"
        warnings={[{
          code: "model_output_truncated",
          message: "模型输出达到长度上限，结果可能不完整",
          stage: "extraction",
        }]}
      />,
    );

    expect(screen.getByRole("alert")).toHaveTextContent(
      "模型输出达到长度上限，结果可能不完整",
    );
  });
});
