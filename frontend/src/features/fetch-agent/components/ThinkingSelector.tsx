import type { ThinkingLevel } from "../types";

interface ThinkingSelectorProps {
  value: ThinkingLevel;
  onChange: (value: ThinkingLevel) => void;
  disabled?: boolean;
}

const LEVELS: ReadonlyArray<{ value: ThinkingLevel; label: string }> = [
  { value: "off", label: "关闭" },
  { value: "low", label: "低" },
  { value: "medium", label: "中" },
  { value: "high", label: "高" },
];

export const ThinkingSelector = ({
  value,
  onChange,
  disabled = false,
}: ThinkingSelectorProps) => (
  <fieldset className="thinking-selector">
    <legend>Thinking 强度</legend>
    <div className="thinking-selector__segments">
      {LEVELS.map((level) => (
        <button
          key={level.value}
          type="button"
          aria-pressed={value === level.value}
          onClick={() => onChange(level.value)}
          disabled={disabled}
        >
          {level.label}
        </button>
      ))}
    </div>
    <p>影响本次两个 Run，不切换模型</p>
  </fieldset>
);
