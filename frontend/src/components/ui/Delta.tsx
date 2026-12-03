import { kusd, pp } from "@/lib/format";
import type { GoalSource } from "@/lib/types";
import { GOAL_SOURCE_HELP, GOAL_SOURCE_LABEL } from "@/lib/format";
import { Hint } from "./Hint";

/** A variation: sign + triangle + colour, never colour alone. `estimate` marks figures that are not exact. */
export function Delta({ value, unit = "pp", estimate = false }: { value: number | null | undefined; unit?: "pp" | "kusd"; estimate?: boolean }) {
  const f = unit === "pp" ? pp(value) : kusd(value);
  if (!f.defined) return <span className="text-muted">{f.text}</span>;
  const tone = f.negative ? "text-negative" : f.positive ? "text-positive" : "text-ink";
  return (
    <span className={`num font-medium ${tone}`}>
      <span aria-hidden="true">{f.negative ? "▼ " : f.positive ? "▲ " : ""}</span>
      {f.text}
      {estimate ? (
        <span className="ml-0.5 font-normal text-muted" title="Estimate, not the exact value from the source" aria-label="estimate">
          ~
        </span>
      ) : null}
    </span>
  );
}

/** Which goal a figure was compared with: official, dynamic (an estimate below service level) or none. */
export function GoalBadge({ source }: { source: GoalSource }) {
  const tone =
    source === "official"
      ? "border-hairline text-muted"
      : source === "dynamic"
        ? "border-hairline text-muted"
        : "border-status-mid text-status-mid";
  return (
    <span className="inline-flex items-center gap-1">
      <span className={`rounded-sm border px-1 py-px text-[0.6875rem] ${tone}`} data-testid="goal-source">
        {GOAL_SOURCE_LABEL[source]}
        {source === "dynamic" ? " ~" : ""}
      </span>
      <Hint text={GOAL_SOURCE_HELP[source]} label="Origin of the target" />
    </span>
  );
}
