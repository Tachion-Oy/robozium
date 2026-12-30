import { existsSync } from "node:fs"
import { expect } from "@playwright/test"
import { setNativeViewport, waitForPanelLayout } from "./native"
import { delta, emit, message, output, prepareRun, start, test } from "./run-fixture"

const folder = "projects/demo/evaluations"
const bar = {
	version: 1, chart: "bar", title: "Error rate", x_label: "Project", y_label: "Errors (%)",
	hue: null, x: ["testing", "winter-japan", "gigs", "timesheets"],
	series: [{ name: "", points: [[0, 2.86], [1, 0.17], [2, 0], [3, null]] }],
}
const model = "deepseek/deepseek-v4.1-flash-1214"
const latency = {
	version: 3, chart: "line", title: "Daily mean latency", x_label: "Day (UTC)", y_label: "Latency (ms)", hue: "model",
	orientation: null, bar_mode: null, segment: null,
	caption: "Mean time from request start to first visible content. Calls without content timestamps are excluded.",
	x: [22, 23, 25, 27, 28].map(day => `2026-12-${day}T00:00:00Z`),
	series: [
		{ name: model, points: [[0, 1442], [1, 3136.1], [2, 1924.7], [3, 1308], [4, 1595.8]] },
		{ name: "gemini-4-neon", points: [[4, 6768]] },
	],
}
const throughput = {
	...latency, title: "Daily mean throughput", y_label: "Tokens per second", caption: undefined,
	series: [
		{ name: "gemini-4-neon", points: [[4, 86.5]] },
		{ name: model, points: [[0, 236.5], [1, 390], [2, 349.5], [3, 318.9], [4, 238.6]] },
	],
}
const markdown = (name: string) => `![${name}](${folder}/${name}.chart.json)`

test("evaluation charts reflow, switch themes, inspect points and expand in place", async ({ desktop: { app, page }, backend }, testInfo) => {
	const charts = { bar, latency, throughput }
	for (const [name, data] of Object.entries(charts)) {
		backend.handlers.set(`GET /files/${folder}/${name}.chart.json`, response => {
			response.setHeader("Content-Type", "application/json")
			response.end(JSON.stringify(data))
		})
	}
	const run = prepareRun(backend)
	await start(page, backend)
	await setNativeViewport(app, page, 1600, 1000, 1)
	await expect.poll(() => run.streams.length).toBe(1)
	emit(run.streams[0], message(1, Object.keys(charts).map(markdown).join("\n")))
	const group = output(page).locator(".chart-group")
	const figures = group.getByRole("figure")
	await expect(figures).toHaveCount(3)
	const plot = figures.nth(1).getByRole("slider")
	await expect(plot.locator("circle")).toHaveCount(6)
	await waitForPanelLayout(page)
	const columns = () => figures.evaluateAll(items => new Set(items.map(item => item.getBoundingClientRect().left)).size)
	const color = () => plot.locator("circle").first().evaluate(dot => getComputedStyle(dot).fill)
	const dark = await color()
	expect(await columns()).toBe(3)
	expect(await figures.last().locator("circle").last().evaluate(dot => getComputedStyle(dot).fill)).toBe(dark)
	await testInfo.attach("dark", { body: await group.screenshot({ animations: "disabled", caret: "hide" }), contentType: "image/png" })
	const area = plot.locator("rect[fill=transparent]")
	const width = await area.evaluate(rect => rect.getBoundingClientRect().width)
	await area.hover({ position: { x: width / 6, y: 30 } })
	await expect(plot).toHaveAttribute("aria-valuetext", /12-23.*3136.1/)
	await plot.press("Home")
	await expect(plot).toHaveAttribute("aria-valuetext", /12-22.*1442/)
	await plot.press("ArrowRight")
	await expect(plot).toHaveAttribute("aria-valuetext", /12-23.*3136.1/)
	const expand = group.getByRole("button", { name: "Expand Daily mean latency" })
	await expand.click()
	const dialog = page.getByRole("dialog", { name: latency.title })
	await expect(dialog).toBeVisible()
	await expect(dialog.locator("circle")).toHaveCount(6)
	await expect(dialog.getByText(latency.caption)).toBeVisible()
	await expect(dialog.getByRole("slider")).toHaveAttribute("aria-valuetext", /12-28.*6768/)
	await page.keyboard.press("Escape")
	await expect(expand).toBeFocused()
	await page.getByRole("button", { name: "Toggle color theme" }).click()
	await waitForPanelLayout(page)
	await expect(page.locator("html")).toHaveAttribute("data-theme", "light")
	await expect(page.locator("html[data-theme-switching]")).toHaveCount(0)
	await expect.poll(color).not.toBe(dark)
	await testInfo.attach("light", { body: await group.screenshot({ animations: "disabled", caret: "hide" }), contentType: "image/png" })
	await setNativeViewport(app, page, 640, 420, 1.25)
	expect(await columns()).toBe(1)
	const caption = figures.nth(1).getByText(latency.caption)
	expect(await caption.evaluate(el => el.clientHeight / parseFloat(getComputedStyle(el).lineHeight))).toBeGreaterThan(1)
	await expect(figures.nth(1)).toContainText(model)
	expect(backend.requests.filter(r => r.path.endsWith(".chart.json"))).toHaveLength(3)
	await expect.poll(() => group.evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1)
})

test("model colors stay distinct and consistent beyond eight names in a reply", async ({ desktop: { page }, backend }) => {
	const run = prepareRun(backend)
	for (const names of ["ABCDEFGH", "IA"]) {
		const series = Array.from(names, name => ({ name, points: [[0, 1]] }))
		backend.handlers.set(`GET /files/${folder}/${names}.chart.json`, response =>
			response.end(JSON.stringify({ ...bar, x: ["testing"], hue: "model", series })))
	}
	await start(page, backend)
	await expect.poll(() => run.streams.length).toBe(1)
	emit(run.streams[0], message(1, [markdown("ABCDEFGH"), markdown("IA")].join("  \n")))
	const swatches = output(page).locator(".chart-key span:first-child")
	await expect(swatches).toHaveCount(10)
	for (const theme of ["dark", "light"]) {
		if (theme === "light") await page.getByRole("button", { name: "Toggle color theme" }).click()
		await expect(page.locator("html")).toHaveAttribute("data-theme", theme)
		await waitForPanelLayout(page)
		const colors = await swatches.evaluateAll(nodes => nodes.map(n => getComputedStyle(n).backgroundColor))
		expect(colors).not.toContain("rgba(0, 0, 0, 0)")
		expect(colors[9]).toBe(colors[0])
		expect(new Set(colors).size).toBe(9)
	}
})

test("an invalid chart leaves its neighbors usable and history restores the saved values", async ({ desktop: { page }, backend }) => {
	const run = prepareRun(backend)
	backend.handlers.set(`GET /files/${folder}/bar.chart.json`, response => response.end(JSON.stringify(bar)))
	backend.handlers.set(`GET /files/${folder}/bad.chart.json`, response => response.end('{"version":99}'))
	await start(page, backend)
	await expect.poll(() => run.streams.length).toBe(1)
	emit(run.streams[0], message(1, [markdown("bad"), markdown("bar")].join("\n")))
	const panel = output(page)
	await expect(panel.getByRole("status").filter({ hasText: "bad" })).toContainText("bad — Chart unavailable")
	const plot = panel.getByRole("slider")
	await plot.press("End")
	await expect(plot).toHaveAttribute("aria-valuetext", /timesheets.*N\/A/)
	await plot.press("ArrowLeft")
	await expect(plot).toHaveAttribute("aria-valuetext", /gigs.*0/)
	await panel.getByRole("button", { name: /Expand/ }).click()
	emit(run.streams[0], delta(2, "Streaming reply"))
	await expect(panel).toContainText("Streaming reply")
	await expect(page.getByRole("dialog", { name: bar.title })).toBeVisible()
	emit(run.streams[0], message(3, "Next message", "live"))
	await expect(panel).toContainText("Next message")
	await page.keyboard.press("Escape")
	await expect(panel).toBeFocused()
	await page.getByRole("button", { name: "Previous agent message" }).click()
	await expect(plot).toContainText("2.86")
})

test("export saves a high-resolution PNG through the desktop dialog", async ({ desktop: { app, page }, backend }, testInfo) => {
	for (const [name, data] of Object.entries({ bar, latency })) {
		backend.handlers.set(`GET /files/${folder}/${name}.chart.json`, response => response.end(JSON.stringify(data)))
	}
	const run = prepareRun(backend)
	await start(page, backend)
	await expect.poll(() => run.streams.length).toBe(1)
	await setNativeViewport(app, page, 1260, 780, 1)
	emit(run.streams[0], message(1, [markdown("bar"), markdown("latency")].join("\n")))
	for (const chart of [latency, bar]) {
		if (chart === bar) {
			await page.getByRole("button", { name: "Toggle color theme" }).click()
			await expect(page.locator("html")).toHaveAttribute("data-theme", "light")
			await expect(page.locator("html[data-theme-switching]")).toHaveCount(0)
		}
		await output(page).getByRole("button", { name: `Expand ${chart.title}` }).click()
		const dialog = page.getByRole("dialog", { name: chart.title })
		if (chart === latency) {
			await expect(dialog.locator("circle")).toHaveCount(6)
			await expect(dialog.getByText(latency.caption)).toBeVisible()
		}
		const path = testInfo.outputPath(`${chart.chart}.png`)
		const save = dialog.getByRole("button", { name: "Export PNG" })
		if (chart === bar) {
			await app.evaluate(({ dialog }, filePath) => {
				let count = 0
				dialog.showSaveDialog = async () => ({ canceled: count++ > 0, filePath })
			}, path + ".txt")
			await save.click()
			await expect(dialog.getByRole("alert")).toBeVisible()
			await save.click()
			await expect(save).toBeEnabled()
			await expect(dialog.getByRole("alert")).toHaveCount(0)
			expect(existsSync(path + ".txt")).toBe(false)
		}
		await app.evaluate(({ dialog }, filePath) => {
			dialog.showSaveDialog = async () => ({ canceled: false, filePath })
		}, path)
		const size = await dialog.getByRole("figure").evaluate(node => {
			const box = node.getBoundingClientRect()
			return { width: Math.ceil(box.width * 2), height: Math.ceil(box.height * 2) }
		})
		await save.click()
		await expect.poll(() => app.evaluate(({ nativeImage }, file) => nativeImage.createFromPath(file).getSize(), path)).toEqual(size)
		await testInfo.attach(chart.chart, { path, contentType: "image/png" })
		await page.keyboard.press("Escape")
	}
})

test("PNG export shapes wrapped Arabic labels one complete line at a time", async ({ desktop: { app, page }, backend }) => {
	const title = "زمن الاستجابة اليومي ".repeat(9).trim()
	const caption = "Median time to first visible content."
	backend.handlers.set(`GET /files/${folder}/bar.chart.json`, response => response.end(JSON.stringify({
		...bar, version: 3, orientation: "horizontal", bar_mode: "grouped", segment: null, title, caption,
	})))
	const run = prepareRun(backend)
	await start(page, backend)
	await expect.poll(() => run.streams.length).toBe(1)
	emit(run.streams[0], message(1, markdown("bar")))
	await output(page).getByRole("button", { name: `Expand ${title}` }).click()
	const dialog = page.getByRole("dialog", { name: title })
	const lines = await dialog.getByText(title).evaluateHandle(label => {
		label.style.direction = "rtl"
		label.style.width = "15em"
		const drawn: string[] = []
		const { fillText } = CanvasRenderingContext2D.prototype
		CanvasRenderingContext2D.prototype.fillText = function (text, x, y) {
			drawn.push(text)
			fillText.call(this, text, x, y)
		}
		return drawn
	})
	await app.evaluate(({ dialog }) => {
		dialog.showSaveDialog = async () => ({ canceled: true, filePath: "" })
	})
	const save = dialog.getByRole("button", { name: "Export PNG" })
	await save.click()
	await expect(save).toBeEnabled()
	const drawn = await lines.jsonValue()
	const arabic = drawn.filter(line => /\p{Script=Arabic}/u.test(line))
	expect(arabic.length).toBeGreaterThan(1)
	expect(arabic.join(" ")).toBe(title)
	expect(drawn).toContain(caption)
})

test("chart saving rejects invalid bytes and untrusted documents", async ({ desktop: { app, page } }) => {
	const save = () => page.evaluate(() => window.robozium.saveChartPng(new Uint8Array([0])))
	await expect(save()).rejects.toThrow("Invalid chart PNG")
	await app.evaluate(async ({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].loadURL("data:text/html,untrusted"))
	await page.waitForURL("data:text/html,untrusted")
	await expect(save()).rejects.toThrow("Unauthorized desktop operation")
})

const outcomes = {
	...bar, version: 2, orientation: "vertical", bar_mode: "percent", title: "Weekly outcomes",
	x_label: "Week", y_label: "Outputs", x: ["2026-12-21", "2026-12-28"], hue: "model", segment: "outcome",
	series: [
		{ name: model, segment: "accepted", points: [[0, 3, 4], [1, 0, 0]] },
		{ name: model, segment: "rejected", points: [[0, 1, 4], [1, null, 0]] },
		{ name: "GLM", segment: "accepted", points: [[0, 6, 6]] },
	],
}

test("weekly stacks normalize within each model and skip absent bars", async ({ desktop: { page }, backend }) => {
	backend.handlers.set(`GET /files/${folder}/outcomes.chart.json`, response => response.end(JSON.stringify(outcomes)))
	const run = prepareRun(backend)
	await start(page, backend)
	await expect.poll(() => run.streams.length).toBe(1)
	emit(run.streams[0], message(1, markdown("outcomes")))
	const plot = output(page).getByRole("slider")
	await expect(plot.locator(".chart-track")).toHaveCount(3)
	expect(await plot.locator(".chart-track span").evaluateAll(items => items.map(el => (el as HTMLElement).style.height)))
		.toEqual(["75%", "25%", "100%", "0%", "0%"])
	await expect(plot).toHaveAttribute("aria-valuetext", /accepted 3 \(n=4\).*rejected 1.*GLM/)
	await plot.press("End")
	await expect(plot).toHaveAttribute("aria-valuetext", /accepted 0.*rejected N\/A/)
	await expect(plot).not.toHaveAttribute("aria-valuetext", /GLM/)
})

test("saved version one bars retain absent series slots", async ({ desktop: { page }, backend }) => {
	const saved = { ...bar, hue: "model", series: [
		{ name: "A", points: bar.series[0].points }, { name: "B", points: [[1, 2]] },
	] }
	backend.handlers.set(`GET /files/${folder}/saved.chart.json`, response => response.end(JSON.stringify(saved)))
	const run = prepareRun(backend)
	await start(page, backend)
	await expect.poll(() => run.streams.length).toBe(1)
	emit(run.streams[0], message(1, markdown("saved")))
	const labels = ["2.86", "—", "0.17", "2", "0", "—", "N/A", "—"]
	await expect(output(page).locator(".chart-bar")).toHaveText(labels)
	await output(page).getByRole("button", { name: "Expand Error rate" }).click()
	const dialog = page.getByRole("dialog")
	const orientation = dialog.getByLabel("Bar orientation")
	await expect(dialog.locator(".chart-bar")).toHaveText(labels)
	await orientation.selectOption("vertical")
	await expect(dialog.locator(".chart-bar")).toHaveCount(5)
	await orientation.selectOption("horizontal")
	await expect(dialog.locator(".chart-bar")).toHaveText(labels)
})

test("expanded bar controls reflow and export the selected layout without reloading", async ({ desktop: { app, page }, backend }, testInfo) => {
	for (const [name, data] of Object.entries({ bar, outcomes })) {
		backend.handlers.set(`GET /files/${folder}/${name}.chart.json`, response => response.end(JSON.stringify(data)))
	}
	const run = prepareRun(backend)
	await start(page, backend)
	await expect.poll(() => run.streams.length).toBe(1)
	emit(run.streams[0], message(1, [markdown("bar"), markdown("outcomes")].join("\n")))
	const dialog = page.getByRole("dialog")
	const orientation = dialog.getByLabel("Bar orientation")
	const layout = dialog.getByLabel("Bar layout")
	await output(page).getByRole("button", { name: "Expand Error rate" }).click()
	await expect(orientation).toHaveValue("horizontal")
	await expect(layout).toHaveCount(0)
	await orientation.selectOption("vertical")
	await expect(dialog.locator(".chart-columns")).toBeVisible()
	await page.keyboard.press("Escape")
	await setNativeViewport(app, page, 640, 420, 1.25)
	for (const theme of ["dark", "light"]) {
		if (theme === "light") await page.getByRole("button", { name: "Toggle color theme" }).click()
		await waitForPanelLayout(page)
		await output(page).getByRole("button", { name: "Expand Weekly outcomes" }).click()
		await expect(orientation).toHaveValue("vertical")
		await expect(layout).toHaveValue("percent")
		await layout.selectOption("grouped")
		await expect(dialog.locator(".chart-track")).toHaveCount(5)
		await layout.selectOption("stacked")
		await expect(dialog.locator(".chart-track")).toHaveCount(3)
		await orientation.selectOption("horizontal")
		const first = dialog.locator(".chart-track span").first()
		expect(await first.evaluate(el => (el as HTMLElement).style.width)).toBe("50%")
		await layout.selectOption("percent")
		expect(await first.evaluate(el => (el as HTMLElement).style.width)).toBe("75%")
		expect(await dialog.evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1)
		const path = testInfo.outputPath(theme + ".png")
		await app.evaluate(({ dialog }, filePath) => {
			dialog.showSaveDialog = async () => ({ canceled: false, filePath })
		}, path)
		const rectangles = await page.evaluateHandle(() => {
			const drawn: number[][] = []
			const { fillRect } = CanvasRenderingContext2D.prototype
			CanvasRenderingContext2D.prototype.fillRect = function (x, y, width, height) {
				drawn.push([x, y, width, height])
				fillRect.call(this, x, y, width, height)
			}
			return drawn
		})
		await dialog.getByRole("button", { name: "Export PNG" }).click()
		await expect.poll(() => existsSync(path)).toBe(true)
		const [, track, accepted, rejected] = await rectangles.jsonValue()
		expect(track[2]).toBeGreaterThan(track[3])
		expect(accepted[2] / track[2]).toBeCloseTo(0.75)
		expect(rejected[2] / track[2]).toBeCloseTo(0.25)
		expect(rejected[0]).toBeCloseTo(accepted[0] + accepted[2])
		expect(rejected[1]).toBe(accepted[1])
		await testInfo.attach(theme, { path, contentType: "image/png" })
		await page.keyboard.press("Escape")
	}
	expect(backend.requests.filter(r => r.path.endsWith(".chart.json"))).toHaveLength(2)
})

test("twenty weeks retain the complete category key in the exported figure", async ({ desktop: { page }, backend }) => {
	const x = Array.from({ length: 20 }, (_, i) => new Date(Date.UTC(2026, 0, 5 + i * 7)).toISOString().slice(0, 10))
	const series = ["GLM", model].flatMap(name => ["accepted", "rejected"].map(segment => ({
		name, segment, points: x.map((_, i) => [i, i]),
	})))
	backend.handlers.set(`GET /files/${folder}/weeks.chart.json`, response =>
		response.end(JSON.stringify({ ...outcomes, x, series })))
	const run = prepareRun(backend)
	await start(page, backend)
	await expect.poll(() => run.streams.length).toBe(1)
	emit(run.streams[0], message(1, markdown("weeks")))
	await output(page).getByRole("button", { name: "Expand Weekly outcomes" }).click()
	const figure = page.getByRole("dialog").getByRole("figure")
	await expect(figure.locator(".chart-track")).toHaveCount(40)
	await expect(figure.locator(".chart-categories span")).toHaveText(x.map((name, i) => `${i + 1}. ${name}`))
})
