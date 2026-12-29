import { useMemo, type ReactElement } from "react"
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, usePlotArea, XAxis, YAxis } from "recharts"
import type { LineChart as TrendChart } from "../../charts/chart-model"
import { relativeMilliseconds } from "../../charts/chart-time"

interface TrendProps {
	chart: TrendChart
	colors: string[]
	active: number
	select: (index: number) => void
}

function timeline(dates: string[]) {
	const times = relativeMilliseconds(dates)
	const day = new Intl.DateTimeFormat("en", { month: "short", day: "numeric", timeZone: "UTC" })
	const last = dates[dates.length - 1]
	const sameDay = dates[0].slice(0, 10) === last.slice(0, 10)
	const sameYear = dates[0].slice(0, 4) === last.slice(0, 4)
	const labels = new Map(times.map((time, i) => {
		const date = dates[i]
		if (!sameYear) return [time, date.slice(0, 10)]
		if (sameDay && dates.length > 1) return [time, date.slice(11, 19)]
		return [time, day.format(Date.parse(date))]
	}))
	return { times, labels, inset: !sameYear ? 48 : 36 }
}

function nearestTick(times: number[], target: number) {
	let closest = 0
	for (let i = 1; i < times.length; i++) {
		if (Math.abs(times[i] - target) < Math.abs(times[closest] - target)) closest = i
	}
	return closest
}

function TrackingArea({ times, select }: { times: number[]; select: TrendProps["select"] }) {
	const area = usePlotArea()
	if (!area) return null
	return <rect {...area} fill="transparent" onPointerMove={event => {
		const bounds = event.currentTarget.getBoundingClientRect()
		const fraction = (event.clientX - bounds.left) / bounds.width
		const time = times[0] + fraction * (times[times.length - 1] - times[0])
		select(nearestTick(times, time))
	}} />
}

export default function Trend({ chart, colors, active, select }: TrendProps): ReactElement {
	const { times, labels, inset } = useMemo(() => timeline(chart.x), [chart.x])
	const lines = useMemo(() => chart.series.map(({ points }) =>
		Array.from(points, ([index, point]) => ({ time: times[index], value: point.value }))), [chart, times])
	const domain = times.length === 1 ? [times[0] - 1, times[0] + 1] : [times[0], times[times.length - 1]]
	return (
		<div className="chart-trend">
			<ResponsiveContainer>
				<LineChart accessibilityLayer={false} margin={{ top: 10, right: inset, bottom: 0, left: 0 }}>
					<CartesianGrid vertical={false} stroke="var(--chart-rule)" />
					<XAxis dataKey="time" type="number" domain={domain} ticks={times} minTickGap={16}
						tickFormatter={t => labels.get(t) ?? ""} tickLine={false} axisLine={false}
						stroke="currentColor" tickMargin={8} />
					<YAxis width="auto" domain={["auto", "auto"]} tickLine={false} axisLine={false}
						tickMargin={8} stroke="currentColor" tickCount={5} />
					<ReferenceLine x={times[active]} stroke="currentColor" strokeDasharray="3 4" opacity={0.55} />
					{lines.map((data, i) => (
						<Line key={i} data={data} dataKey="value" stroke={colors[i]} strokeWidth={2}
							dot={{ r: data.length < 60 ? 3 : 1, fill: colors[i], strokeWidth: 0 }}
							activeDot={false} isAnimationActive={false} />
					))}
					<TrackingArea times={times} select={select} />
				</LineChart>
			</ResponsiveContainer>
		</div>
	)
}
