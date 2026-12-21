import { memo, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react"
import type { RunLogItem } from "../../log/run-log"
import { isPromptUserAssistantMessage, StreamLogItemKind } from "../../log/view-model"
import { TerminalLog } from "./TerminalLog"
import {
	EXPANDED_MESSAGE_MAX_CHARS,
	LIVE_MESSAGE_MAX_CHARS,
	isMessageTruncated,
	lifecycleRevealText,
	messageRevealText,
	renderContent,
	renderRevealItem,
} from "./renderContent"

type TerminalStreamProps = {
	items: readonly RunLogItem[]
	footerStart: ReactNode
	footerEnd: ReactNode
}

const REVEAL_CHARS_PER_SECOND = 240
const LOG_PAGE_SIZE = 50

type TerminalStreamRowProps = {
	item: RunLogItem
	expanded: boolean
	latest: boolean
	animate: boolean
	onToggle: (sequence: number) => void
}

const TerminalStreamRow = memo(function TerminalStreamRow({
	item,
	expanded,
	latest,
	animate,
	onToggle,
}: TerminalStreamRowProps) {
	const [revealed, setRevealed] = useState<number | null>(0)
	const startedAt = useRef<number | null>(null)
	const previousChars = useRef(0)
	const isMessage = item.kind === StreamLogItemKind.Message
	const maxChars = expanded ? EXPANDED_MESSAGE_MAX_CHARS : LIVE_MESSAGE_MAX_CHARS
	const interactive = useMemo(() => isMessage && isMessageTruncated(item), [item, isMessage])
	const revealText = useMemo(() => {
		if (!latest) return ""
		return isMessage ? messageRevealText(item, maxChars) : lifecycleRevealText(item)
	}, [item, isMessage, latest, maxChars])
	const length = revealText.length
	const settled = revealed === null
	const typing = latest && animate && !settled && !(isMessage && isPromptUserAssistantMessage(item))

	useEffect(() => {
		if (!typing || length === 0) return
		const start = startedAt.current ?? performance.now()
		startedAt.current = start
		let frameId = 0
		const step = (now: number) => {
			const elapsed = Math.max(0, now - start)
			const chars = Math.min(length, Math.floor(elapsed * REVEAL_CHARS_PER_SECOND / 1000))
			if (chars >= length) {
				setRevealed(null)
				return
			}
			if (chars > previousChars.current) {
				previousChars.current = chars
				setRevealed(chars)
			}
			frameId = requestAnimationFrame(step)
		}
		frameId = requestAnimationFrame(step)
		return () => cancelAnimationFrame(frameId)
	}, [length, typing])

	const messageOptions = {
		maxChars,
		interactive,
		hoverable: interactive,
		expanded,
		onToggle: interactive ? () => onToggle(item.sequence) : undefined,
	}
	if (!latest) return renderContent(item, "live", messageOptions)
	return renderRevealItem(item, revealText, typing ? (revealed ?? 0) : length, "live", {
		settledCaret: isMessage,
		messageOptions,
	})
})

export function TerminalStream({ items, footerStart, footerEnd }: TerminalStreamProps): ReactNode {
	const [expandedRows, setExpandedRows] = useState<Set<number>>(() => new Set())
	const [heldPage, setHeldPage] = useState<number | null>(null)
	const [topOfPage, setTopOfPage] = useState<number | null>(null)
	const [settledThrough, setSettledThrough] = useState<number | null>(null)
	const latestSequence = items.at(-1)?.sequence ?? null

	const pageCount = Math.max(1, Math.ceil(items.length / LOG_PAGE_SIZE))
	const lastPage = pageCount - 1
	const shownPage = heldPage ?? lastPage
	const pageStart = shownPage * LOG_PAGE_SIZE
	const showPage = (next: number) => {
		setSettledThrough(latestSequence)
		setHeldPage(next === lastPage ? null : next)
		setTopOfPage(next > shownPage ? next : null)
	}

	const toggleRow = useCallback((sequence: number) => {
		setExpandedRows((rows) => {
			const next = new Set(rows)
			if (next.has(sequence)) next.delete(sequence)
			else next.add(sequence)
			return next
		})
	}, [])

	return (
		<div className="flex flex-1 min-h-0 w-full flex-col">
			<TerminalLog key={shownPage} clamp enter scrollable startAtTop={topOfPage === shownPage}>
				{items.slice(pageStart, pageStart + LOG_PAGE_SIZE).map((item) => (
					<TerminalStreamRow
						key={item.sequence}
						item={item}
						expanded={expandedRows.has(item.sequence)}
						latest={item.sequence === latestSequence}
						animate={settledThrough === null || item.sequence > settledThrough}
						onToggle={toggleRow}
					/>
				))}
			</TerminalLog>
			<div className="term-log-footer">
				{footerStart}
				{pageCount > 1 && (
					<nav className="term-log-pager" aria-label="Message log pages">
						<button type="button" className="term-msg-badge" disabled={shownPage === 0} onClick={() => showPage(shownPage - 1)}>
							<span className="term-msg-badge-label">‹ OLDER</span>
						</button>
						<span className="term-log-pager__count">PAGE {shownPage + 1} / {pageCount}</span>
						<button type="button" className="term-msg-badge" disabled={shownPage === lastPage} onClick={() => showPage(shownPage + 1)}>
							<span className="term-msg-badge-label">NEWER ›</span>
						</button>
					</nav>
				)}
				{footerEnd}
			</div>
		</div>
	)
}
