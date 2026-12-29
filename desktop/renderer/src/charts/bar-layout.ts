import type { BarChart } from "./chart-model"

type BarValue = number | null | undefined

interface Part {
	series: number
	value: BarValue
}

interface Bar {
	parts: Part[]
	total: BarValue
}

interface Segment {
	series: number
	start: number
	length: number
}

export interface PositionedBar {
	total: BarValue
	segments: Segment[]
}

function barTotal(parts: Part[]): BarValue {
	if (parts.length === 1) return parts[0].value
	let total = 0
	for (const { value } of parts) {
		if (value === null) return null
		if (value !== undefined) total += value
	}
	return total
}

function categoryBars(chart: BarChart, index: number): Bar[] {
	const reserveSlots = chart.orientation === "horizontal" && chart.reserveMissingHorizontalSlots
	const groups = new Map<number | string, Part[]>()
	for (const [series, { name, points }] of chart.series.entries()) {
		const point = points.get(index)
		if (!point && !reserveSlots) continue
		const key = chart.mode === "grouped" ? series : name
		const parts = groups.get(key) ?? []
		parts.push({ series, value: point?.value })
		groups.set(key, parts)
	}
	return Array.from(groups.values(), parts => ({ parts, total: barTotal(parts) }))
}

function positionBar(bar: Bar, origin: number, scale: number): PositionedBar {
	const segments: Segment[] = []
	let offset = origin
	for (const { series, value } of bar.parts) {
		let size = 0
		if (bar.total !== null && value != null && scale !== 0) size = value / scale * 100
		const start = offset + Math.min(0, size)
		segments.push({ series, start, length: Math.abs(size) })
		offset += size
	}
	return { total: bar.total, segments }
}

export function layoutBars(chart: BarChart): PositionedBar[][] {
	const categories = chart.x.map((_, index) => categoryBars(chart, index))
	const totals = categories.flat().map(bar => bar.total ?? 0)
	const minimum = Math.min(0, ...totals)
	const range = Math.max(0, ...totals) - minimum
	const origin = range === 0 ? 0 : -minimum / range * 100

	function position(bar: Bar) {
		if (chart.mode === "percent") return positionBar(bar, 0, bar.total ?? 0)
		return positionBar(bar, origin, range)
	}
	return categories.map(bars => bars.map(position))
}
