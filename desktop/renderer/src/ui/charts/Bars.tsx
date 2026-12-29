import type { ReactElement } from "react"
import type { EvaluationChart } from "../../charts/chart-api"

interface BarProps {
	chart: EvaluationChart
	colors: string[]
	expanded: boolean
	active: number
	select: (i: number) => void
}

export function Bars({ chart, colors, expanded, active, select }: BarProps): ReactElement {
	const vertical = chart.version === 2 && chart.orientation === "vertical"
	const mode = chart.version === 2 ? chart.bar_mode : "grouped"
	const stacked = mode !== "grouped"
	const groups = chart.x.map((_, index) => {
		const parts = chart.series.flatMap(({ name, points }, i) => {
			const point = points.find(([x]) => x === index)
			if (!point && chart.version === 2) return []
			return [{ name, value: point?.[1], color: colors[i], i }]
		})
		const bars = new Map<string | number, typeof parts>()
		for (const part of parts) {
			const key = stacked ? part.name : part.i
			bars.set(key, [...(bars.get(key) ?? []), part])
		}
		return Array.from(bars.values(), items => ({
			items,
			total: items.length === 1 ? items[0].value
				: items.some(p => p.value === null) ? null : items.reduce((sum, p) => sum + (p.value ?? 0), 0),
		}))
	})
	const values = groups.flat().map(bar => bar.total ?? 0)
	const low = Math.min(0, ...values)
	const range = Math.max(0, ...values) - low || 1
	const origin = -low / range * 100
	const compact = vertical && (groups.length > 8 || chart.x.some(x => x.length > 16))
	return <>
		<div className={vertical ? "chart-bars chart-columns" : "chart-bars"}>
			{groups.map((bars, index) => (
				<div key={chart.x[index]} data-active={index === active} onPointerEnter={() => select(index)}>
					<div>{compact ? index + 1 : chart.x[index]}</div>
					{bars.map(({ items, total }) => {
						let offset = origin
						return <div className="chart-bar" key={items[0].i}>
							<span className="chart-track">
								{items.map(({ value, color, i }) => {
									const scale = mode === "percent" ? total : range
									const size = total === null || !scale ? 0 : (value ?? 0) / scale * 100
									const start = offset + Math.min(0, size) + "%"
									offset += size
									const length = Math.abs(size) + "%"
									const style = vertical ? { bottom: start, height: length } : { left: start, width: length }
									return <span key={i} style={{ ...style, background: color }} />
								})}
							</span>
							{!vertical && <span>{total === undefined ? "—" : total ?? "N/A"}</span>}
						</div>
					})}
				</div>
			))}
		</div>
		{expanded && compact && <div className="chart-categories">
			{chart.x.map((name, i) => <span key={name}>{i + 1}. {name}</span>)}
		</div>}
	</>
}
