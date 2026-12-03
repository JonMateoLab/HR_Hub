/**
 * The house signature, set in type (ADR-0053).
 *
 * Deliberately NOT the logotype: no image file, no reproduction of the official mark, just the name set in the portal's
 * own font with the greater-than in the corporate purple, which is also the portal's accent. A tool that is read in a
 * meeting has to look like it belongs to the house; copying the logo into a local tool would be the other problem.
 */
export function Wordmark({ className = "" }: { className?: string }) {
  return (
    <span className={`select-none whitespace-nowrap text-body font-semibold lowercase tracking-tight text-ink ${className}`}>
      accenture
      <span aria-hidden="true" className="ml-0.5 font-bold text-accent">
        &gt;
      </span>
    </span>
  );
}
