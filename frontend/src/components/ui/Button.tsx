import type { ButtonHTMLAttributes } from "react";

export function Button({ className = "", variant = "primary", ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" }) {
  const v =
    variant === "primary"
      ? "bg-accent text-on-accent hover:bg-accent-bright border-transparent"
      : "bg-surface text-ink border-border hover:bg-sunken";
  return (
    <button
      {...rest}
      className={`inline-flex h-11 items-center justify-center rounded-md border px-5 text-body font-medium transition-[transform,background-color] duration-150 active:translate-y-px active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50 ${v} ${className}`}
    />
  );
}
