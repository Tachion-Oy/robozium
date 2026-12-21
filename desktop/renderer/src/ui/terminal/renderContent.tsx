import { Fragment, type ReactNode } from "react"
import {
	StreamLogItemKind,
	StreamLogRole,
	type LifecycleLogItem,
	type MessageLogItem,
	type StreamLogItem,
} from "../../log/view-model"
import { LifecyclePhase } from "../../run/run-contracts"
import { stringifyValue } from "../../log/run-log"
import { renderDemoContent } from "./demo/renderDemoContent"
import { TerminalBanner, bannerRevealText } from "./TerminalBanner"
import { TerminalCursor } from "./TerminalCursor"
import { TerminalEmphasis } from "./TerminalEmphasis"
import { TerminalMessage } from "./TerminalMessage"
import { TerminalTag } from "./TerminalTag"
import { cleanTailText, cleanText } from "./cleanText"

export const LIVE_MESSAGE_MAX_CHARS = 420
export const EXPANDED_MESSAGE_MAX_CHARS = 4_000

function cleanUnparsed(item: MessageLogItem, maxChars: number): string {
	return item.role === StreamLogRole.Script
		? cleanTailText(item.content, maxChars)
		: cleanText(item.content, maxChars)
}

function budgetedExtras(
	extra: Record<string, unknown>,
	budget: number,
): { k: string; v: string }[] {
	const out: { k: string; v: string }[] = []
	for (const [k, v] of Object.entries(extra)) {
		if (budget <= 0) break
		const value = cleanText(
			stringifyValue(v),
			Math.max(1, budget - k.length - 1),
		)
		budget -= value.length + k.length + 1
		out.push({ k, v: value })
	}
	return out
}

function renderMessageContent(
	item: MessageLogItem,
	mode: "live" | "demo",
	maxChars: number = LIVE_MESSAGE_MAX_CHARS,
): ReactNode {
	if (mode === "demo") return renderDemoContent(item)
	if (!item.parsed) {
		const text = cleanUnparsed(item, maxChars)
		if (!item.caller) return text
		return (
			<>
				<TerminalTag>{item.caller}</TerminalTag>
				{`\n${text}`}
			</>
		)
	}

	switch (item.parsed.kind) {
		case "assistant": {
			const action = cleanText(item.parsed.action, maxChars)
			let budget = maxChars - action.length
			const rationale = item.parsed.rationale
				? cleanText(item.parsed.rationale, Math.max(0, budget))
				: ""
			budget -= rationale.length
			const extras = budgetedExtras(item.parsed.extra, budget)
			return (
				<>
					<TerminalTag>{action}</TerminalTag>
					{rationale ? ` ${rationale}` : ""}
					{extras.map(({ k, v }, i) => (
						<Fragment key={`${k}-${i}`}>
							{i === 0 ? " " : "; "}
							<TerminalEmphasis>{k}</TerminalEmphasis>
							{"="}
							{v}
						</Fragment>
					))}
				</>
			)
		}
		case "user": {
			const caller = cleanText(item.parsed.caller, maxChars)
			const extras = budgetedExtras(
				item.parsed.extra,
				maxChars - caller.length,
			)
			return (
				<>
					<TerminalTag>{caller}</TerminalTag>
					{extras.map(({ k, v }, i) => (
						<Fragment key={`${k}-${i}`}>
							{i === 0 ? " " : "; "}
							<TerminalEmphasis>{k}</TerminalEmphasis>
							{"="}
							{v}
						</Fragment>
					))}
				</>
			)
		}
		case "error": {
			return cleanText(item.parsed.value, maxChars)
		}
		case "system":
			return cleanText(item.parsed.value, maxChars)
	}
}

export function messageRevealText(
	item: MessageLogItem,
	maxChars: number = LIVE_MESSAGE_MAX_CHARS,
): string {
	if (!item.parsed) {
		const text = cleanUnparsed(item, maxChars)
		if (!item.caller) return text
		return `${item.caller}\n${text}`
	}
	switch (item.parsed.kind) {
		case "assistant": {
			const action = cleanText(item.parsed.action, maxChars)
			let budget = maxChars - action.length
			const rationale = item.parsed.rationale
				? cleanText(item.parsed.rationale, Math.max(0, budget))
				: ""
			budget -= rationale.length
			const extras = budgetedExtras(item.parsed.extra, budget)
			return `${action}${rationale ? ` ${rationale}` : ""}${extras
				.map(({ k, v }, i) => `${i === 0 ? " " : "; "}${k}=${v}`)
				.join("")}`
		}
		case "user": {
			const caller = cleanText(item.parsed.caller, maxChars)
			const extras = budgetedExtras(
				item.parsed.extra,
				maxChars - caller.length,
			)
			return `${caller}${extras
				.map(({ k, v }, i) => `${i === 0 ? " " : "; "}${k}=${v}`)
				.join("")}`
		}
		case "error":
		case "system":
			return cleanText(item.parsed.value, maxChars)
	}
}

export function isMessageTruncated(item: MessageLogItem): boolean {
	return (
		messageRevealText(item, LIVE_MESSAGE_MAX_CHARS) !==
		messageRevealText(item, Number.MAX_SAFE_INTEGER)
	)
}

function lifecycleBannerTitle(item: LifecycleLogItem): string {
	return item.phase === LifecyclePhase.Stopped
		? "PROCESS STOPPED"
		: "NEW PROCESS"
}

export function lifecycleRevealText(item: LifecycleLogItem): string {
	return bannerRevealText(item.agentName, item.details)
}

export function renderLifecycleWithReveal(
	item: LifecycleLogItem,
	revealChars: number,
): ReactNode {
	return (
		<TerminalBanner
			agentName={item.agentName}
			details={item.details}
			title={lifecycleBannerTitle(item)}
			revealChars={revealChars}
		/>
	)
}

function renderLifecycleContent(item: LifecycleLogItem): ReactNode {
	switch (item.phase) {
		case LifecyclePhase.Started:
			return (
				<TerminalBanner
					agentName={item.agentName}
					details={item.details}
				/>
			)
		case LifecyclePhase.Stopped:
			return (
				<TerminalBanner
					agentName={item.agentName}
					details={item.details}
					title="PROCESS STOPPED"
				/>
			)
	}
}

export function renderContent(
	item: StreamLogItem,
	mode: "live" | "demo" = "live",
	messageOptions: MessageRenderOptions = {},
): ReactNode {
	switch (item.kind) {
		case "lifecycle":
			return renderLifecycleContent(item)
		case "message":
			return (
				<TerminalMessage
					role={item.role}
					label={item.label}
					interactive={messageOptions.interactive}
					hoverable={messageOptions.hoverable}
					expanded={messageOptions.expanded}
					onToggle={messageOptions.onToggle}>
					{renderMessageContent(
						item,
						mode,
						messageOptions.maxChars,
					)}
				</TerminalMessage>
			)
	}
}

type MessageRenderOptions = {
	maxChars?: number
	interactive?: boolean
	hoverable?: boolean
	expanded?: boolean
	onToggle?: () => void
}

export type RevealOpts = {
	reversed?: boolean
	caretVisible?: boolean
	settledCaret?: boolean
	messageOptions?: MessageRenderOptions
}

function renderSettledMessage(
	message: MessageLogItem,
	mode: "live" | "demo",
	settledCaret: boolean,
	messageOptions: MessageRenderOptions,
): ReactNode {
	const content =
		mode === "demo"
			? renderDemoContent(message)
			: renderMessageContent(message, "live", messageOptions.maxChars)
	return (
		<TerminalMessage
			role={message.role}
			label={message.label}
			interactive={messageOptions.interactive}
			hoverable={messageOptions.hoverable}
			expanded={messageOptions.expanded}
			onToggle={messageOptions.onToggle}>
			<span
				className={
					mode === "live"
						? "intro-emph intro-emph--fast"
						: "intro-emph"
				}>
				<span
					className="intro-emph__plain"
					aria-hidden="true">
					{content}
					{settledCaret ? (
						<TerminalCursor role={message.role} />
					) : null}
				</span>
				<span className="intro-emph__rich">{content}</span>
			</span>
		</TerminalMessage>
	)
}

function renderInProgressMessage(
	message: MessageLogItem,
	revealText: string,
	revealed: number,
	reversed: boolean,
	caretVisible: boolean,
): ReactNode {
	const split = reversed ? revealText.length - revealed : revealed
	const head = revealText.slice(0, split)
	const tail = revealText.slice(split)
	const caret = caretVisible ? (
		<span
			className={
				reversed
					? "term-caret--reveal term-caret--reveal-reversed"
					: "term-caret--reveal"
			}
			aria-hidden="true"
		/>
	) : null
	return (
		<TerminalMessage
			role={message.role}
			label={message.label}>
			{reversed ? (
				<span className="term-reveal-pending">{head}</span>
			) : (
				head
			)}
			{caret}
			{reversed ? (
				tail
			) : (
				<span className="term-reveal-pending">{tail}</span>
			)}
		</TerminalMessage>
	)
}

export function renderRevealItem(
	item: StreamLogItem,
	revealText: string,
	revealedChars: number,
	mode: "live" | "demo",
	opts: RevealOpts = {},
): ReactNode {
	const revealed = Math.max(0, Math.min(revealedChars, revealText.length))
	const settled = revealed >= revealText.length
	if (item.kind === StreamLogItemKind.Lifecycle) {
		return settled
			? renderLifecycleContent(item)
			: renderLifecycleWithReveal(item, revealed)
	}
	return settled
		? renderSettledMessage(
				item,
				mode,
				opts.settledCaret ?? false,
				opts.messageOptions ?? {},
			)
		: renderInProgressMessage(
				item,
				revealText,
				revealed,
				opts.reversed ?? false,
				opts.caretVisible ?? true,
			)
}
