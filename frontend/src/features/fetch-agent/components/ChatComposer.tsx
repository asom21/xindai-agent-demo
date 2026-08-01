import type { KeyboardEvent } from "react";
import { Send, Square } from "lucide-react";

interface ChatComposerProps {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  onCancel: () => void;
  canSend: boolean;
  running: boolean;
}

export const ChatComposer = ({
  value,
  onChange,
  onSend,
  onCancel,
  canSend,
  running,
}: ChatComposerProps) => {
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
        placeholder="描述需要从当前材料中提取的信息"
        disabled={running}
        rows={3}
      />
      {running ? (
        <button type="button" className="fetch-agent-composer__stop" onClick={onCancel}>
          <Square size={16} fill="currentColor" aria-hidden="true" />
          停止
        </button>
      ) : (
        <button type="button" onClick={onSend} disabled={!canSend}>
          <Send size={18} aria-hidden="true" />
          发送
        </button>
      )}
    </div>
  );
};
