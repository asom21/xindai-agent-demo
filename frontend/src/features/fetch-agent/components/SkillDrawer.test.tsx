import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchSkillCatalog } from "../services/fetchAgentApi";
import { SkillDrawer } from "./SkillDrawer";

vi.mock("../services/fetchAgentApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../services/fetchAgentApi")>()),
  fetchSkillCatalog: vi.fn(),
}));

const loadSkills = vi.mocked(fetchSkillCatalog);
const catalog = {
  items: [
    "document-type-routing",
    "balance-sheet-extraction",
    "cash-flow-statement-extraction",
    "income-statement-extraction",
    "account-statement-extraction",
    "other-material-handling",
  ].map((id, index) => ({
    id,
    description: `能力说明 ${index + 1}`,
    enabled: true as const,
    content_hash: `${index + 1}`.repeat(64),
    role: index === 0 ? "intent" as const : "business" as const,
    material_types: index === 0 ? ["Balance_Sheet" as const] : [],
  })),
};

const DrawerHarness = () => {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>查看 Skill</button>
      <button type="button">Thinking 中</button>
      <SkillDrawer open={open} onClose={() => setOpen(false)} />
    </>
  );
};

afterEach(() => {
  vi.clearAllMocks();
});

describe("SkillDrawer", () => {
  it("traps Tab and Shift+Tab on the close button while loading", async () => {
    const user = userEvent.setup();
    loadSkills.mockImplementation(() => new Promise(() => undefined));
    render(<DrawerHarness />);
    await user.click(screen.getByRole("button", { name: "查看 Skill" }));

    const close = await screen.findByRole("button", { name: "关闭 Skill 面板" });
    await waitFor(() => expect(close).toHaveFocus());
    await user.tab();
    expect(close).toHaveFocus();
    await user.tab({ shift: true });
    expect(close).toHaveFocus();
    expect(screen.getByRole("button", { name: "Thinking 中" })).not.toHaveFocus();
  });

  it("keeps ready-state focus inside a dialog with only the close action", async () => {
    const user = userEvent.setup();
    loadSkills.mockResolvedValue(catalog);
    render(<DrawerHarness />);
    await user.click(screen.getByRole("button", { name: "查看 Skill" }));

    await screen.findAllByTestId("skill-item");
    const close = screen.getByRole("button", { name: "关闭 Skill 面板" });
    await waitFor(() => expect(close).toHaveFocus());
    await user.tab();
    expect(close).toHaveFocus();
    await user.tab({ shift: true });
    expect(close).toHaveFocus();
  });

  it("cycles focus between close and retry in the error state", async () => {
    const user = userEvent.setup();
    loadSkills.mockRejectedValue(new Error("load failed"));
    render(<DrawerHarness />);
    await user.click(screen.getByRole("button", { name: "查看 Skill" }));

    const retry = await screen.findByRole("button", { name: "重试" });
    const close = screen.getByRole("button", { name: "关闭 Skill 面板" });
    await waitFor(() => expect(close).toHaveFocus());
    await user.tab();
    expect(retry).toHaveFocus();
    await user.tab();
    expect(close).toHaveFocus();
    await user.tab({ shift: true });
    expect(retry).toHaveFocus();
    await user.tab({ shift: true });
    expect(close).toHaveFocus();
    expect(screen.getByRole("button", { name: "Thinking 中" })).not.toHaveFocus();
  });

  it("loads and renders six read-only metadata items with truncated hashes", async () => {
    loadSkills.mockResolvedValue(catalog);
    render(<SkillDrawer open onClose={vi.fn()} />);

    expect(await screen.findAllByTestId("skill-item")).toHaveLength(6);
    expect(screen.getByText("document-type-routing")).toBeInTheDocument();
    expect(screen.getByText("意图识别 · intent")).toBeInTheDocument();
    expect(screen.getByText("Balance_Sheet")).toBeInTheDocument();
    expect(screen.getByText("1".repeat(12))).toBeInTheDocument();
    expect(screen.queryByText("1".repeat(64))).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /删除|编辑|启停|上传|保存/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/Skill 正文/)).not.toBeInTheDocument();
  });

  it("shows empty state and retries a failed request", async () => {
    const user = userEvent.setup();
    loadSkills.mockRejectedValueOnce(new Error("secret payload")).mockResolvedValueOnce({ items: [] });
    render(<SkillDrawer open onClose={vi.fn()} />);

    expect(await screen.findByRole("alert")).toHaveTextContent("Skill 列表加载失败");
    expect(screen.getByRole("alert")).not.toHaveTextContent("secret payload");
    await user.click(screen.getByRole("button", { name: "重试" }));
    expect(await screen.findByText("暂无可展示的 Skill")).toBeInTheDocument();
    expect(loadSkills).toHaveBeenCalledTimes(2);
  });

  it("aborts on close and freshly loads on reopen without accepting stale data", async () => {
    let resolveFirst!: (value: typeof catalog) => void;
    loadSkills
      .mockImplementationOnce(() => new Promise((resolve) => { resolveFirst = resolve; }))
      .mockResolvedValueOnce(catalog);
    const view = render(<SkillDrawer open onClose={vi.fn()} />);
    await waitFor(() => expect(loadSkills).toHaveBeenCalledTimes(1));
    const firstSignal = loadSkills.mock.calls[0]?.[0];

    view.rerender(<SkillDrawer open={false} onClose={vi.fn()} />);
    expect(firstSignal?.aborted).toBe(true);
    view.rerender(<SkillDrawer open onClose={vi.fn()} />);
    expect(await screen.findAllByTestId("skill-item")).toHaveLength(6);
    await act(async () => resolveFirst({ items: [] }));
    expect(screen.queryByText("暂无可展示的 Skill")).not.toBeInTheDocument();
    expect(loadSkills).toHaveBeenCalledTimes(2);
  });

  it("supports Escape, initial focus, overlay close, and focus restoration", async () => {
    const user = userEvent.setup();
    loadSkills.mockResolvedValue(catalog);
    render(<DrawerHarness />);
    const opener = screen.getByRole("button", { name: "查看 Skill" });
    opener.focus();
    await user.click(opener);

    const dialog = await screen.findByRole("dialog", { name: "可用 Skill" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(screen.getByRole("button", { name: "关闭 Skill 面板" })).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("button", { name: "Thinking 中" })).toHaveFocus();

    opener.focus();
    await user.click(opener);
    const overlay = (await screen.findByRole("dialog")).parentElement;
    expect(overlay).not.toBeNull();
    await user.click(screen.getByRole("heading", { name: "可用 Skill" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await user.click(overlay!);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("aborts an in-flight request on unmount", async () => {
    loadSkills.mockImplementation(() => new Promise(() => undefined));
    const removeListener = vi.spyOn(document, "removeEventListener");
    const view = render(<SkillDrawer open onClose={vi.fn()} />);
    await waitFor(() => expect(loadSkills).toHaveBeenCalled());
    const signal = loadSkills.mock.calls[0]?.[0];
    view.unmount();

    expect(signal?.aborted).toBe(true);
    expect(removeListener).toHaveBeenCalledWith("keydown", expect.any(Function), true);
    removeListener.mockRestore();
  });
});
