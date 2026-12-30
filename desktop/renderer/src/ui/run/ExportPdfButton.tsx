import { useContext, useState, type ReactElement } from "react"
import { flushSync } from "react-dom"
import { createRoot } from "react-dom/client"
import type { HudDisplay } from "../../hud/hud-display"
import { showErrorToast } from "../feedback/ErrorToast"
import { HudEdgeButton } from "../hud/HudEdgeButton"
import { HubFileUrlContext } from "./HudImage"
import { HudMarkdown } from "./HudMarkdown"
import "./reply-print.css"

const frame = () => new Promise<void>(resolve => requestAnimationFrame(() => resolve()))

async function preparePrint(sheet: HTMLElement) {
	const timeout = AbortSignal.timeout(15_000)
	for (const image of sheet.querySelectorAll("img")) image.loading = "eager"
	while (sheet.querySelector('[aria-busy="true"], .chart-trend:not(:has(svg circle))')) {
		timeout.throwIfAborted()
		await frame()
	}
	await Promise.all(Array.from(sheet.querySelectorAll("img"), image => image.decode()))
	await document.fonts.ready
	await frame()
}

export function ExportPdfButton({ message, disabled }: { message: HudDisplay; disabled: boolean }): ReactElement {
	const fileUrl = useContext(HubFileUrlContext)
	const [saving, setSaving] = useState(false)

	async function save() {
		if (document.getElementById("reply-print")) return
		setSaving(true)
		const sheet = document.createElement("article")
		sheet.id = "reply-print"
		sheet.inert = true
		document.body.append(sheet)
		const root = createRoot(sheet)
		try {
			flushSync(() => root.render(
				<HubFileUrlContext value={fileUrl}>
					{message.contentType === "markdown"
						? <HudMarkdown>{message.text}</HudMarkdown>
						: <pre>{message.text}</pre>}
				</HubFileUrlContext>,
			))
			await preparePrint(sheet)
			await window.robozium.saveReplyPdf()
		} catch {
			showErrorToast({
				title: "PDF export failed",
				message: "Could not export this reply.",
				detail: "Check that the content has loaded and choose a writable .pdf file.",
			})
		} finally {
			root.unmount()
			sheet.remove()
			setSaving(false)
		}
	}

	return <HudEdgeButton variant="icon" aria-label="Export PDF" title="Export PDF" onClick={save}
		disabled={disabled || saving || message.working || message.streaming || !message.text.trim()}>
		<svg className="agent-hud__copy-text-icon" viewBox="0 0 24 24" aria-hidden="true">
			<path d="M14 3H5v18h14V8l-5-5v5h5M12 11v6m-3-3 3 3 3-3" />
		</svg>
	</HudEdgeButton>
}
