import { expect, test } from "@playwright/test"
import { parseChart } from "../renderer/src/charts/chart-api"
import { chartForDisplay } from "../renderer/src/charts/chart-model"

const saved = {
	version: 3, chart: "bar", title: "Outputs", x_label: "Day", y_label: "Calls", hue: "model",
	orientation: "horizontal", bar_mode: "grouped", segment: null,
	x: ["Monday", "Tuesday"],
	series: [{ name: "A", points: [[0, 0]] }, { name: "B", points: [[1, null]] }],
}

test("bars distinguish missing points, explicit gaps and zero", () => {
	const document = parseChart(saved)
	const chart = chartForDisplay(document)
	expect(chart).toMatchObject({ kind: "bar", mode: "grouped", orientation: "horizontal" })
	expect(chart.series[0].points.get(0)?.value).toBe(0)
	expect(chart.series[0].points.has(1)).toBe(false)
	expect(chart.series[1].points.get(1)?.value).toBeNull()
	expect(chart.series[1].hasSampleCounts).toBe(false)
	expect(document).toEqual(saved)
})

test("sample counts distinguish absent, unknown and zero", () => {
	const document = parseChart({
		...saved,
		series: [
			{ name: "A", points: [[0, 0, 0], [1, null, null]] },
			{ name: "B", points: [[1, 1]] },
		],
	})
	const chart = chartForDisplay(document)
	const [a, b] = chart.series
	expect(a.points.get(0)?.sampleCount).toBe(0)
	expect(a.points.get(1)?.sampleCount).toBeNull()
	expect(b.points.get(1)?.sampleCount).toBeUndefined()
})

test("line charts reject bar options", () => {
	const line = {
		...saved, chart: "line", orientation: null, bar_mode: null,
		x: ["2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z"],
	}
	expect(chartForDisplay(parseChart(line)).kind).toBe("line")
	expect(() => parseChart({ ...line, orientation: "vertical" })).toThrow("Invalid evaluation chart")
})
