import type { LucideIcon } from "lucide-react";

export function ToggleGroup({
  label,
  className,
  options,
  value,
  onValueChange,
  suffix = "",
}: {
  label: string;
  className: string;
  options: Record<string, LucideIcon | null>;
  value: string;
  onValueChange: (name: string) => void;
  suffix?: string;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className={className}
      data-slot="toggle-group"
    >
      {Object.entries(options).map(([name, Icon]) => (
        <button
          key={name}
          type="button"
          data-slot="toggle-group-item"
          title={name + suffix}
          aria-label={name + suffix}
          aria-pressed={name === value}
          onClick={() => onValueChange(name)}
        >
          {Icon && <Icon size={16} />}
          <span>{name}</span>
        </button>
      ))}
    </div>
  );
}
