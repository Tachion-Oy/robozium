import { useEffect, useState } from "react"
import { withDeadline } from "../api/request"
import { readChart, type EvaluationChart } from "./chart-api"

export interface ChartView {
	chart: EvaluationChart
	colors: string[]
}

const goldenAngle = 137.508

function assignColors(charts: (EvaluationChart | null)[]) {
	const names = new Map<string, number>()
	function color(series: { name: string; segment?: string }) {
		const name = series.segment ? JSON.stringify([series.name, series.segment]) : series.name
		if (!name) return "var(--series-0)"
		const index = names.get(name) ?? names.size
		names.set(name, index)
		return index < 8 ? `var(--series-${index})`
			: `oklch(from var(--series-0) l c calc(h + ${index * goldenAngle}))`
	}
	return charts.map(chart => chart && { chart, colors: chart.series.map(color) })
}

export function useCharts(urls: string[]): (ChartView | null)[] | null {
	const [views, setViews] = useState<(ChartView | null)[] | null>(null)
	useEffect(() => {
		const controller = new AbortController()
		async function load() {
			const results = await Promise.allSettled(urls.map(url =>
				withDeadline(controller.signal, signal => readChart(url, signal))))
			if (controller.signal.aborted) return
			setViews(assignColors(results.map(result => result.status === "fulfilled" ? result.value : null)))
		}
		void load()
		return () => controller.abort()
	}, [urls])
	return views
}
