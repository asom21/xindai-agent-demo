import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ThinkingSelector } from "./ThinkingSelector";

describe("ThinkingSelector", () => {
  it("renders only ordinary and deep thinking and reports high selection", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<ThinkingSelector value="low" onChange={onChange} />);

    expect(screen.getByRole("group", { name: "思考深度" })).toBeInTheDocument();
    expect(screen.getAllByRole("button")).toHaveLength(2);
    expect(screen.getByRole("button", { name: "普通思考" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("应用于本次请求的所有模型 Run，不切换模型")).toBeInTheDocument();
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();

    await user.tab();
    expect(screen.getByRole("button", { name: "普通思考" })).toHaveFocus();
    await user.click(screen.getByRole("button", { name: "深度思考" }));
    expect(onChange).toHaveBeenCalledWith("high");
  });

  it("disables all levels without adding a model selector", () => {
    render(<ThinkingSelector value="high" onChange={vi.fn()} disabled />);

    for (const button of screen.getAllByRole("button")) {
      expect(button).toBeDisabled();
    }
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
  });
});
