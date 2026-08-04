import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { CollapsibleMessage } from "./CollapsibleMessage";

describe("CollapsibleMessage", () => {
  it("leaves short messages expanded without a toggle", () => {
    render(<CollapsibleMessage content="简短消息📄" />);

    expect(screen.getByText("简短消息📄")).not.toHaveClass("fetch-chat-message__text--clamped");
    expect(screen.getByText("5 个字符")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "展开" })).not.toBeInTheDocument();
  });

  it("folds long messages by default and toggles expansion", async () => {
    const user = userEvent.setup();
    const content = Array.from({ length: 230 }, () => "字").join("");
    render(<CollapsibleMessage content={content} />);

    const message = screen.getByText(content);
    expect(message).toHaveClass("fetch-chat-message__text--clamped");
    expect(screen.getByText("230 个字符")).toBeInTheDocument();
    const toggle = screen.getByRole("button", { name: "展开" });
    expect(message).toHaveAttribute("id");
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(toggle).toHaveAttribute("aria-controls", message.id);
    await user.click(toggle);
    expect(message).not.toHaveClass("fetch-chat-message__text--clamped");
    expect(screen.getByRole("button", { name: "收起" })).toHaveAttribute("aria-expanded", "true");
    await user.click(screen.getByRole("button", { name: "收起" }));
    expect(message).toHaveClass("fetch-chat-message__text--clamped");
    expect(screen.getByRole("button", { name: "展开" })).toHaveAttribute("aria-expanded", "false");
  });

  it("folds content with more than five visual source lines", () => {
    const content = "一\n二\n三\n四\n五\n六";
    render(<CollapsibleMessage content={content} />);

    expect(screen.getByText((_value, element) =>
      element?.tagName === "P" && element.textContent === content,
    )).toHaveClass("fetch-chat-message__text--clamped");
    expect(screen.getByText("11 个字符")).toBeInTheDocument();
  });

  it.each([
    [
      "18K JSON",
      JSON.stringify({ rows: Array.from({ length: 600 }, (_, index) => ({ index, value: `字段-${index}` })) }),
    ],
    ["无空格长字符串", "A".repeat(18_000)],
    [
      "深层缩进 JSON",
      JSON.stringify(
        Array.from({ length: 80 }).reduce<Record<string, unknown>>(
          (nested, _value, index) => ({ [`level_${index}`]: nested }),
          { value: "完整正文" },
        ),
        null,
        2,
      ),
    ],
  ])("keeps the complete %s inside a shrinkable wrapping content layer", async (_name, content) => {
    const user = userEvent.setup();
    const { container } = render(<CollapsibleMessage content={content} />);

    await user.click(screen.getByRole("button", { name: "展开" }));
    const message = container.querySelector<HTMLElement>(".fetch-chat-message__text");
    const contentLayer = container.querySelector<HTMLElement>(".fetch-chat-message__content");

    expect(message?.textContent).toBe(content);
    expect(message).not.toHaveClass("fetch-chat-message__text--clamped");
    expect(screen.getByRole("button", { name: "收起" })).toBeVisible();
    expect(contentLayer).toHaveClass("fetch-chat-message__content--constrained");
    expect(message).toHaveClass("fetch-chat-message__text--wrapping");
  });
});
