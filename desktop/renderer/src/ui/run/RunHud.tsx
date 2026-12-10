import type { Dispatch, SetStateAction } from "react"
import type { ReplyAttachmentsModel } from "../../attachments/useReplyAttachments"
import type { UseDictationResult } from "../../dictation/useDictation"
import type { HudDisplay } from "../../hud/hud-display"
import type { RunMutations } from "../../session/useRunMutations"
import type { LayoutMode } from "../hud/HudCornerControls"
import type { AgentMessage } from "./AgentMessagePanel"
import type { HudPendingAction } from "./HudControls"
import { ReplyForm } from "./ReplyForm"
import { AgentActivityState } from "../branding/RoboziumMark"
import type { HudMessageNavigationDirection } from "./HudMessageNavigation"

type RunHudProps = {
	draft: string
	onDraftChange: Dispatch<SetStateAction<string>>
	queued: boolean
	onSubmit: () => void
	attachments: ReplyAttachmentsModel
	dictation: UseDictationResult
	layoutMode: LayoutMode
	display: HudDisplay
	awaitingInput: boolean
	focusOnOpen: boolean
	onSelect: (index: number) => void
	mutations: Pick<RunMutations, "canReply" | "replying">
	cancel: HudPendingAction
	interrupt: HudPendingAction
}

export function RunHud({
	draft,
	onDraftChange,
	queued,
	onSubmit,
	attachments,
	dictation,
	layoutMode,
	display,
	awaitingInput,
	focusOnOpen,
	onSelect,
	mutations,
	cancel,
	interrupt,
}: RunHudProps) {
	const { index, currentIndex, count } = display
	const message: AgentMessage = {
		id: display.id,
		text: display.text,
		contentType: display.contentType,
		mode: display.streaming ? "streaming" : index === currentIndex ? "current" : "history",
		working: display.working,
	}
	const targets: Record<HudMessageNavigationDirection, number> = {
		first: 0,
		previous: index - 1,
		next: index + 1,
		latest: currentIndex,
	}

	return (
		<ReplyForm
			message={message}
			layoutMode={layoutMode}
			composer={{
				draft,
				queued,
				attachments,
				canReply: mutations.canReply,
				replying: mutations.replying,
				focusOnOpen,
				onChange: onDraftChange,
				onSubmit,
			}}
			navigation={{
				agentActivityState: awaitingInput
					? AgentActivityState.AwaitingInput
					: AgentActivityState.Working,
				enabled: {
					first: index > 0,
					previous: index > 0,
					next: index < count - 1,
					latest: index !== currentIndex,
				},
				onNavigate: (direction) => onSelect(targets[direction]),
			}}
			controls={{
				dictation: {
					isRecording: dictation.isRecording,
					audioLevel: dictation.audioLevel,
					isTranscribing: dictation.isTranscribing,
					onToggle: dictation.toggle,
				},
				cancel,
				interrupt,
			}}
		/>
	)
}
