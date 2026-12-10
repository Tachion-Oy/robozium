import type { SubmitEventHandler } from "react"
import { useDropzone } from "react-dropzone"
import {
	REPLY_ATTACHMENT_LIMIT,
	REPLY_ATTACHMENT_MAX_BYTES,
	type ReplyAttachmentsModel,
} from "../../attachments/useReplyAttachments"
import {
	AgentMessagePanel,
	type AgentMessage,
} from "./AgentMessagePanel"
import {
	HudControls,
	type HudControlModel,
} from "./HudControls"
import type { LayoutMode } from "../hud/HudCornerControls"
import type { HudMessageNavigationModel } from "./HudMessageNavigation"
import { ReplyEditor } from "./ReplyEditor"

export type ReplyComposerModel = {
	draft: string
	queued: boolean
	attachments: ReplyAttachmentsModel
	canReply: boolean
	replying: boolean
	focusOnOpen?: boolean
	onChange: (value: string) => void
	onSubmit: () => void
}

type ReplyFormProps = {
	message: AgentMessage
	composer: ReplyComposerModel
	navigation: HudMessageNavigationModel
	controls: HudControlModel
	layoutMode: LayoutMode
	locked?: boolean
}

export function ReplyForm({
	message,
	composer,
	navigation,
	controls,
	layoutMode,
	locked = false,
}: ReplyFormProps) {
	const dropzone = useDropzone({
		maxSize: REPLY_ATTACHMENT_MAX_BYTES,
		maxFiles: REPLY_ATTACHMENT_LIMIT,
		noClick: true,
		noKeyboard: true,
		noDrag: composer.queued,
		noPaste: composer.queued,
		onDrop: composer.attachments.onDrop,
		disabled: locked || !composer.attachments.canAdd || controls.cancel.isPending,
	})
	const sendable = Boolean(
		(composer.draft.trim() || composer.attachments.items.length) &&
			composer.attachments.isReady &&
			!composer.replying &&
			!controls.cancel.isPending,
	)
	const dictating = controls.dictation.isRecording || controls.dictation.isTranscribing
	let canSend = sendable && !dictating
	if (composer.canReply) canSend = sendable && !controls.interrupt.isPending
	const canSubmit = !locked && (composer.queued || canSend)

	const handleSubmit: SubmitEventHandler<HTMLFormElement> = (event) => {
		event.preventDefault()
		if (canSubmit) composer.onSubmit()
	}

	return (
		<form
			className="agent-hud__replySection"
			data-streaming={message.mode === "streaming" || undefined}
			data-history={message.mode === "history" || undefined}
			data-agent-state={navigation.agentActivityState}
			onSubmit={handleSubmit}>
			<div
				className="agent-hud__panels"
				data-layout={layoutMode}>
				<AgentMessagePanel message={message} />
				<ReplyEditor
					value={composer.draft}
					attachments={composer.attachments}
					dropzone={dropzone}
					canSubmit={canSubmit}
					queued={composer.queued}
					disabled={locked}
					autoFocus={composer.focusOnOpen}
					onChange={composer.onChange}
				/>
			</div>
			<HudControls
				{...controls}
				navigation={navigation}
				locked={locked}
				onAddAttachments={dropzone.open}
				attachmentsDisabled={locked || !composer.attachments.canAdd || controls.cancel.isPending || composer.queued}
				canSubmit={canSubmit}
				queued={composer.queued}
			/>
		</form>
	)
}
