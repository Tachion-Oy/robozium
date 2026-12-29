import { expect, test } from "@playwright/test"
import { parseChart } from "../renderer/src/charts/chart-api"
import { chartForDisplay } from "../renderer/src/charts/chart-model"

const saved = {
	version: 1, chart: "bar", title: "Outputs", x_label: "Day", y_label: "Calls", hue: "model",
	x: ["Monday", "Tuesday"],
	series: [{ name: "A", points: [[0, 0]] }, { name: "B", points: [[1, null]] }],
}

test("legacy bars keep their original slots without rewriting the saved document", () => {
	const document = parseChart(saved)
	const chart = chartForDisplay(document)
	expect(chart).toMatchObject({
		kind: "bar", mode: "grouped", orientation: "horizontal", reserveMissingHorizontalSlots: true,
	})
	expect(chart.series[0].points.get(0)?.value).toBe(0)
	expect(chart.series[0].points.has(1)).toBe(false)
	expect(chart.series[1].points.get(1)?.value).toBeNull()
	expect(chart.series[1].hasSampleCounts).toBe(false)
	expect(document).toEqual(saved)
})

test("sample counts distinguish absent, unknown and zero", () => {
	const document = parseChart({
		...saved, version: 2, orientation: "horizontal", bar_mode: "grouped", segment: null,
		series: [
			{ name: "A", points: [[0, 0, 0], [1, null, null]] },
			{ name: "B", points: [[1, 1]] },
		],
	})
	const chart = chartForDisplay(document)
	expect(chart).toMatchObject({ kind: "bar", reserveMissingHorizontalSlots: false })
	const [a, b] = chart.series
	expect(a.points.get(0)?.sampleCount).toBe(0)
	expect(a.points.get(1)?.sampleCount).toBeNull()
	expect(b.points.get(1)?.sampleCount).toBeUndefined()
})

test("both line formats produce the same display data and reject bar options", () => {
	const line = { ...saved, chart: "line", x: ["2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z"] }
	const current = { ...line, version: 2, orientation: null, bar_mode: null, segment: null }
	expect(chartForDisplay(parseChart(current))).toEqual(chartForDisplay(parseChart(line)))
	expect(() => parseChart({ ...current, orientation: "vertical" })).toThrow("Invalid evaluation chart")
})
