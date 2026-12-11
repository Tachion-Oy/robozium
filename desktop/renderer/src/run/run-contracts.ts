export const RunFrameKind = {
	Message: "message",
	MessageDelta: "message_delta",
	ScriptOutput: "script_output",
	Lifecycle: "run_lifecycle",
	LlmCall: "llm_call",
	LlmRetry: "llm_retry",
	LlmProgress: "llm_progress",
	RuntimeNotice: "runtime_notice",
} as const

export enum MessageRole {
	Assistant = "assistant",
	User = "user",
	System = "system",
	Error = "error",
}

export enum UserMessageKind {
	Notification = "user_notification",
	Prompt = "user_prompt",
}

export enum RuntimeLevel {
	Debug = "debug",
	Info = "info",
	Warning = "warning",
	Error = "error",
}

export enum LifecyclePhase {
	Started = "started",
	Stopped = "stopped",
}
export enum LifecycleStatus {
	Running = "running",
	Completed = "completed",
	Failed = "failed",
	Cancelled = "cancelled",
}
export const LIFECYCLE_DETAIL_KEYS = [
	"parent_agent_name", "status", "api_name", "model_name", "max_context_tokens", "temperature",
] as const
export type LifecycleDetails = Readonly<Partial<Record<typeof LIFECYCLE_DETAIL_KEYS[number], string | number | null>>>

export enum RunStatus {
	Queued = "queued",
	Running = "running",
	AwaitingUserInput = "awaiting_user_input",
	Cancelling = "cancelling",
	Completed = "completed",
	Failed = "failed",
	Cancelled = "cancelled",
}
export const runLabels: Record<RunStatus, string> = {
	[RunStatus.Queued]: "Queued",
	[RunStatus.Running]: "Running",
	[RunStatus.AwaitingUserInput]: "Awaiting input",
	[RunStatus.Cancelling]: "Cancelling",
	[RunStatus.Completed]: "Completed",
	[RunStatus.Failed]: "Failed",
	[RunStatus.Cancelled]: "Cancelled",
}

export function isTerminal(status: RunStatus): boolean {
	return status === RunStatus.Completed || status === RunStatus.Failed || status === RunStatus.Cancelled
}

export type RunFrame = { sequence: number } & (
	| {
		type: typeof RunFrameKind.Message; id: string | null; role: MessageRole; content: string; kind: string | null; caller: string | null
		hiddenFromAgent: boolean
	}
	| { type: typeof RunFrameKind.MessageDelta; id: string; delta: string; chunk: number; agent: string }
	| { type: typeof RunFrameKind.LlmCall; started: boolean }
	| { type: typeof RunFrameKind.LlmRetry; agent: string }
	| { type: typeof RunFrameKind.LlmProgress; reasoningChars: number }
	| { type: typeof RunFrameKind.RuntimeNotice; agent: string; level: RuntimeLevel; message: string }
	| { type: typeof RunFrameKind.ScriptOutput; content: string; caller: string | null }
	| {
		type: typeof RunFrameKind.Lifecycle
		phase: LifecyclePhase
		agent: string
		status: LifecycleStatus | null
		details: LifecycleDetails
	}
)
export type RunDelta = Extract<RunFrame, { type: typeof RunFrameKind.MessageDelta }>
export type RunProgress = Extract<RunFrame, { type: typeof RunFrameKind.LlmProgress }>
export type RunCall = Extract<RunFrame, { type: typeof RunFrameKind.LlmCall }>
export type RunRecord = Exclude<RunFrame, RunDelta | RunProgress | RunCall>
export interface ContextUse {
	tokens: number
	window: number
}
export interface RunView {
	project: string
	status: RunStatus
	context: ContextUse
	frames: RunFrame[]
	promptId: string | null
	prompt: string | null
	error: string | null
}
