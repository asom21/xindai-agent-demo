type VisibleThinkingLevel = "low" | "high";

interface ThinkingSelectorProps {
  value: VisibleThinkingLevel;
  onChange: (value: VisibleThinkingLevel) => void;
  disabled?: boolean;
}

const LEVELS: ReadonlyArray<{ value: VisibleThinkingLevel; label: string }> = [
  { value: "low", label: "普通思考" },
  { value: "high", label: "深度思考" },
];

export const ThinkingSelector = ({
  value,
  onChange,
  disabled = false,
}: ThinkingSelectorProps) => (
  <fieldset className="thinking-selector">
    <legend>思考深度</legend>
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
    <p>应用于本次请求的所有模型 Run，不切换模型</p>
  </fieldset>
);
