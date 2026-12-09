import type { ReactNode } from "react";

export function TerminalTag({ children }: { children: ReactNode }) {
  return (
    <span className="term-tag">
      <span className="term-tag-label">{children}</span>
    </span>
  );
}
