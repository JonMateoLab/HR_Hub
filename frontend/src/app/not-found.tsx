import Link from "next/link";

export default function NotFound() {
  return (
    <div className="rounded-2xl border border-dashed border-border bg-surface px-6 py-8">
      <p className="text-body font-semibold text-ink">Page not found</p>
      <p className="mt-1 text-body text-muted">
        That address does not exist.{" "}
        <Link href="/" className="font-medium text-accent underline underline-offset-4">
          Back to HR Hub
        </Link>
      </p>
    </div>
  );
}
