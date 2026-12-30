import { expect, test } from "@playwright/test"
import { layoutBars } from "../renderer/src/charts/bar-layout"
import { parseChart } from "../renderer/src/charts/chart-api"
import { chartForDisplay } from "../renderer/src/charts/chart-model"

const saved = {
	version: 3, chart: "bar", title: "Outputs", x_label: "Day", y_label: "Calls", hue: "model",
	orientation: "horizontal", bar_mode: "stacked", segment: "outcome", x: ["Monday", "Tuesday"],
	series: [
		{ name: "A", segment: "accepted", points: [[0, 3], [1, 2]] },
		{ name: "A", segment: "rejected", points: [[0, 1], [1, null]] },
		{ name: "B", segment: "accepted", points: [[0, 8], [1, 0]] },
	],
}

function bars(document: unknown) {
	const chart = chartForDisplay(parseChart(document))
	if (chart.kind !== "bar") throw new Error("Expected bars")
	return layoutBars(chart)
}

test("an explicit null measurement makes the entire stack unavailable", () => {
	const [monday, tuesday] = bars(saved)
	expect(monday[0].total).toBe(4)
	expect(monday[0].segments).toEqual([
		{ series: 0, start: 0, length: 37.5 }, { series: 1, start: 37.5, length: 12.5 },
	])
	expect(tuesday[0].total).toBeNull()
	expect(tuesday[0].segments.map(part => part.length)).toEqual([0, 0])
	expect(tuesday[1].total).toBe(0)
})

test("percentage stacks use the individual total and handle a zero denominator", () => {
	const [monday, tuesday] = bars({ ...saved, bar_mode: "percent" })
	expect(monday[0].segments.map(part => part.length)).toEqual([75, 25])
	expect(monday[1].segments[0].length).toBe(100)
	expect(tuesday[1].segments[0].length).toBe(0)
})

test("negative and positive grouped values share one origin", () => {
	const series = [{ name: "A", points: [[0, -1], [1, 3]] }]
	const [negative, positive] = bars({ ...saved, series, segment: null, bar_mode: "grouped" })
	expect(negative[0].segments[0]).toMatchObject({ start: 0, length: 25 })
	expect(positive[0].segments[0]).toMatchObject({ start: 25, length: 75 })
})
