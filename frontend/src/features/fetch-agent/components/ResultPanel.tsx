import { useMemo, useState } from "react";

import type {
  AccountStatementResult,
  FetchBusinessResult,
  FinancialStatementResult,
  OtherMaterialResult,
  SourceField,
  ValidationSummary,
} from "../types";

interface ResultPanelProps {
  result: FetchBusinessResult;
  resultIdentity: string | undefined;
}

const ACCOUNT_PAGE_SIZE = 50;

const valueOf = (field: SourceField): string => field.value ?? "—";

const ValidationBadge = ({ validation }: { validation?: ValidationSummary | null }) => {
  if (!validation) {
    return <span className="result-panel__badge result-panel__badge--neutral">未提供校验</span>;
  }
  const labels = {
    passed: "校验通过",
    failed: "校验未通过",
    partial: "校验部分通过",
  } as const;
  return (
    <span className={`result-panel__badge result-panel__badge--${validation.status}`}>
      {labels[validation.status]}
    </span>
  );
};

const MetadataList = ({ fields }: { fields: SourceField[] }) => (
  <dl className="result-panel__metadata">
    {fields.map((field, index) => (
      <div key={`${field.name}-${index}`}>
        <dt>{field.name}</dt>
        <dd>{valueOf(field)}</dd>
      </div>
    ))}
  </dl>
);

const FinancialResult = ({ result }: { result: FinancialStatementResult }) => {
  const [selectedYear, setSelectedYear] = useState(result.periods[0]?.report_year);
  const activePeriod =
    result.periods.find((period) => period.report_year === selectedYear) ??
    result.periods[0];

  return (
    <>
      <header className="result-panel__header">
        <div>
          <p>财务报表</p>
          <h2>{result.document_type}</h2>
        </div>
        <ValidationBadge validation={result.validation} />
      </header>
      <MetadataList fields={result.report_info} />
      {result.periods.length > 0 && (
        <div className="result-panel__periods" aria-label="报表年度">
          {result.periods.map((period) => (
            <button
              key={period.report_year}
              type="button"
              aria-pressed={activePeriod?.report_year === period.report_year}
              onClick={() => setSelectedYear(period.report_year)}
            >
              {period.report_year}
            </button>
          ))}
        </div>
      )}
      {activePeriod ? (
        <div className="result-panel__table-scroll">
          <table>
            <thead>
              <tr><th>行次</th><th>字段</th><th>金额</th><th>置信度</th></tr>
            </thead>
            <tbody>
              {activePeriod.fields.map((field) => (
                <tr key={field.field_id}>
                  <td>{field.row_no || "—"}</td>
                  <th scope="row">{field.label}</th>
                  <td>{field.value ?? "—"}</td>
                  <td>{field.confidence}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="result-panel__empty">未返回可展示的报表年度。</p>
      )}
    </>
  );
};

const AccountResult = ({ result }: { result: AccountStatementResult }) => {
  const [requestedPage, setRequestedPage] = useState(1);
  const pageCount = Math.max(1, Math.ceil(result.transactions.length / ACCOUNT_PAGE_SIZE));
  const currentPage = Math.min(requestedPage, pageCount);
  const indexedRows = useMemo(() => {
    const start = (currentPage - 1) * ACCOUNT_PAGE_SIZE;
    return result.transactions
      .slice(start, start + ACCOUNT_PAGE_SIZE)
      .map((transaction) => ({
        rowIndex: transaction.row_index,
        cellsByColumn: new Map(
          transaction.cells.map((cell) => [cell.name, cell] as const),
        ),
      }));
  }, [currentPage, result.transactions]);

  return (
    <>
      <header className="result-panel__header">
        <div>
          <p>账户流水</p>
          <h2>{result.document_type}</h2>
        </div>
        <ValidationBadge validation={result.validation} />
      </header>
      <MetadataList fields={result.metadata} />
      {result.transactions.length === 0 ? (
        <p className="result-panel__empty" role="status">暂无交易流水</p>
      ) : (
        <>
          <div className="result-panel__table-scroll" data-testid="account-transaction-scroll">
            <table>
              <thead>
                <tr>
                  <th>序号</th>
                  {result.columns.map((column) => <th key={column}>{column}</th>)}
                </tr>
              </thead>
              <tbody>
                {indexedRows.map((transaction) => (
                  <tr key={transaction.rowIndex}>
                    <th scope="row">{transaction.rowIndex}</th>
                    {result.columns.map((column) => {
                      const cell = transaction.cellsByColumn.get(column);
                      return <td key={`${transaction.rowIndex}-${column}`}>{cell ? valueOf(cell) : "—"}</td>;
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <nav className="result-panel__pagination" aria-label="交易流水分页">
            <p aria-live="polite">第 {currentPage} / {pageCount} 页 · 共 {result.transactions.length} 条</p>
            <div>
              <button
                type="button"
                onClick={() => setRequestedPage((page) => Math.max(1, page - 1))}
                disabled={currentPage === 1}
              >
                上一页
              </button>
              <button
                type="button"
                onClick={() => setRequestedPage((page) => Math.min(pageCount, page + 1))}
                disabled={currentPage === pageCount}
              >
                下一页
              </button>
            </div>
          </nav>
        </>
      )}
    </>
  );
};

const OtherResult = ({ result }: { result: OtherMaterialResult }) => (
  <>
    <header className="result-panel__header">
      <div>
        <p>其他材料</p>
        <h2>结构化摘要</h2>
      </div>
      <ValidationBadge validation={result.validation} />
    </header>
    {result.tags.length > 0 && (
      <ul className="result-panel__tags" aria-label="材料标签">
        {result.tags.map((tag) => <li key={tag}>{tag}</li>)}
      </ul>
    )}
    <p className="result-panel__summary">{result.summary}</p>
    <div className="result-panel__sections">
      {result.sections.map((section, index) => (
        <article key={`${section.title}-${index}`}>
          <h3>{section.title}</h3>
          <p>{section.content}</p>
          <small>置信度 {section.confidence} · 页码 {section.page_indexes.join("、") || "—"}</small>
        </article>
      ))}
    </div>
  </>
);

export const ResultPanel = ({ result, resultIdentity }: ResultPanelProps) => (
  <section className="result-panel" aria-label="取数结果">
    {result.result_kind === "financial_statement" && (
      <FinancialResult key={resultIdentity} result={result} />
    )}
    {result.result_kind === "account_statement" && (
      <AccountResult key={resultIdentity} result={result} />
    )}
    {result.result_kind === "other_material" && <OtherResult result={result} />}
  </section>
);
