import type { KeyboardEvent } from "react";
import { BrainCircuit, Send, Square } from "lucide-react";

import { countCodePoints } from "../utils/text";

interface ChatComposerProps {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  onCancel: () => void;
  canSend: boolean;
  running: boolean;
  thinkingLevel: "low" | "high";
  onThinkingChange: (level: "low" | "high") => void;
}

export const ChatComposer = ({
  value,
  onChange,
  onSend,
  onCancel,
  canSend,
  running,
  thinkingLevel,
  onThinkingChange,
}: ChatComposerProps) => {
  const charCount = countCodePoints(value);
  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (
      event.key !== "Enter" ||
      event.shiftKey ||
      event.nativeEvent.isComposing
    ) {
      return;
    }
    event.preventDefault();
    if (canSend) {
      onSend();
    }
  };

  return (
    <div className="fetch-agent-composer" aria-label="消息输入容器">
      <textarea
        aria-label="消息输入"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={onKeyDown}
        placeholder="提交材料或描述需要提取的信息"
        disabled={running}
        rows={3}
      />
      <div className="fetch-agent-composer__footer">
        <button
          type="button"
          className="fetch-agent-composer__thinking"
          aria-pressed={thinkingLevel === "high"}
          disabled={running}
          onClick={() => onThinkingChange(thinkingLevel === "high" ? "low" : "high")}
        >
          <BrainCircuit size={16} aria-hidden="true" />
          深度思考
        </button>
        <div className="fetch-agent-composer__actions">
          <small>{charCount} 个字符</small>
          {running ? (
            <button
              type="button"
              className="fetch-agent-composer__command fetch-agent-composer__stop"
              aria-label="停止"
              title="停止"
              onClick={onCancel}
            >
              <Square size={15} fill="currentColor" aria-hidden="true" />
            </button>
          ) : (
            <button
              type="button"
              className="fetch-agent-composer__command"
              aria-label="发送"
              title="发送"
              onClick={onSend}
              disabled={!canSend}
            >
              <Send size={17} aria-hidden="true" />
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
