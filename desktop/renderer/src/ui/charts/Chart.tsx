import { lazy, Suspense, useId, useRef, useState, type ReactElement } from "react"
import type { EvaluationChart } from "../../charts/chart-api"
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

export function Chart({ chart, colors, expand }: ChartProps): ReactElement {
	const id = useId()
	const trigger = useRef<HTMLButtonElement>(null)
	const trend = chart.chart === "line"
	const [active, select] = useState(trend ? chart.x.length - 1 : 0)
	const label = trend ? chart.x[active].replace(/T00:00:00Z$/, "").replace("T", " ") : chart.x[active]
	const percent = chart.version === 2 && chart.bar_mode === "percent"
	const inspect = trend || (chart.version === 2 && (chart.orientation === "vertical" || chart.segment
		|| chart.series.some(s => s.points.some(p => p.length === 3))))
	const readings = chart.series.map(s => {
		const point = s.points.find(([i]) => i === active)
		const n = point?.[2]
		const name = [s.name, "segment" in s && s.segment].filter(Boolean).join(" · ")
		return { name, value: measurement(point?.[1]) + (n == null ? "" : ` (n=${n})`), present: Boolean(point) }
	})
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
			<div className="chart-units">{percent && "100% stacked · "}{chart.y_label} · {chart.x_label}</div>
			<div className="chart-plot" role="slider" aria-labelledby={id} tabIndex={0}
				aria-valuemin={1} aria-valuemax={chart.x.length} aria-valuenow={active + 1}
				aria-valuetext={`${label}, ${readings.filter(r => r.present).map(r => r.name + " " + r.value).join(", ")} ${chart.y_label}`}
				onKeyDown={event => {
					const next: Record<string, number> = {
						ArrowRight: active + 1, ArrowLeft: active - 1,
						ArrowUp: active + 1, ArrowDown: active - 1,
						Home: 0, End: chart.x.length - 1,
					}
					if (!Object.hasOwn(next, event.key)) return
					event.preventDefault()
					select(Math.max(0, Math.min(chart.x.length - 1, next[event.key])))
				}}>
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
						<span>{name || chart.y_label}</span>
						{inspect && <span>{value}</span>}
					</div>
				))}
			</div>}
		</figure>
	)
}
