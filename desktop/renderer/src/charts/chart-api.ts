import { z } from "zod"
import { parsePayload } from "../api/payload"
import { resolveHudImageSource } from "../links/hud-images"

const label = z.string().refine(value => value.trim() !== "" && Array.from(value).length <= 256)
const utc = z.iso.datetime().refine(value => value.length >= 20 && value.length <= 27)
	.transform(value => value.slice(0, 19) + value.slice(20, -1).padEnd(6, "0"))
const point = z.tuple([z.int().nonnegative(), z.number().nullable()])
const series = z.strictObject({
	name: z.union([z.literal(""), label]),
	points: z.array(point).min(1).max(1000),
})

const chart = z.strictObject({
	version: z.literal(1),
	chart: z.enum(["line", "bar"]),
	title: label,
	x_label: label,
	y_label: label,
	hue: label.nullable(),
	x: z.array(label).min(1).max(1000),
	series: z.array(series).min(1).max(8),
}).refine(({ chart, hue, x, series }) => {
	if (new Set(x).size !== x.length || new Set(series.map(s => s.name)).size !== series.length) return false
	if (series.some(s => (s.name === "") !== (hue === null))) return false
	if (chart === "bar" && (x.length > 24 || x.length * series.length > 60)) return false
	if (chart === "line") {
		const times = z.array(utc).safeParse(x)
		if (!times.success || times.data.some((date, i, all) => i > 0 && date <= all[i - 1])) return false
	}
	const points = series.flatMap(s => s.points)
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
