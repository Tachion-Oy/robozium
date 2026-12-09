import { isTerminal } from "../run/run-contracts"
import type { RunPrompt, RunSessionState } from "../session/session-reducer"
import { streamingText, type HudMessage, type RecordedHudMessage } from "./hud-messages"

export interface HudMessageList {
	messages: readonly HudMessage[]
	indices: ReadonlyMap<string, number>
	activePromptId: string | null
}

const AGENT_WORKING_TEXT = "Agent is working..."
export const THINKING_LINE_INTERVAL_MS = 5_000
const CHARACTERS_PER_TOKEN = 4

export function thinkingLine(now: Date, model: string, reasoningChars: number | null): string {
	const line = `${now.toLocaleTimeString("en-GB")}: ${model} thinking`
	if (!reasoningChars) return line
	return `${line}, ~${Math.round(reasoningChars / CHARACTERS_PER_TOKEN).toLocaleString("en-US")} tokens`
}

export type ContentType = "plain-text" | "markdown"

export interface HudDisplay {
	id: string
	text: string
	contentType: ContentType
	streaming: boolean
	working: boolean
	index: number
	currentIndex: number
	count: number
}

export function initialMessageList(): HudMessageList {
	return { messages: [], indices: new Map(), activePromptId: null }
}

export function buildMessageList(completed: readonly RecordedHudMessage[], prompt: RunPrompt | null): HudMessageList {
	const messages: HudMessage[] = [...completed]
	let activePromptId: string | null = null
	if (prompt && prompt.text !== "") {
		const match = [...completed].reverse().find(message => message.source === "message" && message.text === prompt.text)
		activePromptId = match?.id ?? `prompt:${prompt.id}`
		if (!match) messages.push({ id: activePromptId, text: prompt.text, source: "prompt" })
	}
	return { messages, indices: new Map(messages.map((message, index) => [message.id, index])), activePromptId }
}

export function selectRunDisplay(state: RunSessionState | null): HudDisplay {
	const empty: HudDisplay = { id: "empty", text: "", contentType: "plain-text", streaming: false, working: false, index: 0, currentIndex: 0, count: 0 }
	if (!state) return empty
	const { run, hud } = state
	const { view, selectedMessageId } = hud
	const promptIndex = view.activePromptId === null ? undefined : view.indices.get(view.activePromptId)
	const live = promptIndex === undefined ? run.liveText : null
	const liveDisplay = live === null ? "" : streamingText(live)
	const working = promptIndex === undefined && !isTerminal(run.status) && (live === null ? hud.awaitingOutput : !liveDisplay.trim())
	const extra = live !== null || working
	const count = view.messages.length + (extra ? 1 : 0)
	const currentIndex = promptIndex ?? Math.max(0, count - 1)
	const selectedIndex = selectedMessageId === null ? undefined : view.indices.get(selectedMessageId)
	const index = selectedIndex ?? currentIndex
	if (index === view.messages.length && extra) {
		let id = "working"
		if (live !== null && run.streamMessage) id = `message:${run.streamMessage.id}`
		const text = [working ? AGENT_WORKING_TEXT : liveDisplay, ...hud.thinkingLines].join("\n")
		return { id, text, contentType: "plain-text", streaming: !isTerminal(run.status), working, index, currentIndex, count }
	}
	const message = view.messages[index]
	if (!message) return empty
	return {
		id: message.id, text: message.text, working: false, index, currentIndex, count,
		contentType: message.source === "script" ? "plain-text" : "markdown",
		streaming: message.id === hud.history.openScriptId && !run.prompt && !isTerminal(run.status),
	}
}
