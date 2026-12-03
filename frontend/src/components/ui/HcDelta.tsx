/** A change shown with sign, triangle and colour (never colour alone). `goodWhen` says which direction is good news:
 *  headcount and joiners up, exits and attrition down. */
export function HcDelta({ value, text, goodWhen = "up" }: { value: number | null | undefined; text: string; goodWhen?: "up" | "down" | "none" }) {
  if (typeof value !== "number" || !Number.isFinite(value) || value === 0) return <span className="num text-muted">{text}</span>;
  const up = value > 0;
  const good = goodWhen === "none" ? null : goodWhen === "up" ? up : !up;
  const tone = good === null ? "text-ink" : good ? "text-positive" : "text-negative";
  return (
    <span className={`num font-medium ${tone}`}>
      <span aria-hidden="true">{up ? "▲ " : "▼ "}</span>
      {text}
    </span>
  );
}
