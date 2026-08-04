import { useState } from "react";
import { Check, ChevronDown, Clipboard, GitBranch } from "lucide-react";

import type { FetchDecision } from "../types";

interface DecisionCardProps {
  decision: FetchDecision;
  defaultOpen?: boolean;
  className?: string;
}

const decisionSummary = (decision: FetchDecision): {
  primary: string;
  secondary: string;
} => ({
  primary: decision.intent.document_type,
  secondary: decision.intent.tag || "tag 为空",
});

export const DecisionCard = ({
  decision,
  defaultOpen = false,
  className = "",
}: DecisionCardProps) => {
  const [open, setOpen] = useState(defaultOpen);
  const [copied, setCopied] = useState(false);
  const summary = decisionSummary(decision);
  const serialized = JSON.stringify(decision, null, 2);

  const copyDecision = async () => {
    await navigator.clipboard.writeText(serialized);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1_600);
  };

  return (
    <section
      className={`decision-card${className ? ` ${className}` : ""}`}
      aria-label="意图识别结果"
    >
      <button
        type="button"
        className="decision-card__toggle"
        aria-expanded={open}
        onClick={() => setOpen((current) => !current)}
      >
        <span className="decision-card__icon" aria-hidden="true">
          <GitBranch size={17} />
        </span>
        <span className="decision-card__heading">
          <small>Run 1</small>
          <strong>意图识别结果</strong>
        </span>
        <span className="decision-card__summary">
          <strong>{summary.primary}</strong>
          <small>{summary.secondary}</small>
        </span>
        <ChevronDown
          className="decision-card__chevron"
          size={17}
          aria-hidden="true"
        />
      </button>
      {open && (
        <div className="decision-card__content">
          <div className="decision-card__actions">
            <span>完整 Run1 JSON</span>
            <button type="button" onClick={() => void copyDecision()}>
              {copied ? <Check size={15} /> : <Clipboard size={15} />}
              {copied ? "已复制" : "复制 Run1 JSON"}
            </button>
          </div>
          <pre><code>{serialized}</code></pre>
        </div>
      )}
    </section>
  );
};
