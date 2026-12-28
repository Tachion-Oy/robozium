import { createContext, useContext, useEffect, useRef, useState, type ReactElement, type ReactNode, type RefObject } from "react"
import { useCharts, type ChartView } from "../../charts/useCharts"
import { chartPng } from "./export-png"
import { Chart } from "./Chart"

interface Selection extends ChartView {
	trigger: HTMLElement
}

function ExportChart({ dialog }: { dialog: RefObject<HTMLDialogElement | null> }) {
	const [saving, setSaving] = useState(false)
	const [failed, setFailed] = useState(false)

	async function save() {
		const figure = dialog.current?.querySelector("figure")
		if (!figure || saving) return
		setSaving(true)
		setFailed(false)
		try {
			const bytes = await chartPng(figure)
			if (figure.isConnected) await window.robozium.saveChartPng(bytes)
		} catch {
			setFailed(true)
		} finally {
			setSaving(false)
		}
	}

	return <>
		{failed && <span role="alert">Could not export chart. Try saving as a .png file.</span>}
		<button type="button" disabled={saving} onClick={save}>Export PNG</button>
	</>
}

const Viewer = createContext<(view: Selection) => void>(() => {})

export function ChartViewer({ children, returnFocus }: {
	children: ReactNode
	returnFocus: RefObject<HTMLElement | null>
}): ReactElement {
	const [selection, open] = useState<Selection | null>(null)
	const dialog = useRef<HTMLDialogElement>(null)
	useEffect(() => {
		if (!selection) return
		const element = dialog.current!
		element.showModal()
		return () => {
			element.close()
			const target = selection.trigger.isConnected ? selection.trigger : returnFocus.current
			target?.focus({ preventScroll: true })
		}
	}, [selection, returnFocus])
	return <Viewer value={open}>
		{children}
		{selection && <dialog ref={dialog} className="agent-hud__panel agent-hud__image-dialog chart-dialog"
			aria-label={selection.chart.title} onCancel={() => open(null)}>
			<div className="agent-hud__image-toolbar">
				<ExportChart dialog={dialog} />
				<button type="button" onClick={() => open(null)}>Close</button>
			</div>
			<div className="chart-scroll"><Chart chart={selection.chart} colors={selection.colors} /></div>
		</dialog>}
	</Viewer>
}

export function ChartGroup({ sources }: { sources: { url: string; alt: string }[] }): ReactElement {
	const [urls] = useState(() => sources.map(s => s.url))
	const views = useCharts(urls)
	const open = useContext(Viewer)
	return <div className="chart-group">
		{sources.map(({ alt }, i) => {
			const view = views?.[i]
			if (!view) return <span key={i} role="status">{alt} — {views ? "Chart unavailable" : "Loading chart…"}</span>
			return <Chart key={i} {...view} expand={trigger => open({ ...view, trigger })} />
		})}
	</div>
}
