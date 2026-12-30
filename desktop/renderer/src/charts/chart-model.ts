import type { ChartDocument, SavedSeries } from "./chart-schema"

type SavedBars = Extract<ChartDocument, { version: 2; chart: "bar" }>

interface Measurement {
	value: number | null
	sampleCount: number | null | undefined
}

interface ChartSeries {
	name: string
	segment?: string
	points: Map<number, Measurement>
	hasSampleCounts: boolean
}

interface ChartData {
	title: string
	caption?: string
	xLabel: string
	yLabel: string
	hue: string | null
	x: string[]
	series: ChartSeries[]
}

export interface BarChart extends ChartData {
	kind: "bar"
	orientation: SavedBars["orientation"]
	mode: SavedBars["bar_mode"]
	segment: string | null
	reserveMissingHorizontalSlots: boolean
}

export interface LineChart extends ChartData {
	kind: "line"
}

export type EvaluationChart = BarChart | LineChart

function decodeSeries(series: SavedSeries): ChartSeries {
	const points = new Map<number, Measurement>()
	let hasSampleCounts = false
	for (const [index, value, sampleCount] of series.points) {
		if (sampleCount !== undefined) hasSampleCounts = true
		points.set(index, { value, sampleCount })
	}
	return { name: series.name, segment: series.segment, points, hasSampleCounts }
}

function versionOneBars(data: ChartData): BarChart {
	return {
		...data, kind: "bar", orientation: "horizontal", mode: "grouped", segment: null,
		reserveMissingHorizontalSlots: true,
	}
}

export function chartForDisplay(document: ChartDocument): EvaluationChart {
	const data: ChartData = {
		title: document.title,
		caption: document.version === 3 ? document.caption : undefined,
		xLabel: document.x_label,
		yLabel: document.y_label,
		hue: document.hue,
		x: document.x,
		series: document.series.map(decodeSeries),
	}
	if (document.chart === "line") return { ...data, kind: "line" }
	if (document.version === 1) return versionOneBars(data)
	return {
		...data, kind: "bar", orientation: document.orientation, mode: document.bar_mode,
		segment: document.segment, reserveMissingHorizontalSlots: false,
	}
}
