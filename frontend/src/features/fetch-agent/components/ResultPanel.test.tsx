import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type {
  AccountStatementResult,
  FinancialStatementResult,
  OtherMaterialResult,
  TransactionRow,
} from "../types";
import { ResultPanel } from "./ResultPanel";
import { RunMetrics } from "./RunMetrics";

const RESULT_IDENTITY = "run-1";

const financial: FinancialStatementResult = {
  result_kind: "financial_statement",
  status: "validation_warning",
  document_type: "Balance_Sheet",
  report_info: [{ name: "企业名称", value: "星河科技", confidence: 98 }],
  periods: [
    {
      report_year: "2024",
      fields: [
        {
          field_id: "cash-2024",
          label: "货币资金",
          row_no: "0001",
          section: "current_assets",
          calculation_role: "component",
          sign: 1,
          value: "100.00",
          confidence: 96,
        },
      ],
    },
    {
      report_year: "2025",
      fields: [
        {
          field_id: "cash-2025",
          label: "货币资金",
          row_no: "0001",
          section: "current_assets",
          calculation_role: "component",
          sign: 1,
          value: "200.00",
          confidence: 97,
        },
      ],
    },
  ],
  confidence_score: 94,
  validation: { status: "partial", checks: [], missing_fields: ["应收账款"] },
};

const accountResult = (transactions: TransactionRow[]): AccountStatementResult => ({
  result_kind: "account_statement",
  status: "success",
  document_type: "Bank_Statement",
  metadata: [{ name: "账户名称", value: "星河科技", confidence: 99 }],
  columns: ["摘要", "金额"],
  transactions,
  confidence_score: 96,
});

const transactionRows = (count: number): TransactionRow[] =>
  Array.from({ length: count }, (_, index) => {
    const rowIndex = index + 1;
    return {
      row_index: rowIndex,
      cells: [
        { name: "摘要", value: `流水-${String(rowIndex).padStart(3, "0")}`, confidence: 98 },
        { name: "金额", value: `${rowIndex}.00`, confidence: 97 },
      ],
    };
  });

describe("ResultPanel", () => {
  it("renders financial basics, year switching, fields, and validation badge", async () => {
    const user = userEvent.setup();
    render(<ResultPanel result={financial} resultIdentity={RESULT_IDENTITY} />);

    expect(screen.getByText("星河科技")).toBeInTheDocument();
    expect(screen.getByText("校验部分通过")).toBeInTheDocument();
    expect(screen.getByText("100.00")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "2025" }));
    expect(screen.getByText("200.00")).toBeInTheDocument();
    expect(screen.queryByText("100.00")).not.toBeInTheDocument();
  });

  it("renders account metadata and a scrollable transaction table", () => {
    const account: AccountStatementResult = {
      result_kind: "account_statement",
      status: "success",
      document_type: "Bank_Statement",
      metadata: [{ name: "账户名称", value: "星河科技", confidence: 99 }],
      columns: ["日期", "金额"],
      transactions: [
        {
          row_index: 1,
          cells: [
            { name: "日期", value: "2026-01-01", confidence: 98 },
            { name: "金额", value: "88.00", confidence: 97 },
          ],
        },
      ],
      confidence_score: 96,
    };
    render(<ResultPanel result={account} resultIdentity={RESULT_IDENTITY} />);

    expect(screen.getByText("账户名称")).toBeInTheDocument();
    expect(screen.getByText("2026-01-01")).toBeInTheDocument();
    expect(screen.getByText("88.00")).toBeInTheDocument();
    expect(screen.getByTestId("account-transaction-scroll")).toHaveClass("result-panel__table-scroll");
  });

  it("paginates large account statements with correct navigation boundaries", async () => {
    const user = userEvent.setup();
    render(
      <ResultPanel
        result={accountResult(transactionRows(120))}
        resultIdentity={RESULT_IDENTITY}
      />,
    );

    const previous = screen.getByRole("button", { name: "上一页" });
    const next = screen.getByRole("button", { name: "下一页" });
    expect(screen.getByText("第 1 / 3 页 · 共 120 条")).toBeInTheDocument();
    expect(screen.getByText("流水-050")).toBeInTheDocument();
    expect(screen.queryByText("流水-051")).not.toBeInTheDocument();
    expect(previous).toBeDisabled();
    expect(next).toBeEnabled();

    await user.click(next);
    expect(screen.getByText("第 2 / 3 页 · 共 120 条")).toBeInTheDocument();
    expect(screen.getByText("流水-051")).toBeInTheDocument();
    expect(screen.queryByText("流水-001")).not.toBeInTheDocument();
    expect(previous).toBeEnabled();

    await user.click(next);
    expect(screen.getByText("第 3 / 3 页 · 共 120 条")).toBeInTheDocument();
    expect(screen.getByText("流水-101")).toBeInTheDocument();
    expect(next).toBeDisabled();
  });

  it("resets account pagination when a new run returns the same result kind", async () => {
    const user = userEvent.setup();
    const { rerender } = render(
      <ResultPanel
        result={accountResult(transactionRows(120))}
        resultIdentity={RESULT_IDENTITY}
      />,
    );

    await user.click(screen.getByRole("button", { name: "下一页" }));
    expect(screen.getByText("第 2 / 3 页 · 共 120 条")).toBeInTheDocument();

    rerender(
      <ResultPanel
        result={accountResult(transactionRows(120))}
        resultIdentity="run-2"
      />,
    );

    expect(screen.getByText("第 1 / 3 页 · 共 120 条")).toBeInTheDocument();
    expect(screen.getByText("流水-001")).toBeInTheDocument();
  });

  it("resets the selected financial year when a new run returns the same result kind", async () => {
    const user = userEvent.setup();
    const { rerender } = render(
      <ResultPanel result={financial} resultIdentity={RESULT_IDENTITY} />,
    );

    await user.click(screen.getByRole("button", { name: "2025" }));
    expect(screen.getByText("200.00")).toBeInTheDocument();

    const nextFinancial: FinancialStatementResult = {
      ...financial,
      periods: [
        {
          report_year: "2026",
          fields: [
            {
              ...financial.periods[0].fields[0],
              field_id: "cash-2026",
              value: "300.00",
            },
          ],
        },
        financial.periods[1],
      ],
    };
    rerender(<ResultPanel result={nextFinancial} resultIdentity="run-2" />);

    expect(screen.getByText("300.00")).toBeInTheDocument();
    expect(screen.queryByText("200.00")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "2026" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("shows an explicit empty state for an account statement without transactions", () => {
    render(
      <ResultPanel result={accountResult([])} resultIdentity={RESULT_IDENTITY} />,
    );

    expect(screen.getByText("暂无交易流水")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "上一页" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "下一页" })).not.toBeInTheDocument();
  });

  it("indexes transaction cells without calling Array.find for every column", () => {
    const cells = transactionRows(1)[0].cells;
    Object.defineProperty(cells, "find", {
      configurable: true,
      value: () => {
        throw new Error("cells.find must not be used");
      },
    });

    expect(() =>
      render(
        <ResultPanel
          result={accountResult([{ row_index: 1, cells }])}
          resultIdentity={RESULT_IDENTITY}
        />,
      ),
    ).not.toThrow();
    expect(screen.getByText("流水-001")).toBeInTheDocument();
  });

  it("renders other-material tags, summary, and sections", () => {
    const other: OtherMaterialResult = {
      result_kind: "other_material",
      status: "success",
      document_type: "other",
      tags: ["主体与股权信息", "经营与产品信息"],
      summary: "这是一份公司介绍材料。",
      sections: [
        { title: "主营业务", content: "软件服务", confidence: 93, page_indexes: [1] },
      ],
    };
    render(<ResultPanel result={other} resultIdentity={RESULT_IDENTITY} />);

    expect(screen.getByText("主体与股权信息")).toBeInTheDocument();
    expect(screen.getByText("这是一份公司介绍材料。")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "主营业务" })).toBeInTheDocument();
    expect(screen.getByText("软件服务")).toBeInTheDocument();
  });
});

describe("RunMetrics", () => {
  it("keeps platform metadata together and links to the run record", () => {
    render(
      <MemoryRouter>
        <RunMetrics
          traceRunId="11111111-1111-4111-8111-111111111111"
          model="deepseek-v4-flash"
          requestedThinking="medium"
          effectiveThinking="high"
          metrics={{
            runId: "11111111-1111-4111-8111-111111111111",
            runCount: 2,
            modelRequestCount: 3,
            durationMs: 1530,
            usage: {
              requests: 3,
              tool_calls: 2,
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

    expect(screen.getByText("deepseek-v4-flash")).toBeInTheDocument();
    expect(screen.getByText("medium / high")).toBeInTheDocument();
    expect(screen.getByText("120 / 30 / 150")).toBeInTheDocument();
    expect(screen.getByText("读取 10 · 写入 4")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "查看链路" })).toHaveAttribute(
      "href",
      "/runs/11111111-1111-4111-8111-111111111111",
    );
  });

  it("does not link terminal metrics without persisted trace identity", () => {
    render(
      <MemoryRouter>
        <RunMetrics
          metrics={{ runId: "55555555-5555-4555-8555-555555555555" }}
        />
      </MemoryRouter>,
    );

    expect(screen.queryByRole("link", { name: "查看链路" })).not.toBeInTheDocument();
  });
});
