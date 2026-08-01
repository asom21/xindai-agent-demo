import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchBalanceSheetExample } from "../services/fetchAgentApi";
import type { DocumentPayload } from "../types";
import { JsonInputPanel } from "./JsonInputPanel";

vi.mock("../services/fetchAgentApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../services/fetchAgentApi")>()),
  fetchBalanceSheetExample: vi.fn(),
}));

const loadExample = vi.mocked(fetchBalanceSheetExample);

const renderPanel = (initialValue = "[]", disabled = false) => {
  const onChange = vi.fn();
  const view = render(
    <JsonInputPanel value={initialValue} onChange={onChange} disabled={disabled} />,
  );
  return { ...view, onChange };
};

afterEach(() => {
  vi.clearAllMocks();
});

describe("JsonInputPanel", () => {
  it("loads, formats, and resets to the last successful example", async () => {
    const user = userEvent.setup();
    loadExample.mockResolvedValue([{ amount: 1200, year: 2025 }]);
    const { onChange, rerender } = renderPanel("[]");

    await user.click(screen.getByRole("button", { name: "载入测试数据" }));
    const loaded = JSON.stringify([{ amount: 1200, year: 2025 }], null, 2);
    expect(onChange).toHaveBeenLastCalledWith(loaded);

    rerender(<JsonInputPanel value={'[{"amount":1200}]'} onChange={onChange} />);
    await user.click(screen.getByRole("button", { name: "格式化" }));
    expect(onChange).toHaveBeenLastCalledWith('[\n  {\n    "amount": 1200\n  }\n]');

    await user.click(screen.getByRole("button", { name: "重置" }));
    expect(onChange).toHaveBeenLastCalledWith(loaded);
  });

  it("resets to the component initial value before any successful load", async () => {
    const user = userEvent.setup();
    const { onChange, rerender } = renderPanel('{"initial":true}');
    rerender(<JsonInputPanel value="[]" onChange={onChange} />);

    await user.click(screen.getByRole("button", { name: "重置" }));
    expect(onChange).toHaveBeenCalledWith('{"initial":true}');
  });

  it.each([
    ["object", '{"company":"A"}', "1 个数据块"],
    ["array", '[{"id":1},{"id":2}]', "2 个数据块"],
  ])("reports valid %s input and its block count", (_name, value, count) => {
    renderPanel(value);

    expect(screen.getByTestId("json-validity")).toHaveAttribute("data-valid", "true");
    expect(screen.getByTestId("json-validity")).toHaveTextContent(count);
  });

  it("reports a safe truncated parse error and disables formatting", () => {
    const secret = "secret-customer-payload-that-must-not-be-repeated-in-full";
    renderPanel(`[{"value":"${secret}"},]`);

    const validity = screen.getByTestId("json-validity");
    expect(validity).toHaveAttribute("data-valid", "false");
    expect(validity).toHaveTextContent("JSON 格式错误");
    expect(validity).not.toHaveTextContent(secret);
    expect(screen.getByRole("button", { name: "格式化" })).toBeDisabled();
  });

  it("keeps user text and shows a retryable load failure", async () => {
    const user = userEvent.setup();
    loadExample.mockRejectedValue(new Error("secret upstream payload"));
    const { onChange } = renderPanel('{"user":"draft"}');

    await user.click(screen.getByRole("button", { name: "载入测试数据" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("测试数据载入失败");
    expect(onChange).not.toHaveBeenCalled();
    expect(screen.getByRole("textbox", { name: "测试 JSON" })).toHaveValue('{"user":"draft"}');
    expect(screen.getByRole("alert")).not.toHaveTextContent("secret upstream payload");
  });

  it("aborts the previous load and ignores a late stale response", async () => {
    const user = userEvent.setup();
    let resolveFirst!: (value: DocumentPayload) => void;
    let resolveSecond!: (value: DocumentPayload) => void;
    loadExample
      .mockImplementationOnce(
        () => new Promise((resolve) => { resolveFirst = resolve; }),
      )
      .mockImplementationOnce(
        () => new Promise((resolve) => { resolveSecond = resolve; }),
      );
    const { onChange } = renderPanel();

    await user.click(screen.getByRole("button", { name: "载入测试数据" }));
    const firstSignal = loadExample.mock.calls[0]?.[0];
    await user.click(screen.getByRole("button", { name: "载入测试数据" }));
    expect(firstSignal?.aborted).toBe(true);

    await act(async () => resolveSecond([{ version: 2 }]));
    await waitFor(() => expect(onChange).toHaveBeenCalledWith(JSON.stringify([{ version: 2 }], null, 2)));
    await act(async () => resolveFirst([{ version: 1 }]));
    expect(onChange).not.toHaveBeenCalledWith(JSON.stringify([{ version: 1 }], null, 2));
  });

  it("aborts an in-flight load on unmount", async () => {
    loadExample.mockImplementation(
      () => new Promise(() => undefined),
    );
    const { unmount } = renderPanel();

    screen.getByRole("button", { name: "载入测试数据" }).click();
    await waitFor(() => expect(loadExample).toHaveBeenCalled());
    const signal = loadExample.mock.calls[0]?.[0];
    unmount();

    expect(signal?.aborted).toBe(true);
  });

  it("aborts and ignores an in-flight load when the panel becomes disabled", async () => {
    const user = userEvent.setup();
    let resolveRequest!: (value: DocumentPayload) => void;
    loadExample.mockImplementation(
      () => new Promise((resolve) => { resolveRequest = resolve; }),
    );
    const { onChange, rerender } = renderPanel();

    await user.click(screen.getByRole("button", { name: "载入测试数据" }));
    const signal = loadExample.mock.calls[0]?.[0];
    expect(screen.getByRole("button", { name: "载入测试数据" })).toHaveTextContent(
      "正在载入",
    );

    rerender(<JsonInputPanel value="[]" onChange={onChange} disabled />);

    expect(signal?.aborted).toBe(true);
    expect(screen.getByRole("button", { name: "载入测试数据" })).toHaveTextContent(
      "载入测试数据",
    );
    await act(async () => resolveRequest([{ version: 2 }]));
    expect(onChange).not.toHaveBeenCalled();
  });

  it("uses a native spellcheck-free textarea and disables every control", () => {
    renderPanel("[]", true);
    const textarea = screen.getByRole("textbox", { name: "测试 JSON" });

    expect(textarea.tagName).toBe("TEXTAREA");
    expect(textarea).toHaveAttribute("spellcheck", "false");
    expect(textarea).toBeDisabled();
    for (const button of screen.getAllByRole("button")) {
      expect(button).toBeDisabled();
    }
  });
});
