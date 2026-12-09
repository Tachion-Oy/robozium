import type { ReactNode } from "react"

export enum AgentActivityState {
	Working = "working",
	AwaitingInput = "awaiting-input",
}

export function RoboziumMark(): ReactNode {
	return <span className="robozium-mark" aria-hidden="true" />
}

export function AgentIndicator({ className, agentActivityState }: {
	className: string
	agentActivityState: AgentActivityState | null
}): ReactNode {
	return (
		<span className={`agent-hud__logo ${className}`} data-agent-state={agentActivityState ?? undefined} aria-hidden="true">
			<RoboziumMark />
			<span className="agent-hud__logo-pulse"><RoboziumMark /></span>
		</span>
	)
}
