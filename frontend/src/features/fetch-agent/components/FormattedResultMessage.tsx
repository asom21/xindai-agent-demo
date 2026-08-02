import { Check, ChevronDown, ChevronUp, Copy } from "lucide-react";
import { useMemo, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import type { ResultFormat } from "../types";

interface FormattedResultMessageProps {
  content: string;
  format: ResultFormat;
  partial?: boolean;
  incomplete?: boolean;
}

const formatJson = (content: string): string => {
  try {
    return JSON.stringify(JSON.parse(content), null, 2);
  } catch {
    return content;
  }
};

export const FormattedResultMessage = ({
  content,
  format,
  partial = false,
  incomplete = false,
}: FormattedResultMessageProps) => {
  const [expanded, setExpanded] = useState(false);
  const [copied, setCopied] = useState(false);
  const displayContent = useMemo(
    () => (format === "json" ? formatJson(content) : content),
    [content, format],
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
      {format === "json" && (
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
        {format === "json" && (
          <pre><code>{displayContent}</code></pre>
        )}
        {format === "markdown" && (
          <div className="formatted-result-message__markdown">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{displayContent}</ReactMarkdown>
          </div>
        )}
        {format === "text" && (
          <p className="formatted-result-message__text">{displayContent}</p>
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
