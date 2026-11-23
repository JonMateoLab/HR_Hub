"use client";

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

/**
 * A horizontal scroller that SHOWS there is more: a soft shadow on the right edge while content is hidden on that side.
 * `className` goes on the outer box (border, radius, background); the scrolling box inside inherits its radius.
 */
export function ScrollX({ children, className = "" }: { children: ReactNode; className?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState(false);

  const check = useCallback(() => {
    const e = ref.current;
    if (e) setMore(e.scrollWidth - e.scrollLeft - e.clientWidth > 2);
  }, []);

  useEffect(() => {
    const e = ref.current;
    if (!e) return;
    check();
    const ro = new ResizeObserver(check);
    ro.observe(e);
    if (e.firstElementChild) ro.observe(e.firstElementChild);
    return () => ro.disconnect();
  }, [check]);

  return (
    <div className={`relative ${className}`}>
      <div ref={ref} onScroll={check} className="overflow-x-auto rounded-[inherit]">
        {children}
      </div>
      {more ? (
        <span
          aria-hidden="true"
          data-testid="scroll-hint"
          className="pointer-events-none absolute inset-y-0 right-0 w-8 rounded-r-[inherit]"
          style={{ background: "linear-gradient(to left, rgb(0 0 0 / 0.14), transparent)" }}
        />
      ) : null}
    </div>
  );
}
