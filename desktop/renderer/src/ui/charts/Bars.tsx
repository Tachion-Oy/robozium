import { useMemo, type ReactElement } from "react"
import { layoutBars, type PositionedBar } from "../../charts/bar-layout"
import type { BarChart } from "../../charts/chart-model"
import { measurement } from "./measurement"

interface BarProps {
	chart: BarChart
	colors: string[]
	expanded: boolean
	active: number
	select: (i: number) => void
}

interface TrackProps {
	bar: PositionedBar
	vertical: boolean
	colors: string[]
}

function BarTrack({ bar, vertical, colors }: TrackProps) {
	return <div className="chart-bar">
		<span className="chart-track">
			{bar.segments.map(({ series, start, length }) => {
				const position = vertical
					? { bottom: start + "%", height: length + "%" }
					: { left: start + "%", width: length + "%" }
				return <span key={series} style={{ ...position, background: colors[series] }} />
			})}
		</span>
		{!vertical && <span>{measurement(bar.total)}</span>}
	</div>
}

export function Bars({ chart, colors, expanded, active, select }: BarProps): ReactElement {
	const vertical = chart.orientation === "vertical"
	const groups = useMemo(() => layoutBars(chart), [chart])
	const compact = vertical && (groups.length > 8 || chart.x.some(x => x.length > 16))
	return <>
		<div className={vertical ? "chart-bars chart-columns" : "chart-bars"}>
			{groups.map((bars, index) => (
				<div key={chart.x[index]} data-active={index === active} onPointerEnter={() => select(index)}>
					<div>{compact ? index + 1 : chart.x[index]}</div>
					{bars.map(bar => (
						<BarTrack key={bar.segments[0].series} bar={bar} vertical={vertical} colors={colors} />
					))}
				</div>
			))}
		</div>
		{expanded && compact && <div className="chart-categories">
			{chart.x.map((name, i) => <span key={name}>{i + 1}. {name}</span>)}
		</div>}
	</>
}
