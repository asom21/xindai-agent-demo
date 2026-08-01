import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ThinkingSelector } from "./ThinkingSelector";

describe("ThinkingSelector", () => {
  it("renders four focusable segmented buttons and reports selection", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<ThinkingSelector value="medium" onChange={onChange} />);

    expect(screen.getByRole("group", { name: "Thinking 强度" })).toBeInTheDocument();
    expect(screen.getAllByRole("button")).toHaveLength(4);
    expect(screen.getByRole("button", { name: "中" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("影响本次两个 Run，不切换模型")).toBeInTheDocument();
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();

    await user.tab();
    expect(screen.getByRole("button", { name: "关闭" })).toHaveFocus();
    await user.click(screen.getByRole("button", { name: "高" }));
    expect(onChange).toHaveBeenCalledWith("high");
  });

  it("disables all levels without adding a model selector", () => {
    render(<ThinkingSelector value="low" onChange={vi.fn()} disabled />);

    for (const button of screen.getAllByRole("button")) {
      expect(button).toBeDisabled();
    }
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
  });
});
