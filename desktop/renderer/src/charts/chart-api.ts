import { parsePayload } from "../api/payload"
import { resolveHudImageSource } from "../links/hud-images"
import { chartSchema, type ChartDocument } from "./chart-schema"

export type EvaluationChart = ChartDocument

export function chartPath(src: string): string | null {
	const source = resolveHudImageSource(src)
	return source?.kind === "hub" && /\/evaluations\/[^/]+\.chart\.json$/.test(source.path) ? source.path : null
}

export function parseChart(value: unknown): EvaluationChart {
	return parsePayload(chartSchema, value, "Invalid evaluation chart.")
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
