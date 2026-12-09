import { useEffect, useRef, useState, type SubmitEvent } from "react"
import { useDropzone } from "react-dropzone"
import { catalogFiles } from "../../environment/catalog-files"
import { showErrorToast } from "../../feedback/notices"
import { HudButton } from "../hud/HudButton"

/** Chromium may refuse a read; other failures, the catalog's own included, name their cause. */
const readFailure = (error: Error) => error instanceof DOMException
	? error.name === "NotAllowedError" ? "Robozium was not allowed to read the folder." : `The folder could not be read: ${error.message || error.name}`
	: error.message

export function EnvironmentFolderImport({ disabled, onImport, onBusy }: {
	disabled: boolean
	onImport: (files: File[]) => Promise<boolean>
	/** The folder being read or uploaded, null while its name is not known yet, undefined when idle. */
	onBusy: (folder: string | null | undefined) => void
}) {
	const [files, setFiles] = useState<File[]>([])
	const [pending, setPending] = useState(false)
	const [choosing, setChoosing] = useState(false)
	const dialogOpen = useRef(false)
	const importFiles = async (selected: File[]) => {
		setChoosing(false)
		if (disabled || pending) return
		setFiles(selected)
		setPending(true)
		try {
			if (await onImport(selected)) setFiles([])
		} finally {
			setPending(false)
		}
	}
	const dropzone = useDropzone({
		noClick: true,
		noKeyboard: true,
		disabled: disabled || pending,
		getFilesFromEvent: catalogFiles,
		onError: error => showErrorToast({ title: "Import failed", message: readFailure(error) }),
		onDropAccepted: (selected: File[]) => void importFiles(selected),
		onDrop: () => {
			dialogOpen.current = false
			setChoosing(false)
		},
	})
	const browse = () => {
		setFiles([])
		dialogOpen.current = true
		dropzone.open()
	}
	const { inputRef } = dropzone
	useEffect(() => {
		const input = inputRef.current
		const focus = () => {
			if (!dialogOpen.current) return
			dialogOpen.current = false
			setChoosing(true)
		}
		const cancel = () => {
			dialogOpen.current = false
			setChoosing(false)
		}
		window.addEventListener("focus", focus)
		input?.addEventListener("cancel", cancel)
		return () => {
			window.removeEventListener("focus", focus)
			input?.removeEventListener("cancel", cancel)
		}
	}, [inputRef])
	const reading = dropzone.isProcessing
	const folder = files[0]?.webkitRelativePath.split("/")[0] ?? null
	useEffect(() => {
		onBusy(choosing || reading || pending ? folder : undefined)
	}, [choosing, reading, pending, folder, onBusy])
	const busy = disabled || pending || reading
	const submit = (event: SubmitEvent<HTMLFormElement>) => {
		event.preventDefault()
		void importFiles(files)
	}
	return (
		<form
			{...dropzone.getRootProps({ role: "form", "aria-label": "Import tool or skill",
				onDrop: () => setFiles([]) })}
			className="agent-hud__field-row"
			data-drag-active={dropzone.isDragActive || undefined}
			onSubmit={submit}>
			<input {...dropzone.getInputProps({ "aria-label": "Choose tool or skill folder", webkitdirectory: "" })} />
			<input
				className="agent-hud__project-input min-w-0 flex-1"
				aria-label="Selected tool or skill folder"
				placeholder="Drop a tool or skill folder here"
				value={folder ?? ""}
				readOnly
				disabled={busy}
			/>
			<HudButton disabled={busy} onClick={browse}>
				Browse folder
			</HudButton>
			<HudButton type="submit" disabled={busy || files.length === 0}>
				Import
			</HudButton>
		</form>
	)
}
