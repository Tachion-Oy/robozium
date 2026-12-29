import { useMemo, type ReactElement } from "react"
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, usePlotArea, XAxis, YAxis } from "recharts"
import type { LineChart as TrendChart } from "../../charts/chart-model"

interface TrendProps {
	chart: TrendChart
	colors: string[]
	active: number
	select: (index: number) => void
}

function timeline(dates: string[]) {
	const start = Date.parse(dates[0].slice(0, 19) + "Z")
	const times = dates.map(date => Date.parse(date.slice(0, 19) + "Z") - start + Number("0" + date.slice(19, -1)) * 1000)
	const day = new Intl.DateTimeFormat("en", { month: "short", day: "numeric", timeZone: "UTC" })
	const sameDay = dates[0].slice(0, 10) === dates.at(-1)!.slice(0, 10)
	const sameYear = dates[0].slice(0, 4) === dates.at(-1)!.slice(0, 4)
	const labels = new Map(times.map((time, i) => {
		const date = dates[i]
		if (!sameYear) return [time, date.slice(0, 10)]
		if (sameDay && dates.length > 1) return [time, date.slice(11, 19)]
		return [time, day.format(Date.parse(date))]
	}))
	return { times, labels, inset: !sameYear ? 48 : 36 }
}

function TrackingArea({ times, select }: { times: number[]; select: TrendProps["select"] }) {
	const area = usePlotArea()
	if (!area) return null
	return <rect {...area} fill="transparent" onPointerMove={event => {
		const bounds = event.currentTarget.getBoundingClientRect()
		const time = times[0] + (event.clientX - bounds.left) / bounds.width * (times.at(-1)! - times[0])
		select(times.reduce((best, t, i) => Math.abs(t - time) < Math.abs(times[best] - time) ? i : best, 0))
	}} />
}

export default function Trend({ chart, colors, active, select }: TrendProps): ReactElement {
	const { times, labels, inset } = useMemo(() => timeline(chart.x), [chart.x])
	const lines = useMemo(() => chart.series.map(({ points }) =>
		Array.from(points, ([index, point]) => ({ time: times[index], value: point.value }))), [chart, times])
	const domain = times.length === 1 ? [times[0] - 1, times[0] + 1] : [times[0], times.at(-1)!]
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
