import { useEffect, useState } from "react"
import { withDeadline } from "../api/request"
import { readChart, type EvaluationChart } from "./chart-api"

export interface ChartView {
	chart: EvaluationChart
	colors: string[]
}

function assignColors(charts: (EvaluationChart | null)[]) {
	const names = new Map<string, number>()
	return charts.map(chart => {
		if (!chart) return null
		const used = new Set<number>()
		const colors = chart.series.map(({ name }) => {
			let index = name ? names.get(name) ?? names.size % 8 : 0
			while (used.has(index)) index = (index + 1) % 8
			used.add(index)
			if (name) names.set(name, index)
			return `var(--series-${index})`
		})
		return { chart, colors }
	})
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
