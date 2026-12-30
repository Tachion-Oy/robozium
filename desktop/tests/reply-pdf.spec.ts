import { execFileSync } from "node:child_process"
import { existsSync } from "node:fs"
import type { ServerResponse } from "node:http"
import { expect } from "@playwright/test"
import { setNativeViewport } from "./native"
import { delta, emit, message, output, prepareRun, replyBox, start, test } from "./run-fixture"

const folder = "projects/demo/evaluations"
const x = Array.from({ length: 10 }, (_, i) => `2026-03-${10 + i}T00:00:00Z`)
const points = x.map((_, i) => [i, i + 1, 25])
const layouts = ["line", "horizontal", "vertical", "stacked", "percent", "line", "vertical", "percent"]

test("export prints only the selected complete reply, with all eight charts", async ({ desktop: { app, page }, backend }, info) => {
	const charts = layouts.map((layout, i) => {
		const line = layout === "line"
		const stacked = layout === "percent" || layout === "stacked"
		const data = {
			version: 3, title: `Figure ${i}`, caption: `Description ${i}`, chart: line ? "line" : "bar",
			x, x_label: "Day", y_label: "Calls", hue: "model", segment: stacked ? "outcome" : null,
			orientation: line ? null : layout === "horizontal" ? "horizontal" : "vertical",
			bar_mode: line ? null : stacked ? layout : "grouped",
			series: stacked ? ["accepted", "rejected"].map(segment => ({ name: "Alpha", segment, points }))
				: [{ name: "Alpha", points }],
		}
		backend.handlers.set(`GET /files/${folder}/${i}.chart.json`, response => response.end(JSON.stringify(data)))
		return `![chart](${folder}/${i}.chart.json)`
	})
	backend.handlers.set("GET /files/projects/demo/logo.png", response => {
		response.writeHead(200, { "Content-Type": "image/png" })
		response.end(Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAgAAAAECAIAAAA8r+mnAAAAEUlEQVR4nGNQOJCAFTFQTwIAyM0oAY5QpvwAAAAASUVORK5CYII=", "base64"))
	})
	const run = prepareRun(backend)
	await start(page, backend)
	await setNativeViewport(app, page, 640, 420, 1.25)
	await expect.poll(() => run.streams.length).toBe(1)
	const save = page.getByRole("button", { name: "Export PDF" })
	emit(run.streams[0], delta(1, "Still working"))
	await expect(output(page)).toContainText("Still working")
	await expect(save).toBeDisabled()
	emit(run.streams[0], message(2, [
		"# Weekly dashboard", "|Model|Calls|\n|---|---|\n|Beta|100|", "```\nsummary()\n```",
		charts.join("\n"), "![Logo](projects/demo/logo.png)", "End of dashboard",
	].join("\n\n"), "live"))
	emit(run.streams[0], message(3, "Latest message"))
	await expect(output(page)).toContainText("Latest message")
	await replyBox(page).fill("Private draft")
	await page.getByRole("button", { name: "Previous agent message" }).click()
	await expect(output(page).getByRole("heading")).toHaveText("Weekly dashboard")
	const path = info.outputPath("dashboard.pdf")
	await app.evaluate(({ dialog }, filePath) => {
		dialog.showSaveDialog = async () => ({ canceled: false, filePath })
	}, path)
	await save.click()
	await expect(save).toBeEnabled({ timeout: 20_000 })
	const text = execFileSync("pdftotext", ["-layout", path, "-"], { encoding: "utf8" })
	const pages = text.split("\f").filter(page => page.trim())
	expect(execFileSync("pdfinfo", [path], { encoding: "utf8" })).toContain("(A4)")
	expect(pages.length).toBeGreaterThan(1)
	expect(text).toMatch(/Weekly dashboard.*Beta.*summary\(\).*End of dashboard/s)
	expect(text).not.toMatch(/Latest message|Private draft|Export PDF|Loading|unavailable/)
	for (const i of layouts.keys()) {
		const page = pages.find(page => page.includes(`Figure ${i}`))
		expect(page).toContain(`Description ${i}`)
		expect(page).toContain("Alpha")
	}
	expect(text).toMatch(/10\.\s+2026-03-19T00:00:00Z/)
	expect(text).toContain("100% stacked")
	expect(execFileSync("pdfimages", ["-list", path], { encoding: "utf8" })).toMatch(/image\s+8\s+4/)
	await info.attach("dashboard", { path, contentType: "application/pdf" })
})

test("export handles unavailable assets, cancellation and write errors", async ({ desktop: { app, page }, backend }, info) => {
	const run = prepareRun(backend)
	await start(page, backend)
	await page.getByRole("button", { name: "Toggle color theme" }).click()
	await expect(page.locator("html")).toHaveAttribute("data-theme", "light")
	await expect.poll(() => run.streams.length).toBe(1)
	emit(run.streams[0], message(1, `![Missing](${folder}/missing.chart.json)\n\n![Photo](projects/demo/missing.png)`))
	await expect(output(page)).toContainText("Chart unavailable")
	const path = info.outputPath("missing.pdf")
	await app.evaluate(({ dialog }, file) => {
		let attempt = 0
		dialog.showSaveDialog = async () => ({
			canceled: ++attempt === 1, filePath: attempt === 3 ? file + "/bad.pdf" : file,
		})
	}, path)
	const save = page.getByRole("button", { name: "Export PDF" })
	await save.click()
	await expect(save).toBeEnabled()
	expect(existsSync(path)).toBe(false)
	await expect(page.getByRole("alert")).toHaveCount(0)
	await page.clock.install()
	const pending = new Promise<ServerResponse>(resolve => {
		backend.handlers.set("GET /files/projects/demo/missing.png", resolve)
	})
	await save.click()
	const stalled = await pending
	await page.clock.fastForward(10_001)
	await expect(save).toBeEnabled()
	stalled.writeHead(404).end()
	backend.handlers.delete("GET /files/projects/demo/missing.png")
	expect(execFileSync("pdftotext", [path, "-"], { encoding: "utf8" })).toMatch(/Chart unavailable.*Image unavailable/s)
	await save.click()
	await expect(page.getByRole("alert")).toContainText("PDF export failed")
	await expect(page.locator("#reply-print")).toHaveCount(0)
})
