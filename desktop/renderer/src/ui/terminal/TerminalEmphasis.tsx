import type { ReactNode } from "react";

export function TerminalEmphasis({ children }: { children: ReactNode }) {
  return <span className="term-emph">{children}</span>;
}
