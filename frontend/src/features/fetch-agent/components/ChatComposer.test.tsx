import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ChatComposer } from "./ChatComposer";

const props = () => ({
  value: "待提取材料",
  onChange: vi.fn(),
  onSend: vi.fn(),
  onCancel: vi.fn(),
  canSend: true,
  running: false,
  thinkingLevel: "low" as const,
  onThinkingChange: vi.fn(),
});

describe("ChatComposer", () => {
  it("uses one deep-thinking toggle and keeps the send command compact", async () => {
    const user = userEvent.setup();
    const input = props();
    render(<ChatComposer {...input} />);

    const thinking = screen.getByRole("button", { name: "深度思考" });
    expect(thinking).toHaveAttribute("aria-pressed", "false");
    expect(screen.queryByRole("button", { name: "普通思考" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "发送" })).toBeInTheDocument();

    await user.click(thinking);
    expect(input.onThinkingChange).toHaveBeenCalledWith("high");
    fireEvent.keyDown(screen.getByRole("textbox", { name: "消息输入" }), {
      key: "Enter",
      shiftKey: false,
    });
    expect(input.onSend).toHaveBeenCalledTimes(1);
  });

  it("disables thinking during a run and exposes a stop command", async () => {
    const user = userEvent.setup();
    const input = { ...props(), running: true, thinkingLevel: "high" as const };
    render(<ChatComposer {...input} />);

    expect(screen.getByRole("button", { name: "深度思考" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "深度思考" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await user.click(screen.getByRole("button", { name: "停止" }));
    expect(input.onCancel).toHaveBeenCalledTimes(1);
  });
});
