import { useMemo, type ReactNode } from "react"
import { TerminalBackdrop } from "../terminal/TerminalBackdrop"
import { TerminalStream } from "../terminal/TerminalStream"
import { PlaceholderLog } from "../terminal/demo/DemoLog"
import { selectLogItems } from "../../log/run-log"
import type { ContextUse, RunRecord } from "../../run/run-contracts"

type MessageLogProps = {
	active: boolean
	events: readonly RunRecord[]
	context: ContextUse | null
	runSelector: ReactNode
}

function thousands(tokens: number): string {
	return `${Math.round(tokens / 1000)}K`
}

export function MessageLog({ active, events, context, runSelector }: MessageLogProps) {
	const items = useMemo(() => selectLogItems(events), [events])
	let contextUse: ReactNode = null
	if (context) {
		const percent = Math.round(context.tokens / context.window * 100)
		contextUse = <span className="term-log-context">{`CONTEXT ${thousands(context.tokens)} / ${thousands(context.window)} (${percent}%)`}</span>
	}
	let content = <TerminalStream items={items} footerStart={runSelector} footerEnd={contextUse} />
	if (!active) {
		content = <div className="flex flex-1 min-h-0 w-full flex-col">
			<PlaceholderLog scrollable command="START AN AGENT TO SEE THE LIVE MESSAGES !" />
			<div className="term-log-footer">{runSelector}</div>
		</div>
	}
	return (
		<section id="message-log" aria-label="Message log" className="message-log" data-live={active || undefined}>
			<TerminalBackdrop title={!active} version>{content}</TerminalBackdrop>
		</section>
	)
}
