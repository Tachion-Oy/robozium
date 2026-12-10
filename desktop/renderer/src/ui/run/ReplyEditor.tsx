import { useEffect, useLayoutEffect, useRef, type KeyboardEventHandler } from "react"
import type { DropzoneState } from "react-dropzone"
import type { ReplyAttachment, ReplyAttachmentsModel } from "../../attachments/useReplyAttachments"
import { Toast } from "../feedback/Toast"
import { ReplyAttachmentPreview } from "./ReplyAttachmentPreview"

type ReplyEditorProps = {
	value: string
	attachments: ReplyAttachmentsModel
	dropzone: DropzoneState
	canSubmit: boolean
	queued: boolean
	disabled?: boolean
	autoFocus?: boolean
	onChange: (value: string) => void
}

export function ReplyEditor({
	value,
	attachments,
	dropzone,
	canSubmit,
	queued,
	disabled = false,
	autoFocus = false,
	onChange,
}: ReplyEditorProps) {
	const textareaRef = useRef<HTMLTextAreaElement>(null)
	const lastLocalValueRef = useRef(value)
	const attachmentListRef = useRef<HTMLUListElement>(null)
	const previousAttachmentsRef = useRef<readonly ReplyAttachment[]>([])
	const items = attachments.items

	useLayoutEffect(() => {
		const previous = previousAttachmentsRef.current
		previousAttachmentsRef.current = items
		if (!items.some((image) => !previous.some((old) => old.url === image.url))) return
		if (textareaRef.current) textareaRef.current.scrollTop = 0
		if (attachmentListRef.current) attachmentListRef.current.scrollTop = attachmentListRef.current.scrollHeight
	}, [items])

	useEffect(() => {
		const wasChangedExternally = value !== lastLocalValueRef.current
		lastLocalValueRef.current = value
		if (!wasChangedExternally) return

		const textarea = textareaRef.current
		if (textarea) textarea.scrollTop = textarea.scrollHeight
	}, [value])

	const handleKeyDown: KeyboardEventHandler<HTMLTextAreaElement> = (event) => {
		if (
			event.key !== "Enter" ||
			event.shiftKey ||
			event.nativeEvent.isComposing
		) return

		event.preventDefault()
		if (canSubmit && !queued) event.currentTarget.form?.requestSubmit()
	}

	return (
		<div
			{...dropzone.getRootProps({ role: "group", "aria-label": "Reply composer", tabIndex: 0 })}
			className="agent-hud__panel agent-hud__replyBox agent-hud__replyBox--user"
			data-drag-active={dropzone.isDragActive || undefined}
			data-queued={queued || undefined}
			aria-disabled={disabled || undefined}>
			{attachments.error && <Toast tone="error" title="Attachments" message={attachments.error}
				actions={attachments.canRetry ? [{ label: "Retry attachments", onClick: attachments.onRetry }] : []} />}
			<input {...dropzone.getInputProps({ "aria-label": "Choose files" })} />
			<div className="agent-hud__reply-text">
				<textarea
					className="agent-hud__textarea"
					aria-label="Reply text"
					ref={textareaRef}
					value={value}
					onChange={(event) => {
						lastLocalValueRef.current = event.target.value
						onChange(event.target.value)
					}}
					onKeyDown={handleKeyDown}
					disabled={disabled}
					readOnly={queued}
					autoFocus={autoFocus}
					placeholder="Enter your reply..."
				/>
			</div>
			{items.length ? (
				<ul className="agent-hud__reply-images" aria-label="Attachments" ref={attachmentListRef} tabIndex={0}>
					{items.map((attachment) => (
						<ReplyAttachmentPreview key={attachment.url} attachment={attachment} disabled={queued} onRemove={() => {
							attachments.onRemove(attachment.url)
							textareaRef.current?.focus({ preventScroll: true })
						}} />
					))}
				</ul>
			) : null}
			<span className="agent-hud__panel-label" aria-hidden="true">User</span>
			{queued ? <span className="agent-hud__panel-label agent-hud__panel-label--queued">Queued</span> : null}
		</div>
	)
}
