import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { FetchDecision } from "../types";
import { DecisionCard } from "./DecisionCard";

const routeDecision: FetchDecision = {
  decision: "route",
  intent: {
    document_type: "ID_Card",
    tag: "",
  },
};

describe("DecisionCard", () => {
  it("is collapsed by default, summarizes Run1, and copies the complete JSON", async () => {
    const user = userEvent.setup();
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    });

    render(<DecisionCard decision={routeDecision} />);

    const toggle = screen.getByRole("button", { name: /意图识别结果/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByText("ID_Card")).toBeInTheDocument();
    expect(screen.getByText("tag 为空")).toBeInTheDocument();
    expect(screen.queryByText(/"tag"/)).not.toBeInTheDocument();

    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(/"tag"/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "复制 Run1 JSON" }));
    expect(writeText).toHaveBeenCalledWith(JSON.stringify(routeDecision, null, 2));
  });

  it("shows the other tag and can start expanded", () => {
    render(
      <DecisionCard
        defaultOpen
        decision={{
          decision: "route",
          intent: {
            document_type: "other",
            tag: "主体与股权信息,财务信息",
          },
        }}
      />,
    );

    expect(screen.getByRole("button", { name: /意图识别结果/ })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    expect(screen.getByText("主体与股权信息,财务信息")).toBeInTheDocument();
  });
});
