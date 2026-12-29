import { lazy, Suspense, useId, useRef, useState, type ReactElement } from "react"
import type { EvaluationChart } from "../../charts/chart-api"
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

function Bars({ chart, colors, active, select }: ChartProps & { active: number; select: (i: number) => void }) {
	const series = chart.series.map(s => new Map(s.points))
	const values = chart.series.flatMap(s => s.points.map(([, y]) => y ?? 0))
	const low = Math.min(0, ...values)
	const range = Math.max(0, ...values) - low || 1
	const origin = -low / range * 100
	return <div className="chart-bars">
		{chart.x.map((category, index) => (
			<div key={category} data-active={index === active} onPointerEnter={() => select(index)}>
				<div>{category}</div>
				{series.map((points, i) => {
					const value = points.get(index)
					const width = (value ?? 0) / range * 100
					return <div className="chart-bar" key={i}>
						<span className="chart-track">
							<span style={{ left: origin + Math.min(0, width) + "%", width: Math.abs(width) + "%", background: colors[i] }} />
						</span>
						<span>{measurement(value)}</span>
					</div>
				})}
			</div>
		))}
	</div>
}

export function Chart({ chart, colors, expand }: ChartProps): ReactElement {
	const id = useId()
	const trigger = useRef<HTMLButtonElement>(null)
	const trend = chart.chart === "line"
	const [active, select] = useState(trend ? chart.x.length - 1 : 0)
	const label = trend ? chart.x[active].replace(/T00:00:00Z$/, "").replace("T", " ") : chart.x[active]
	const readings = chart.series.map(s => measurement(s.points.find(([i]) => i === active)?.[1]))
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
			<div className="chart-units">{chart.y_label} · {chart.x_label}</div>
			<div className="chart-plot" role="slider" aria-labelledby={id} tabIndex={0}
				aria-valuemin={1} aria-valuemax={chart.x.length} aria-valuenow={active + 1}
				aria-valuetext={`${label}, ${chart.series.map((s, i) => s.name + " " + readings[i]).join(", ")} ${chart.y_label}`}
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
				) : <Bars chart={chart} colors={colors} active={active} select={select} />}
			</div>
			{(trend || chart.hue) && <div className="chart-key">
				{trend && <div>{label}</div>}
				{chart.series.map(({ name }, i) => (
					<div key={name}>
						<span style={{ background: colors[i] }} />
						<span>{name || chart.y_label}</span>
						{trend && <span>{readings[i]}</span>}
					</div>
				))}
			</div>}
		</figure>
	)
}
