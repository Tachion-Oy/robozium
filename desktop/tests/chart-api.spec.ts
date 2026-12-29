import { expect, test } from "@playwright/test"
import { chartPath, parseChart } from "../renderer/src/charts/chart-api"

const data = {
	version: 1, chart: "line", title: "Daily rates", x_label: "Day", y_label: "Rate (%)", hue: "model",
	x: ["2026-03-01T00:00:00Z", "2026-03-01T23:00:00Z", "2026-03-02T00:00:00Z", "2026-03-03T00:00:00Z"],
	series: [
		{ name: "deepseek/deepseek-v4.1-flash-1214", points: [[1, 1], [2, null], [3, 3]] },
		{ name: "B", points: [[0, 8]] },
	],
}

test("only local evaluation artifacts are chart sources", () => {
	const path = "workspaces/demo/evaluations/daily-2.chart.json"
	expect(chartPath(path)).toBe(path)
	for (const src of [`https://example.com/${path}`, `/${path}`, `%2e%2e/${path}`, "other/daily.chart.json", path + ".png"]) {
		expect(chartPath(src)).toBeNull()
	}
})

test("chart documents preserve sparse series, explicit gaps and full names", () => {
	expect(parseChart(data)).toEqual(data)
})

test("malformed, unsupported and oversized chart data are rejected", () => {
	for (const change of [
		{ version: 2 }, { chart: "pie" }, { html: "<b>hello</b>" }, { x: [...data.x].reverse() },
		{ series: [...data.series, ...data.series] }, { series: [{ name: "a", points: [[4, 1]] }] },
		{ chart: "bar", x: Array.from({ length: 25 }, (_, i) => String(i)),
			series: [{ name: "a", points: Array.from({ length: 25 }, (_, i) => [i, i]) }] },
	]) {
		expect(() => parseChart({ ...data, ...change })).toThrow("Invalid evaluation chart")
	}
})

test("UTC ticks are distinct instants at the precision of the SQL dates", () => {
	const x = [...data.x]
	x[1] = "2026-03-01T00:00:00.000000Z"
	expect(() => parseChart({ ...data, x })).toThrow("Invalid evaluation chart")
	x[1] = "2026-03-01T00:00:00.000001Z"
	expect(parseChart({ ...data, x }).x).toEqual(x)
})

test("version two validates the bar layout, segment identity and sample counts", () => {
	const bars = {
		...data, version: 2, chart: "bar", orientation: "vertical", bar_mode: "stacked", segment: "outcome",
		x: Array.from({ length: 20 }, (_, i) => String(i)),
		series: ["A", "B"].flatMap(name => ["accepted", "rejected"].map(segment => ({
			name, segment, points: Array.from({ length: 20 }, (_, i) => [i, i, 20]),
		}))),
	}
	expect(parseChart(bars)).toEqual(bars)
	for (const change of [
		{ segment: null }, { orientation: null }, { bar_mode: "unknown" }, { chart: "line" },
		{ series: [...bars.series, bars.series[0]] },
		{ series: [...bars.series, { name: "C", segment: "accepted", points: [[0, 1, -3]] }] },
		{ series: [...bars.series, { name: "C", segment: "accepted", points: [[0, -1]] }] },
		{ series: [...bars.series, ...bars.series.map(s => ({ ...s, name: s.name + "2" }))] },
	]) expect(() => parseChart({ ...bars, ...change })).toThrow("Invalid evaluation chart")
})
