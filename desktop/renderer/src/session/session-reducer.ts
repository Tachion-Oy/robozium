import {
	isTerminal, RunFrameKind, RunStatus, type ContextUse, type RunCall, type RunDelta, type RunProgress, type RunRecord, type RunView,
} from "../run/run-contracts"
import type { RunUpdate } from "../run/run-updates"
import { initialHistory, updateHudHistory, type HudHistory } from "../hud/hud-history"
import { messageText } from "../hud/hud-messages"
import { buildMessageList, initialMessageList, selectRunDisplay, thinkingLine, type HudMessageList } from "../hud/hud-display"

export interface RunPrompt {
	id: string
	text: string
}

export interface RunState {
	runId: string
	project: string
	status: RunStatus
	context: ContextUse | null
	prompt: RunPrompt | null
	events: readonly RunRecord[]
	completedMessageIds: ReadonlySet<string>
	retrySequences: ReadonlyMap<string, number>
	streamSequence: number
	streamMessage: Pick<RunDelta, "id" | "agent" | "chunk" | "sequence"> | null
	liveText: string | null
	error: string
	unavailable: boolean
	synchronized: boolean
	acknowledgedPrompts: ReadonlySet<string>
}

export interface HudState {
	history: HudHistory
	view: HudMessageList
	selectedMessageId: string | null
	awaitingOutput: boolean
	reasoning: { chars: number; sequence: number } | null
	thinking: boolean
	thinkingLines: readonly string[]
}

export interface RunSessionState {
	run: RunState
	hud: HudState
}

type RunAction = RunUpdate
	| { type: "replied"; promptId: string }
	| { type: "retry" }
	| { type: "tick"; now: Date; model: string }

export type RunSessionAction = RunAction
	| { type: "open"; runId: string; project: string }
	| { type: "close" }
	| { type: "select"; index: number }

interface SettledLiveText {
	live: string | null
	discarded: boolean
}

function initialSession(runId: string, project: string): RunSessionState {
	return {
		run: {
			runId, project, status: RunStatus.Queued, context: null, prompt: null, events: [],
			completedMessageIds: new Set(), retrySequences: new Map(),
			streamSequence: -1, streamMessage: null, liveText: null, error: "", unavailable: false,
			synchronized: false, acknowledgedPrompts: new Set(),
		},
		hud: {
			history: initialHistory(), view: initialMessageList(), selectedMessageId: null, awaitingOutput: true,
			reasoning: null, thinking: false, thinkingLines: [],
		},
	}
}

function recordEvents(state: RunState, events: readonly RunRecord[], added: readonly RunRecord[]): RunState {
	let completedMessageIds: Set<string> | null = null
	let retrySequences: Map<string, number> | null = null
	let streamMessage = state.streamMessage
	for (const event of added) {
		if (event.type === RunFrameKind.Message && event.id !== null) {
			if (!state.completedMessageIds.has(event.id)) {
				completedMessageIds ??= new Set(state.completedMessageIds)
				completedMessageIds.add(event.id)
			}
		}
		if (event.type === RunFrameKind.LlmRetry) {
			retrySequences ??= new Map(state.retrySequences)
			retrySequences.set(event.agent, Math.max(retrySequences.get(event.agent) ?? -1, event.sequence))
			if (streamMessage?.agent === event.agent && event.sequence >= streamMessage.sequence) streamMessage = null
		}
	}
	return {
		...state, events, streamMessage,
		completedMessageIds: completedMessageIds ?? state.completedMessageIds,
		retrySequences: retrySequences ?? state.retrySequences,
	}
}

function mergeEvents(state: RunState, incoming: readonly RunRecord[]): RunState {
	const event = incoming.length === 1 ? incoming[0] : null
	if (event && event.sequence > (state.events.at(-1)?.sequence ?? -1)) {
		return recordEvents(state, [...state.events, event], [event])
	}
	const known = new Set(state.events.map(item => item.sequence))
	const added: RunRecord[] = []
	for (const item of incoming) {
		if (known.has(item.sequence)) continue
		known.add(item.sequence)
		added.push(item)
	}
	if (added.length === 0) return state
	const events = [...state.events, ...added].sort((a, b) => a.sequence - b.sequence)
	return recordEvents(state, events, added)
}

function updateHistoryAndView(state: RunSessionState, run: RunState, breakAfter: number | null): HudState {
	const hud = state.hud
	const history = updateHudHistory(hud.history, state.run.events, run.events, breakAfter)
	if (history.messages === hud.history.messages && run.prompt === state.run.prompt) return { ...hud, history }
	return { ...hud, history, view: buildMessageList(history.messages, run.prompt) }
}

function applyDelta(state: RunSessionState, frame: RunDelta): RunSessionState {
	const previous = state.run
	const stream = previous.streamMessage
	const run = { ...previous, streamSequence: Math.max(previous.streamSequence, frame.sequence) }
	const duplicateChunk = stream?.id === frame.id && frame.chunk <= stream.chunk
	if (frame.sequence <= previous.streamSequence || duplicateChunk || previous.completedMessageIds.has(frame.id)
		|| frame.sequence <= (previous.retrySequences.get(frame.agent) ?? -1)) return { run, hud: state.hud }
	let liveText = frame.delta
	let breakAfter: number | null = frame.sequence
	if (previous.liveText !== null && stream?.id === frame.id) {
		liveText = previous.liveText + frame.delta
		breakAfter = null
	}
	const accepted = { ...run, liveText, streamMessage: { id: frame.id, agent: frame.agent, chunk: frame.chunk, sequence: frame.sequence } }
	const hud = updateHistoryAndView(state, accepted, breakAfter)
	return { run: accepted, hud: { ...hud, awaitingOutput: false, thinking: false } }
}

function applyCall(state: RunSessionState, frame: RunCall): RunSessionState {
	if (frame.sequence <= state.run.streamSequence) return { run: state.run, hud: state.hud }
	return { run: { ...state.run, streamSequence: frame.sequence }, hud: { ...state.hud, thinking: frame.started } }
}

function applyProgress(state: RunSessionState, frame: RunProgress): RunSessionState {
	if (frame.sequence <= state.run.streamSequence) return { run: state.run, hud: state.hud }
	return {
		run: { ...state.run, streamSequence: frame.sequence },
		hud: { ...state.hud, reasoning: { chars: frame.reasoningChars, sequence: frame.sequence } },
	}
}

function settleLiveText(state: RunSessionState, events: readonly RunRecord[]): SettledLiveText {
	const live = state.run.liveText
	const stream = state.run.streamMessage
	if (live === null || stream === null) return { live, discarded: false }
	for (const event of events) {
		if (event.sequence < stream.sequence) continue
		switch (event.type) {
			case RunFrameKind.LlmRetry:
				if (event.agent === stream.agent) return { live: null, discarded: true }
				break
			case RunFrameKind.ScriptOutput:
				return { live: null, discarded: false }
			case RunFrameKind.Message:
				if (messageText(event) !== null) return { live: null, discarded: false }
				break
		}
	}
	return { live, discarded: false }
}

function settleReasoning(reasoning: HudState["reasoning"], events: readonly RunRecord[]): HudState["reasoning"] {
	if (!reasoning) return null
	const ended = events.some(event => event.sequence > reasoning.sequence
		&& (event.type === RunFrameKind.Message || event.type === RunFrameKind.ScriptOutput || event.type === RunFrameKind.LlmRetry))
	return ended ? null : reasoning
}

function applyRecords(
	state: RunSessionState, run: RunState, received: readonly RunRecord[], breakAfter: number | null, settled: SettledLiveText,
): RunSessionState {
	const hud = updateHistoryAndView(state, run, breakAfter)
	const newOutput = hud.history.messages.at(-1)?.id !== state.hud.history.messages.at(-1)?.id
	const awaitingOutput = !newOutput && !run.prompt && (state.hud.awaitingOutput || settled.discarded)
	const reasoning = settleReasoning(state.hud.reasoning, received)
	const thinking = !isTerminal(run.status) && (hud.thinking || settled.discarded)
	return { run: { ...run, liveText: settled.live }, hud: { ...hud, reasoning, awaitingOutput, thinking } }
}

function applyRecord(state: RunSessionState, frame: RunRecord): RunSessionState {
	const merged = mergeEvents(state.run, [frame])
	const run = { ...merged, streamSequence: Math.max(state.run.streamSequence, frame.sequence) }
	return applyRecords(state, run, [frame], null, settleLiveText(state, [frame]))
}

function snapshotPrompt(previous: RunPrompt | null, view: RunView): RunPrompt | null {
	if (isTerminal(view.status) || view.promptId === null || view.prompt === null) return null
	if (previous?.id === view.promptId) {
		return previous.text === view.prompt ? previous : { ...previous, text: view.prompt }
	}
	return { id: view.promptId, text: view.prompt }
}

function applySnapshot(state: RunSessionState, view: RunView): RunSessionState {
	const previous = state.run
	const received = view.frames.filter(frame => frame.type !== RunFrameKind.MessageDelta
		&& frame.type !== RunFrameKind.LlmProgress && frame.type !== RunFrameKind.LlmCall)
	const merged = mergeEvents(previous, received)
	const answered = view.promptId !== null && previous.acknowledgedPrompts.has(view.promptId)
	const run: RunState = {
		...merged, synchronized: true, error: view.error ?? previous.error, context: view.context,
		status: answered && view.status === RunStatus.AwaitingUserInput ? RunStatus.Running : view.status,
		prompt: answered ? null : snapshotPrompt(previous.prompt, view),
	}
	let breakAfter: number | null = null
	if (run.prompt && run.prompt.id !== previous.prompt?.id) {
		if (received.length > 0) breakAfter = received.reduce((sequence, event) => Math.max(sequence, event.sequence), -1)
		else breakAfter = Math.max(merged.events.at(-1)?.sequence ?? -1, previous.streamSequence)
	}
	const settled = run.prompt ? { live: null, discarded: false } : settleLiveText(state, received)
	return applyRecords(state, run, received, breakAfter, settled)
}

function applyReply(state: RunSessionState, promptId: string): RunSessionState {
	const previous = state.run
	const run: RunState = {
		...previous,
		acknowledgedPrompts: new Set([...previous.acknowledgedPrompts, promptId]),
		prompt: previous.prompt?.id === promptId ? null : previous.prompt,
		status: previous.status === RunStatus.AwaitingUserInput ? RunStatus.Running : previous.status,
	}
	return { run, hud: { ...updateHistoryAndView(state, run, null), awaitingOutput: true, thinking: false } }
}

function applyTick(state: RunSessionState, now: Date, model: string): RunSessionState {
	const hud = state.hud
	if (!hud.thinking) return { run: state.run, hud }
	const line = thinkingLine(now, model, hud.reasoning?.chars ?? null)
	return { run: state.run, hud: { ...hud, thinkingLines: [...hud.thinkingLines, line] } }
}

function selectMessage(state: RunSessionState, index: number): RunSessionState {
	const current = selectRunDisplay(state).currentIndex
	const selectedMessageId = index === current ? null : state.hud.view.messages[index]?.id ?? null
	return { run: state.run, hud: { ...state.hud, selectedMessageId } }
}

function applyRunAction(state: RunSessionState, action: RunAction): RunSessionState {
	switch (action.type) {
		case "error":
			return { run: { ...state.run, synchronized: false, error: action.message, unavailable: action.unavailable }, hud: state.hud }
		case "retry":
			return { run: { ...state.run, synchronized: false, error: "", unavailable: false }, hud: state.hud }
		case "replied":
			return applyReply(state, action.promptId)
		case "snapshot":
			return applySnapshot(state, action.view)
		case "tick":
			return applyTick(state, action.now, action.model)
		case "frame":
			if (action.frame.type === RunFrameKind.MessageDelta) return applyDelta(state, action.frame)
			if (action.frame.type === RunFrameKind.LlmProgress) return applyProgress(state, action.frame)
			if (action.frame.type === RunFrameKind.LlmCall) return applyCall(state, action.frame)
			return applyRecord(state, action.frame)
	}
}

function dropStaleThinkingLines(state: RunSessionState): RunSessionState {
	if (state.hud.thinkingLines.length === 0 || state.hud.thinking) return state
	return { run: state.run, hud: { ...state.hud, thinkingLines: [] } }
}

export function reduceRunSession(state: RunSessionState | null, action: RunSessionAction): RunSessionState | null {
	if (action.type === "open") return initialSession(action.runId, action.project)
	if (action.type === "close") return null
	if (!state) return state
	if (action.type === "select") return selectMessage(state, action.index)
	return dropStaleThinkingLines(applyRunAction(state, action))
}
