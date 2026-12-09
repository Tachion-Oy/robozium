import type { ReactNode } from "react"
import { createPortal } from "react-dom"
import { AgentActivityState, AgentIndicator } from "../branding/RoboziumMark"

export function HudBusy({ busy, label, window = false, className = "", children }: {
	busy: boolean
	/** What is being waited for, read by assistive technology. */
	label: string
	/** Lay the wait over the whole window, not only this content. */
	window?: boolean
	className?: string
	children: ReactNode
}) {
	const indicator = (
		<div className={`agent-hud__busy${window ? " agent-hud__busy--window" : ""}`} role="status" aria-label={label}>
			<AgentIndicator className="agent-hud__logo--inline" agentActivityState={AgentActivityState.Working} />
		</div>
	)
	return (
		<div className={`agent-hud__busy-host ${className}`.trim()} data-busy={busy || undefined} data-window={window || undefined}>
			<div className="agent-hud__busy-content contents" inert={busy}>{children}</div>
			{busy && (window ? createPortal(indicator, document.body) : indicator)}
		</div>
	)
}
