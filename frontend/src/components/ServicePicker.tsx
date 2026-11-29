import { SERVICES } from "../lib/services";

// Toggle chips for the streaming services a party can watch on.
export default function ServicePicker({
  value,
  onChange,
}: {
  value: string[];
  onChange: (next: string[]) => void;
}) {
  return (
    <div className="chips" role="group" aria-label="Streaming services">
      {SERVICES.map((s) => {
        const on = value.includes(s.key);
        return (
          <button
            key={s.key}
            type="button"
            className={`chip${on ? " on" : ""}`}
            aria-pressed={on}
            style={{ ["--chip" as string]: s.color }}
            onClick={() => onChange(on ? value.filter((k) => k !== s.key) : [...value, s.key])}
          >
            <span className="dot" aria-hidden />
            {s.label}
          </button>
        );
      })}
    </div>
  );
}
