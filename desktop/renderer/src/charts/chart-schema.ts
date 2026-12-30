import { z } from "zod"
import { utcSortKey } from "./chart-time"

const maxSeriesNames = 8
const maxSegments = 8
const maxCategories = 24
const maxTicks = 1000
const maxBarPoints = 120
const maxLinePoints = 5000

const label = z.string().refine(value => value.trim() !== "" && Array.from(value).length <= 256)
const seriesName = z.union([z.literal(""), label])
const index = z.int().nonnegative()
const measurement = z.number().nullable()
const sampleCount = z.int().nonnegative().nullable()
const point = z.tuple([index, measurement])
const sampledPoint = z.tuple([index, measurement, sampleCount])

const legacySeries = z.strictObject({
	name: seriesName,
	points: z.array(point).min(1).max(maxTicks),
})

const series = z.strictObject({
	name: seriesName,
	segment: label.optional(),
	points: z.array(z.union([point, sampledPoint])).min(1).max(maxTicks),
})

const commonFields = {
	title: label,
	x_label: label,
	y_label: label,
	hue: label.nullable(),
	x: z.array(label).min(1).max(maxTicks),
}

const versionOne = z.strictObject({
	...commonFields,
	version: z.literal(1),
	chart: z.enum(["line", "bar"]),
	series: z.array(legacySeries).min(1).max(maxSeriesNames),
})

const versionTwoFields = {
	...commonFields,
	version: z.literal(2),
	series: z.array(series).min(1).max(maxSeriesNames * maxSegments),
}

const lineChart = z.strictObject({
	...versionTwoFields,
	chart: z.literal("line"),
	orientation: z.null(),
	bar_mode: z.null(),
	segment: z.null(),
})

const barChart = z.strictObject({
	...versionTwoFields,
	chart: z.literal("bar"),
	orientation: z.enum(["horizontal", "vertical"]),
	bar_mode: z.enum(["grouped", "stacked", "percent"]),
	segment: label.nullable(),
})

const versionTwo = z.discriminatedUnion("chart", [lineChart, barChart])
const metadata = {
	version: z.literal(3),
	caption: z.string().refine(value =>
		value.trim() !== "" && Array.from(value).length <= 1024 && !/[\p{C}\p{Z}]/u.test(value.replaceAll(" ", ""))
	).optional(),
	queried_at: z.iso.datetime({ offset: true }).optional(),
}
const versionThree = z.discriminatedUnion("chart", [
	lineChart.extend(metadata), barChart.extend(metadata),
])
const document = z.discriminatedUnion("version", [versionOne, versionTwo, versionThree])
export type ChartDocument = z.infer<typeof document>
export type SavedSeries = z.infer<typeof series>

const utcTimestamp = z.iso.datetime().min(20).max(27)

function validAxis(chart: ChartDocument): boolean {
	if (chart.chart === "bar") {
		return chart.x.length <= maxCategories && new Set(chart.x).size === chart.x.length
	}
	let previous = ""
	for (const date of chart.x) {
		if (!utcTimestamp.safeParse(date).success) return false
		const instant = utcSortKey(date)
		if (instant <= previous) return false
		previous = instant
	}
	return true
}

export function seriesKey({ name, segment }: Pick<SavedSeries, "name" | "segment">): string {
	return JSON.stringify([name, segment])
}

function validSeries(chart: ChartDocument): boolean {
	const items: SavedSeries[] = chart.series
	const named = chart.hue !== null
	const segmented = chart.version !== 1 && chart.segment !== null
	if (chart.version !== 1 && chart.chart === "bar" && chart.bar_mode !== "grouped" && !segmented) return false
	const names = new Set<string>()
	const segments = new Set<string>()
	const keys = new Set<string>()
	for (const item of items) {
		const hasName = item.name !== ""
		const hasSegment = item.segment !== undefined
		if (hasName !== named || hasSegment !== segmented) return false
		names.add(item.name)
		if (item.segment !== undefined) segments.add(item.segment)
		keys.add(seriesKey(item))
	}
	if (keys.size !== chart.series.length) return false
	return names.size <= maxSeriesNames && segments.size <= maxSegments
}

function validObservations(chart: ChartDocument): boolean {
	const segmented = chart.version !== 1 && chart.segment !== null
	const limit = chart.chart === "bar" ? maxBarPoints : maxLinePoints
	const observed = new Set<number>()
	let count = 0
	let hasMeasurement = false
	for (const { points } of chart.series) {
		count += points.length
		if (count > limit) return false
		let previous = -1
		for (const [position, value] of points) {
			if (position <= previous || position >= chart.x.length) return false
			previous = position
			observed.add(position)
			if (value === null) continue
			if (segmented && value < 0) return false
			hasMeasurement = true
		}
	}
	return hasMeasurement && observed.size === chart.x.length
}

export const chartSchema = document
	.refine(validAxis)
	.refine(validSeries)
	.refine(validObservations)
