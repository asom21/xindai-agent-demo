import { AlertTriangle, Check, ChevronDown, ChevronUp, Copy } from "lucide-react";
import { useMemo, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import type { PublicWarning, ResultFormat } from "../types";

interface FormattedResultMessageProps {
  content: string;
  format: ResultFormat;
  partial?: boolean;
  incomplete?: boolean;
  warnings?: PublicWarning[];
}

const parseJson = (content: string): unknown | undefined => {
  try {
    return JSON.parse(content);
  } catch {
    return undefined;
  }
};

export const FormattedResultMessage = ({
  content,
  partial = false,
  incomplete = false,
  warnings = [],
}: FormattedResultMessageProps) => {
  const [expanded, setExpanded] = useState(false);
  const [copied, setCopied] = useState(false);
  const parsedJson = useMemo(() => parseJson(content), [content]);
  const isJson = parsedJson !== undefined;
  const displayContent = useMemo(
    () => isJson ? JSON.stringify(parsedJson, null, 2) : content,
    [content, isJson, parsedJson],
  );
  const collapsible =
    displayContent.length > 800 || displayContent.split(/\r?\n/u).length > 5;

  const copyJson = async () => {
    if (!navigator.clipboard?.writeText) {
      return;
    }
    await navigator.clipboard.writeText(displayContent);
    setCopied(true);
  };

  return (
    <section className="formatted-result-message">
      {warnings.length > 0 && (
        <div
          className="formatted-result-message__warnings"
          role="alert"
          aria-label="结果警告"
        >
          <AlertTriangle size={16} aria-hidden="true" />
          <ul>
            {warnings.map((warning) => (
              <li key={`${warning.code}-${warning.stage}`}>{warning.message}</li>
            ))}
          </ul>
        </div>
      )}
      {(partial || incomplete) && (
        <p
          className={`formatted-result-message__state${
            incomplete ? " formatted-result-message__state--incomplete" : ""
          }`}
          role="status"
        >
          {incomplete ? "未完成预览" : "生成中"}
        </p>
      )}
      {isJson && (
        <div className="formatted-result-message__toolbar">
          <span>JSON 结果</span>
          <button type="button" onClick={() => void copyJson()}>
            {copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
            {copied ? "已复制" : "复制 JSON"}
          </button>
        </div>
      )}
      <div
        className={`formatted-result-message__content${
          collapsible && !expanded
            ? " formatted-result-message__content--collapsed"
            : ""
        }`}
        data-testid="formatted-result-content"
      >
        {isJson && (
          <pre><code>{displayContent}</code></pre>
        )}
        {!isJson && (
          <div className="formatted-result-message__markdown">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{displayContent}</ReactMarkdown>
          </div>
        )}
      </div>
      {collapsible && (
        <button
          type="button"
          className="formatted-result-message__toggle"
          aria-expanded={expanded}
          onClick={() => setExpanded((current) => !current)}
        >
          {expanded ? <ChevronUp size={15} aria-hidden="true" /> : <ChevronDown size={15} aria-hidden="true" />}
          {expanded ? "收起结果" : "展开完整结果"}
        </button>
      )}
    </section>
  );
};
