import { z } from "zod"
import { parsePayload } from "../api/payload"
import { resolveHudImageSource } from "../links/hud-images"

const label = z.string().refine(value => value.trim() !== "" && Array.from(value).length <= 256)
const utc = z.iso.datetime().refine(value => value.length >= 20 && value.length <= 27)
	.transform(value => value.slice(0, 19) + value.slice(20, -1).padEnd(6, "0"))
const observation = [z.int().nonnegative(), z.number().nullable()] as const
const point = z.tuple(observation)
const series = z.strictObject({
	name: z.union([z.literal(""), label]),
	points: z.array(point).min(1).max(1000),
})

const base = z.strictObject({
	chart: z.enum(["line", "bar"]),
	title: label,
	x_label: label,
	y_label: label,
	hue: label.nullable(),
	x: z.array(label).min(1).max(1000),
	series: z.array(series).min(1).max(8),
})

const chart = z.discriminatedUnion("version", [
	base.extend({ version: z.literal(1) }),
	base.extend({
		version: z.literal(2),
		orientation: z.enum(["horizontal", "vertical"]).nullable(),
		bar_mode: z.enum(["grouped", "stacked", "percent"]).nullable(),
		segment: label.nullable(),
		series: z.array(series.extend({
			segment: label.optional(),
			points: z.array(z.union([point, z.tuple([...observation, z.int().nonnegative().nullable()])])).min(1).max(1000),
		})).min(1).max(64),
	}),
]).refine(data => {
	const { chart, hue, x, series } = data
	if (new Set(x).size !== x.length || new Set(series.map(s => s.name)).size > 8) return false
	if (data.version === 2) {
		const { orientation, bar_mode, segment, series } = data
		if (chart === "line" && (orientation || bar_mode || segment)) return false
		if (chart === "bar" && (!orientation || !bar_mode || (bar_mode !== "grouped" && !segment))) return false
		if (series.some(s => Boolean(s.segment) !== Boolean(segment))) return false
		if (new Set(series.map(s => s.segment)).size > 8) return false
		if (segment && series.some(s => s.points.some(([, y]) => y !== null && y < 0))) return false
		if (new Set(series.map(s => JSON.stringify([s.name, s.segment]))).size !== series.length) return false
	} else if (new Set(series.map(s => s.name)).size !== series.length) return false
	if (series.some(s => (s.name === "") !== (hue === null))) return false
	const points = series.flatMap(s => s.points)
	if (chart === "bar" && (x.length > 24 || points.length > 120)) return false
	if (chart === "line") {
		const times = z.array(utc).safeParse(x)
		if (!times.success || times.data.some((date, i, all) => i > 0 && date <= all[i - 1])) return false
	}
	return points.length <= 5000 && points.some(([, y]) => y !== null)
		&& new Set(points.map(([index]) => index)).size === x.length
		&& series.every(s => s.points.every(([index], i) => index < x.length && (i === 0 || index > s.points[i - 1][0])))
})

export type EvaluationChart = z.infer<typeof chart>

export function chartPath(src: string): string | null {
	const source = resolveHudImageSource(src)
	return source?.kind === "hub" && /\/evaluations\/[^/]+\.chart\.json$/.test(source.path) ? source.path : null
}

export function parseChart(value: unknown): EvaluationChart {
	return parsePayload(chart, value, "Invalid evaluation chart.")
}

export async function readChart(url: string, signal: AbortSignal): Promise<EvaluationChart> {
	const response = await fetch(url, { signal, credentials: "omit", cache: "no-store", redirect: "error" })
	const size = Number(response.headers.get("Content-Length"))
	if (!response.ok || !(size > 0 && size <= 2 * 1024 * 1024)) {
		await response.body?.cancel()
		throw new Error("Chart unavailable.")
	}
	return parseChart(await response.json())
}
