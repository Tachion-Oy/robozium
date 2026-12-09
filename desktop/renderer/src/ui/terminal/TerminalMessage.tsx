import type { KeyboardEvent, ReactNode } from "react";
import { logRoleToRowLabel, StreamLogRole } from "../../log/view-model";

type TerminalMessageProps = {
  role: StreamLogRole;
  children: ReactNode;
  label?: string;
  interactive?: boolean;
  hoverable?: boolean;
  expanded?: boolean;
  onToggle?: () => void;
};

export function TerminalMessage({
  role,
  children,
  label,
  interactive = false,
  hoverable = false,
  expanded = false,
  onToggle,
}: TerminalMessageProps) {
  const text = label ?? logRoleToRowLabel[role];
  const isExpandable = interactive && onToggle !== undefined;
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!isExpandable) return;
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    onToggle();
  };

  return (
    <div
      className={`term-msg grid grid-cols-[4.75rem_1fr] gap-x-[0.9rem] items-baseline mt-[1.1rem] first:mt-0${
        isExpandable ? " term-msg--interactive" : ""
      }${hoverable ? " term-msg--hoverable" : ""}${
        isExpandable && expanded ? " term-msg--expanded" : ""
      }${isExpandable && !expanded ? " term-msg--collapsed" : ""}`}
      data-role={role}
      role={isExpandable ? "button" : undefined}
      tabIndex={isExpandable ? 0 : undefined}
      aria-expanded={isExpandable ? expanded : undefined}
      onClick={isExpandable ? onToggle : undefined}
      onKeyDown={isExpandable ? onKeyDown : undefined}
    >
      <span className="term-msg-badge">
        <span className="term-msg-badge-label">{text}</span>
      </span>
      <div className="term-msg-content">{children}</div>
    </div>
  );
}
