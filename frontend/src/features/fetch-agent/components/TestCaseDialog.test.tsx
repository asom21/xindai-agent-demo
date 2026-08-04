import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchTestCase } from "../services/fetchAgentApi";
import type { FetchTestCaseMetadata } from "../types";
import { TestCaseDialog, type TestCaseDraft } from "./TestCaseDialog";

vi.mock("../services/fetchAgentApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../services/fetchAgentApi")>()),
  fetchTestCase: vi.fn(),
}));

const loadCase = vi.mocked(fetchTestCase);
const items: FetchTestCaseMetadata[] = [
  {
    id: "balance-sheet",
    name: "资产负债表",
    description: "结构化财务报表",
    char_count: 6,
  },
  {
    id: "bank-statement",
    name: "银行流水",
    description: "账户交易明细",
    char_count: 4,
  },
];
const current: TestCaseDraft = {
  caseId: "balance-sheet",
  name: "资产负债表",
  text: "当前副本已修改",
  originalText: "案例原文",
};

const deferred = <T,>() => {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return { promise, resolve, reject };
};

afterEach(() => {
  vi.clearAllMocks();
});

describe("TestCaseDialog", () => {
  it("finds and fills an imported invoice case from a dynamic four-case catalog", async () => {
    const user = userEvent.setup();
    const importedItems: FetchTestCaseMetadata[] = [
      items[0]!,
      { id: "id-card", name: "身份证", description: "居民身份证OCR测试材料", char_count: 10670 },
      { id: "business-license", name: "营业执照", description: "营业执照OCR测试材料", char_count: 18133 },
      { id: "common-invoice", name: "电子发票（普通发票）", description: "电子发票OCR测试材料", char_count: 7498 },
    ];
    loadCase.mockResolvedValue({
      id: "common-invoice",
      name: "电子发票（普通发票）",
      content: '{"pdf_info":[]}',
    });
    const onUse = vi.fn();
    render(
      <TestCaseDialog
        open
        items={importedItems}
        current={current}
        onCancel={vi.fn()}
        onUse={onUse}
      />,
    );

    const dialog = screen.getByRole("dialog", { name: "选择测试案例" });
    expect(within(dialog).getAllByRole("button", { name: /字符/ })).toHaveLength(4);
    await user.type(within(dialog).getByRole("searchbox", { name: "搜索测试案例" }), "普通发票");
    await user.click(within(dialog).getByRole("button", { name: /电子发票（普通发票）/ }));
    await waitFor(() => expect(screen.getByRole("textbox", { name: "案例正文" })).toHaveValue('{"pdf_info":[]}'));
    await user.click(screen.getByRole("button", { name: "使用此输入" }));

    expect(loadCase).toHaveBeenCalledWith("common-invoice", expect.any(AbortSignal));
    expect(onUse).toHaveBeenCalledWith({
      caseId: "common-invoice",
      name: "电子发票（普通发票）",
      text: '{"pdf_info":[]}',
      originalText: '{"pdf_info":[]}',
    });
  });

  it("searches metadata case-insensitively without loading bodies", async () => {
    const user = userEvent.setup();
    render(
      <TestCaseDialog open items={items} current={current} onCancel={vi.fn()} onUse={vi.fn()} />,
    );

    const dialog = screen.getByRole("dialog", { name: "选择测试案例" });
    await user.type(within(dialog).getByRole("searchbox", { name: "搜索测试案例" }), "BANK-STATEMENT");

    expect(within(dialog).getByRole("button", { name: /银行流水/ })).toBeInTheDocument();
    expect(within(dialog).queryByRole("button", { name: /资产负债表/ })).not.toBeInTheDocument();
    expect(loadCase).not.toHaveBeenCalled();
  });

  it("loads selected content on demand, allows editing and restores the selected original", async () => {
    const user = userEvent.setup();
    loadCase.mockResolvedValue({
      id: "bank-statement",
      name: "银行流水",
      content: "流水原文📄",
    });
    const onUse = vi.fn();
    render(
      <TestCaseDialog open items={items} current={current} onCancel={vi.fn()} onUse={onUse} />,
    );

    await user.click(screen.getByRole("button", { name: /银行流水/ }));
    const editor = await screen.findByRole("textbox", { name: "案例正文" });
    expect(editor).toHaveValue("流水原文📄");
    expect(loadCase).toHaveBeenCalledWith("bank-statement", expect.any(AbortSignal));
    expect(screen.getByText("5 个字符")).toBeInTheDocument();

    await user.clear(editor);
    await user.type(editor, "临时编辑");
    await user.click(screen.getByRole("button", { name: "恢复案例原文" }));
    expect(editor).toHaveValue("流水原文📄");

    await user.clear(editor);
    await user.type(editor, "最终副本");
    await user.click(screen.getByRole("button", { name: "使用此输入" }));
    expect(onUse).toHaveBeenCalledWith({
      caseId: "bank-statement",
      name: "银行流水",
      text: "最终副本",
      originalText: "流水原文📄",
    });
  });

  it("warns before replacing a different visible composer draft", async () => {
    const user = userEvent.setup();
    loadCase.mockResolvedValue({
      id: "bank-statement",
      name: "银行流水",
      content: "流水原文📄",
    });
    render(
      <TestCaseDialog
        open
        items={items}
        current={current}
        composerText="用户尚未发送的草稿"
        onCancel={vi.fn()}
        onUse={vi.fn()}
      />,
    );

    await user.click(screen.getByRole("button", { name: /银行流水/ }));

    expect(await screen.findByRole("status")).toHaveTextContent("将覆盖输入框现有草稿");
    expect(screen.getByRole("button", { name: "覆盖并使用" })).toBeEnabled();
  });

  it("keeps page state unchanged when a custom edit is cancelled", async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    const onUse = vi.fn();
    render(
      <TestCaseDialog open items={items} current={current} onCancel={onCancel} onUse={onUse} />,
    );

    await user.click(screen.getByRole("button", { name: /^自定义输入/ }));
    const editor = screen.getByRole("textbox", { name: "案例正文" });
    expect(editor).toHaveValue("");
    expect(screen.getByRole("button", { name: "恢复案例原文" })).toBeDisabled();

    await user.type(editor, "自定义 Markdown\n# 标题");
    await user.click(screen.getByRole("button", { name: "取消" }));
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onUse).not.toHaveBeenCalled();
  });

  it("allows an empty custom input for pure conversation", async () => {
    const user = userEvent.setup();
    const onUse = vi.fn();
    render(
      <TestCaseDialog open items={items} current={current} onCancel={vi.fn()} onUse={onUse} />,
    );

    await user.click(screen.getByRole("button", { name: /^自定义输入/ }));
    const editor = screen.getByRole("textbox", { name: "案例正文" });
    expect(editor).toHaveAttribute("placeholder", "可选：输入材料文本或留空直接对话");
    const useButton = screen.getByRole("button", { name: "使用此输入" });
    expect(useButton).toBeEnabled();
    await user.click(useButton);

    expect(onUse).toHaveBeenCalledWith({
      caseId: null,
      name: "自定义输入",
      text: "",
      originalText: null,
    });
  });

  it("shows a safe retryable error after a body request fails", async () => {
    const user = userEvent.setup();
    loadCase.mockRejectedValueOnce(new Error("SECRET-BODY"));
    render(
      <TestCaseDialog open items={items} current={current} onCancel={vi.fn()} onUse={vi.fn()} />,
    );

    await user.click(screen.getByRole("button", { name: /银行流水/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("案例正文加载失败，请重试或使用自定义输入");
    expect(screen.queryByText("SECRET-BODY")).not.toBeInTheDocument();

    loadCase.mockResolvedValue({ id: "bank-statement", name: "银行流水", content: "重试成功" });
    await user.click(screen.getByRole("button", { name: "重试" }));
    await waitFor(() => expect(screen.getByRole("textbox", { name: "案例正文" })).toHaveValue("重试成功"));
  });

  it("clears the previous body while selecting a new case and cannot submit after the new load fails", async () => {
    const user = userEvent.setup();
    const onUse = vi.fn();
    loadCase.mockRejectedValue(new Error("load failed"));
    render(
      <TestCaseDialog open items={items} current={current} onCancel={vi.fn()} onUse={onUse} />,
    );

    await user.click(screen.getByRole("button", { name: /银行流水/ }));
    const editor = screen.getByRole("textbox", { name: "案例正文" });
    expect(editor).toHaveValue("");
    expect(screen.getByRole("button", { name: "使用此输入" })).toBeDisabled();
    expect(await screen.findByRole("alert")).toHaveTextContent("案例正文加载失败");
    expect(editor).toHaveValue("");
    expect(screen.getByRole("button", { name: "使用此输入" })).toBeDisabled();
    expect(onUse).not.toHaveBeenCalled();
  });

  it("ignores an older case response after quickly switching to another case", async () => {
    const user = userEvent.setup();
    const first = deferred<{ id: string; name: string; content: string }>();
    const second = deferred<{ id: string; name: string; content: string }>();
    loadCase.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise);
    render(
      <TestCaseDialog
        open
        items={items}
        current={{ caseId: null, name: "自定义输入", text: "草稿", originalText: null }}
        onCancel={vi.fn()}
        onUse={vi.fn()}
      />,
    );

    await user.click(screen.getByRole("button", { name: /资产负债表/ }));
    await user.click(screen.getByRole("button", { name: /银行流水/ }));
    act(() => first.resolve({ id: "balance-sheet", name: "资产负债表", content: "过期正文" }));
    expect(screen.getByRole("textbox", { name: "案例正文" })).toHaveValue("");

    act(() => second.resolve({ id: "bank-statement", name: "银行流水", content: "最新正文" }));
    await waitFor(() => expect(screen.getByRole("textbox", { name: "案例正文" })).toHaveValue("最新正文"));
    expect(screen.queryByDisplayValue("过期正文")).not.toBeInTheDocument();
  });

  it("keeps focus inside the dialog, closes on Escape, and restores the opener", async () => {
    const user = userEvent.setup();
    const opener = document.createElement("button");
    opener.textContent = "案例入口";
    document.body.append(opener);
    opener.focus();
    const onCancel = vi.fn();
    const view = render(
      <>
        <button type="button">后台发送</button>
        <TestCaseDialog open items={items} current={current} onCancel={onCancel} onUse={vi.fn()} />
      </>,
    );

    const dialog = screen.getByRole("dialog", { name: "选择测试案例" });
    await waitFor(() => expect(dialog).toContainElement(document.activeElement as HTMLElement));
    for (let index = 0; index < 16; index += 1) {
      await user.tab();
      expect(dialog).toContainElement(document.activeElement as HTMLElement);
    }
    expect(screen.getByRole("button", { name: "后台发送" })).not.toHaveFocus();

    await user.keyboard("{Escape}");
    expect(onCancel).toHaveBeenCalledTimes(1);
    view.rerender(
      <>
        <button type="button">后台发送</button>
        <TestCaseDialog open={false} items={items} current={current} onCancel={onCancel} onUse={vi.fn()} />
      </>,
    );
    expect(opener).toHaveFocus();
    opener.remove();
  });

  it("disables all material controls while running and guards onUse", async () => {
    const user = userEvent.setup();
    const onUse = vi.fn();
    render(
      <TestCaseDialog open running items={items} current={current} onCancel={vi.fn()} onUse={onUse} />,
    );

    expect(screen.getByRole("searchbox", { name: "搜索测试案例" })).toBeDisabled();
    expect(screen.getByRole("textbox", { name: "案例正文" })).toBeDisabled();
    expect(screen.getByRole("button", { name: /^自定义输入/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: /银行流水/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: "恢复案例原文" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "使用此输入" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "使用此输入" }));
    expect(onUse).not.toHaveBeenCalled();
  });

  it("aborts a pending body request on unmount without delivering late content", async () => {
    const pending = deferred<{ id: string; name: string; content: string }>();
    let signal: AbortSignal | undefined;
    loadCase.mockImplementation((_caseId, currentSignal) => {
      signal = currentSignal;
      return pending.promise;
    });
    const onCaseLoaded = vi.fn();
    const view = render(
      <TestCaseDialog
        open
        items={items}
        current={current}
        onCancel={vi.fn()}
        onCaseLoaded={onCaseLoaded}
        onUse={vi.fn()}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: /银行流水/ }));
    view.unmount();
    expect(signal?.aborted).toBe(true);
    await act(async () => {
      pending.resolve({ id: "bank-statement", name: "银行流水", content: "迟到正文" });
      await pending.promise;
    });
    expect(onCaseLoaded).not.toHaveBeenCalled();
  });
});
