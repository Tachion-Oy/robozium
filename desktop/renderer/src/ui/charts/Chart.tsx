import { lazy, Suspense, useId, useRef, useState, type KeyboardEvent, type ReactElement } from "react"
import type { EvaluationChart } from "../../charts/chart-model"
import { Bars } from "./Bars"
import "./chart.css"

const Trend = lazy(async () => import("./Trend"))

interface ChartProps {
	chart: EvaluationChart
	colors: string[]
	expand?: (trigger: HTMLElement) => void
}

function measurement(value: number | null | undefined) {
	if (value === undefined) return "—"
	return value === null ? "N/A" : String(value)
}

function activeReadings(chart: EvaluationChart, active: number) {
	const tick = chart.x[active]
	const label = chart.kind === "line" ? tick.replace(/T00:00:00Z$/, "").replace("T", " ") : tick
	const spoken: string[] = []
	const readings = []
	for (const series of chart.series) {
		const point = series.points.get(active)
		const name = [series.name, series.segment].filter(Boolean).join(" · ")
		let value = measurement(point?.value)
		if (point?.sampleCount != null) value += ` (n=${point.sampleCount})`
		if (point) spoken.push(`${name} ${value}`.trim())
		readings.push({ name, value })
	}
	return { label, readings, description: `${label}, ${spoken.join(", ")} ${chart.yLabel}` }
}

function nextIndex(key: string, active: number, last: number) {
	switch (key) {
		case "ArrowRight":
		case "ArrowUp": return Math.min(last, active + 1)
		case "ArrowLeft":
		case "ArrowDown": return Math.max(0, active - 1)
		case "Home": return 0
		case "End": return last
	}
}

export function Chart({ chart, colors, expand }: ChartProps): ReactElement {
	const id = useId()
	const trigger = useRef<HTMLButtonElement>(null)
	const trend = chart.kind === "line"
	const last = chart.x.length - 1
	const [active, select] = useState(trend ? last : 0)
	const { label, readings, description } = activeReadings(chart, active)
	const percent = !trend && chart.mode === "percent"
	const inspect = trend || chart.orientation === "vertical" || chart.segment !== null ||
		chart.series.some(series => series.hasSampleCounts)

	function navigate(event: KeyboardEvent) {
		const next = nextIndex(event.key, active, last)
		if (next === undefined) return
		event.preventDefault()
		select(next)
	}

	return (
		<figure className="evaluation-chart" aria-labelledby={id} onClick={() => trigger.current && expand?.(trigger.current)}>
			<figcaption>
				<span id={id}>{chart.title}</span>
				{expand && <button ref={trigger} type="button" aria-label={`Expand ${chart.title}`} aria-haspopup="dialog">
					<svg viewBox="0 0 16 16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.5">
						<path d="M9 2h5v5M14 2 9 7M7 14H2V9m0 5 5-5" />
					</svg>
				</button>}
			</figcaption>
			<div className="chart-units">{percent && "100% stacked · "}{chart.yLabel} · {chart.xLabel}</div>
			<div className="chart-plot" role="slider" aria-labelledby={id} tabIndex={0}
				aria-valuemin={1} aria-valuemax={chart.x.length} aria-valuenow={active + 1}
				aria-valuetext={description} onKeyDown={navigate}>
				{trend ? (
					<Suspense fallback={<div className="chart-trend">Loading…</div>}>
						<Trend chart={chart} colors={colors} active={active} select={select} />
					</Suspense>
				) : <Bars expanded={!expand} chart={chart} colors={colors} active={active} select={select} />}
			</div>
			{(inspect || chart.hue) && <div className="chart-key">
				{inspect && <div>{label}</div>}
				{readings.map(({ name, value }, i) => (
					<div key={i}>
						<span style={{ background: colors[i] }} />
						<span>{name || chart.yLabel}</span>
						{inspect && <span>{value}</span>}
					</div>
				))}
			</div>}
		</figure>
	)
}
