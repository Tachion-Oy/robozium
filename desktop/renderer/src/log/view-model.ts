import type { LifecycleStatus, LifecyclePhase } from "../run/run-contracts"
import type { ParsedMessageContent } from "./normalize"

export enum StreamLogRole {
	Agent = "agent",
	Tool = "tool",
	Script = "script",
	Error = "error",
	System = "system",
	Lifecycle = "lifecycle",
}

export const logRoleToCaret: Record<
	StreamLogRole,
	"agent" | "tool" | "error"
> = {
	[StreamLogRole.Agent]: "agent",
	[StreamLogRole.System]: "agent",
	[StreamLogRole.Lifecycle]: "agent",
	[StreamLogRole.Tool]: "tool",
	[StreamLogRole.Script]: "tool",
	[StreamLogRole.Error]: "error",
}

export const logRoleToRowLabel: Record<StreamLogRole, string> = {
	[StreamLogRole.Agent]: "AGENT",
	[StreamLogRole.Tool]: "TOOL",
	[StreamLogRole.Script]: "SCRIPT",
	[StreamLogRole.Error]: "ERROR",
	[StreamLogRole.System]: "SYSTEM",
	[StreamLogRole.Lifecycle]: "LIFECYCLE",
}

export enum StreamLogItemKind {
	Message = "message",
	Lifecycle = "lifecycle",
}

export type LifecycleStartedLogItem = {
	kind: StreamLogItemKind.Lifecycle
	role: StreamLogRole.Lifecycle
	phase: typeof LifecyclePhase.Started
	agentName: string
	details: Record<string, string>
}

export type LifecycleStoppedLogItem = {
	kind: StreamLogItemKind.Lifecycle
	role: StreamLogRole.Lifecycle
	phase: typeof LifecyclePhase.Stopped
	agentName: string
	status: LifecycleStatus | null
	details: Record<string, string>
}

export type ContentType = "plain-text" | "markdown"

export type MessageLogItem = {
	kind: StreamLogItemKind.Message
	role: StreamLogRole
	content: string
	hudContent?: { text: string; contentType: ContentType }
	label?: string
	parsed?: ParsedMessageContent
	messageKind?: string
	caller?: string | null
}

export const PROMPT_USER_ACTION = "prompt_user" as const

export function isPromptUserAssistantMessage(item: MessageLogItem): boolean {
	return (
		item.parsed?.kind === "assistant" &&
		item.parsed.action === PROMPT_USER_ACTION
	)
}

export type LifecycleLogItem = LifecycleStartedLogItem | LifecycleStoppedLogItem

export type StreamLogItem = LifecycleLogItem | MessageLogItem
