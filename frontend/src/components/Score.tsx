import { useEffect, useState } from "react";
import { fmtScore, scoreTier } from "../lib/util";

export function ScoreBadge({ score, big = false }: { score: number | null; big?: boolean }) {
  return (
    <span className={`score-badge tier-${scoreTier(score)}${big ? " big" : ""}`}>
      {fmtScore(score)}
    </span>
  );
}

// 0-10 in halves by slider, or any one-decimal value typed in.
export function ScoreInput({
  value,
  onSave,
  onClear,
  disabled = false,
}: {
  value: number | null;
  onSave: (score: number) => Promise<void> | void;
  onClear?: () => Promise<void> | void;
  disabled?: boolean;
}) {
  const [draft, setDraft] = useState<number>(value ?? 5);
  const [dirty, setDirty] = useState(false);
  useEffect(() => {
    setDraft(value ?? 5);
    setDirty(false);
  }, [value]);

  const label =
    draft === 0 ? "Didn't watch / fell asleep" : draft >= 10 ? "Greatest of all time" : null;

  return (
    <div className="score-input">
      <div className="score-row">
        <input
          type="range"
          min={0}
          max={10}
          step={0.5}
          value={draft}
          disabled={disabled}
          onChange={(e) => {
            setDraft(Number(e.target.value));
            setDirty(true);
          }}
          aria-label="Your score"
          style={{ ["--pct" as string]: `${draft * 10}%` }}
        />
        <input
          type="number"
          className="score-number"
          min={0}
          max={10}
          step={0.1}
          value={draft}
          disabled={disabled}
          onChange={(e) => {
            const v = Math.max(0, Math.min(10, Number(e.target.value)));
            setDraft(Math.round(v * 10) / 10);
            setDirty(true);
          }}
          aria-label="Your score (number)"
        />
      </div>
      <div className="score-actions">
        <span className="muted small">{label ?? (value === null ? "Not rated yet" : "")}</span>
        <div className="row">
          {onClear && value !== null && (
            <button type="button" className="btn ghost small" disabled={disabled} onClick={() => onClear()}>
              Clear
            </button>
          )}
          <button
            type="button"
            className="btn small"
            disabled={disabled || (!dirty && value !== null)}
            onClick={() => onSave(draft)}
          >
            {value === null ? "Rate" : "Update"}
          </button>
        </div>
      </div>
    </div>
  );
}
