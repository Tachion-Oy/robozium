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

function ExpandedChart({ view, dialog, close }: {
	view: ChartView
	dialog: RefObject<HTMLDialogElement | null>
	close: () => void
}) {
	const [chart, setChart] = useState(() => view.chart.version === 2 ? view.chart : {
		...view.chart, version: 2 as const, orientation: "horizontal" as const, bar_mode: "grouped" as const, segment: null,
	})
	const original = view.chart.version === 1 && chart.orientation === "horizontal"
	return <>
		<div className="agent-hud__image-toolbar">
			{chart.chart === "bar" && <select aria-label="Bar orientation" value={chart.orientation!}
				onChange={event => setChart({ ...chart, orientation: event.target.value === "vertical" ? "vertical" : "horizontal" })}>
				<option value="horizontal">Horizontal</option>
				<option value="vertical">Vertical</option>
			</select>}
			{chart.segment && <select aria-label="Bar layout" value={chart.bar_mode!} onChange={event => {
				const mode = event.target.value
				if (mode === "grouped" || mode === "stacked" || mode === "percent") setChart({ ...chart, bar_mode: mode })
			}}>
				<option value="grouped">Grouped</option>
				<option value="stacked">Stacked</option>
				<option value="percent">100% stacked</option>
			</select>}
			<ExportChart dialog={dialog} />
			<button type="button" onClick={close}>Close</button>
		</div>
		<div className="chart-scroll"><Chart chart={original ? view.chart : chart} colors={view.colors} /></div>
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
			<ExpandedChart view={selection} dialog={dialog} close={() => open(null)} />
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
