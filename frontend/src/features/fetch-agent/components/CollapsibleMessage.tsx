import { useId, useState } from "react";

import { countCodePoints, shouldCollapseMessage } from "../utils/text";

interface CollapsibleMessageProps {
  content: string;
}

export const CollapsibleMessage = ({ content }: CollapsibleMessageProps) => {
  const [expanded, setExpanded] = useState(false);
  const contentId = useId();
  const collapsible = shouldCollapseMessage(content);

  return (
    <div className="fetch-chat-message__content fetch-chat-message__content--constrained">
      <p
        id={contentId}
        className={
          collapsible && !expanded
            ? "fetch-chat-message__text fetch-chat-message__text--wrapping fetch-chat-message__text--clamped"
            : "fetch-chat-message__text fetch-chat-message__text--wrapping"
        }
      >
        {content}
      </p>
      <div className="fetch-chat-message__footer">
        <small>{countCodePoints(content)} 个字符</small>
        {collapsible && (
          <button
            type="button"
            aria-expanded={expanded}
            aria-controls={contentId}
            onClick={() => setExpanded((value) => !value)}
          >
            {expanded ? "收起" : "展开"}
          </button>
        )}
      </div>
    </div>
  );
};
