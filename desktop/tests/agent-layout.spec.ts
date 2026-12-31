import { expect, type ElectronApplication, type Locator, type Page, type TestInfo } from "@playwright/test"
import type { ServerResponse } from "node:http"
import { writeFile } from "node:fs/promises"
import { test, emit, message, prepareRun, start } from "./run-fixture"
import { captureNative, setNativeViewport } from "./native"
import type { Backend } from "./selection-fixture"

type Box = { left: number; top: number; right: number; bottom: number }
type Hud = { app: ElectronApplication; page: Page; panel: Locator; stream: ServerResponse; theme: string; shown: number }

const seed = "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAECAIAAAA8r+mnAAAAEUlEQVR4nGNQOJCAFTFQTwIAyM0oAY5QpvwAAAAASUVORK5CYII="
const images = "projects/demo/images"
const names = ["Alley", "Bar", "Counter"]
const wide = [1260, 780, 1]
const medium = [875, 780, 1]
const narrow = [640, 780, 1.25]
const word = "WRAP_" + "abcdefghijklmnopqrstuvwxyz0123456789".repeat(24)
const paragraph = "The old harbour is a ten-minute walk from the station. Its warehouses now hold small bars and galleries, most of them seat ten people, and the last tram home leaves after midnight."

const picture = (name: string) => `![${name}](${images}/${name}.png)`
const link = (name: string) => `[${name} video](https://example.invalid/${name})`
const rawPicture = (name: string) => `<img src="${images}/${name}.png" alt="${name}">`
const rawLink = (name: string) => `<a href="https://example.invalid/${name}">${name} video</a>`

const tables = [
	`Even one unbroken token must wrap within the panel: ${word}`,
	"```text\nCODE_" + "0123456789abcdef".repeat(80) + "\n```",
	[
		"| Work item | Hours | Work summary and next steps |",
		"| --- | ---: | --- |",
		"| Requirements review | 7.5 | Reviewed the application requirements with the project team, documented open questions, and agreed on the next implementation steps. |",
		`| Long references | 1.0 | [https://example.invalid/${word}](https://example.invalid/${word}) and \`${word}\` |`,
	].join("\n"),
	[
		"| Date | Weekday | Onboarding Hours | Onboarding Cumulative | Research & Analysis Hours | Research & Analysis Cumulative | Day Total | Cumulative Total | Explanation |",
		"| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
		"| 2026-08-03 | Monday | 2.0 | 2.0 | 0.0 | 0.0 | 4.0 | 4.0 | Onboarding and introduction: Going through project details and sorting out practicalities. |",
	].join("\n"),
].join("\n\n")

const captioned = {
	"Captioned images in Markdown cells": ["| | | |", "| --- | --- | --- |", `| ${names.map(name => `${picture(name)}<br>${link(name)}`).join(" | ")} |`].join("\n"),
	"Captioned images in a written table": `<table><tr>${names.map(name => `<td>${rawPicture(name)}<br>${rawLink(name)}</td>`).join("")}</tr></table>`,
}
const besideText = {
	"Paragraph beside an image in Markdown cells": ["| | |", "| --- | --- |", `| ${picture("Alley")} | ${paragraph} |`].join("\n"),
	"Paragraph beside an image in a written table": `<table><tr><td>${rawPicture("Alley")}</td><td>${paragraph}</td></tr></table>`,
}

const middle = (box: Box) => (box.top + box.bottom) / 2
const near = (one: number, other: number) => Math.abs(one - other) <= 1
const centered = (box: Box, other: Box) => near((box.left + box.right) / 2, (other.left + other.right) / 2)
const beside = (box: Box, other: Box) => box.left >= other.right - 1 && Math.abs(middle(box) - middle(other)) <= 2
const under = (box: Box, other: Box) => box.top >= other.bottom - 1 && near(box.left, other.left)
const row = (boxes: Box[]) => boxes.every((box, index) => index === 0 || (near(box.top, boxes[0].top) && box.left >= boxes[index - 1].right - 1))
const column = (boxes: Box[]) => boxes.every((box, index) => index === 0 || under(box, boxes[index - 1]))

async function open(app: ElectronApplication, page: Page, backend: Backend, theme: string): Promise<Hud> {
	const png = Buffer.from(await app.evaluate(({ nativeImage }, source) =>
		nativeImage.createFromBuffer(Buffer.from(source, "base64")).resize({ width: 480, height: 360 }).toPNG().toString("base64"), seed), "base64")
	for (const name of names) {
		backend.handlers.set(`GET /files/${images}/${name}.png`, response => {
			response.writeHead(200, { "Content-Type": "image/png" })
			response.end(png)
		})
	}
	const run = prepareRun(backend)
	await start(page, backend)
	await expect.poll(() => run.streams.length).toBe(1)
	if (theme === "light") await page.getByRole("button", { name: "Toggle color theme" }).click()
	return { app, page, panel: page.locator(".agent-hud__replyBox--agent"), stream: run.streams[0], theme, shown: 0 }
}

async function show(hud: Hud, testInfo: TestInfo, [width, height]: number[], title: string, content: string) {
	emit(hud.stream, message(++hud.shown, `### ${title}\n\n${content}`))
	await expect(hud.panel.getByRole("heading", { name: title, exact: true })).toBeVisible()
	for (const image of await hud.panel.locator(".agent-hud__image-preview img").all()) {
		await image.scrollIntoViewIfNeeded()
		await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.naturalWidth)).toBe(480)
	}
	await hud.panel.locator(".agent-hud__markdown > :last-child").scrollIntoViewIfNeeded()
	const name = `${title.toLowerCase().replaceAll(" ", "-")}-${hud.theme}-${width}.png`
	const screenshot = testInfo.outputPath(name)
	await writeFile(screenshot, (await captureNative(hud.app, hud.page, width, height))!)
	await testInfo.attach(name, { path: screenshot, contentType: "image/png" })
	return hud.panel.locator(".agent-hud__replyBox-scroll").evaluate(scroller => {
		const box = (rect: DOMRect) => ({ left: rect.left, top: rect.top, right: rect.right, bottom: rect.bottom })
		const boxes = (selector: string) => Array.from(scroller.querySelectorAll(selector), element => box(element.getBoundingClientRect()))
		const text = document.createRange()
		text.selectNodeContents(scroller.querySelector(".agent-hud__markdown > :last-child")!.firstChild!)
		return {
			sideways: Math.max(document.documentElement.scrollWidth - innerWidth, scroller.scrollWidth - scroller.clientWidth),
			message: boxes(".agent-hud__markdown")[0],
			images: boxes(".agent-hud__image-preview"),
			links: Array.from(scroller.querySelectorAll("a"), link => box(link.getClientRects()[0])),
			cells: boxes("td"),
			hidden: Array.from(scroller.querySelectorAll(".agent-hud__markdown-table-scroll"), table => table.scrollWidth - table.clientWidth),
			text: box(text.getBoundingClientRect()),
		}
	})
}

const fit = (scroller: Locator) => scroller.evaluate(scroller => {
	const cells = Array.from(scroller.querySelectorAll("th, td"))
	const style = getComputedStyle(cells[0])
	const context = document.createElement("canvas").getContext("2d")!
	context.font = `${style.fontSize} ${style.fontFamily}`
	return {
		hidden: scroller.scrollWidth - scroller.clientWidth,
		overflow: Math.max(...cells.map(cell => cell.scrollWidth - cell.clientWidth)),
		narrowest: Math.min(...cells.map(cell => cell.getBoundingClientRect().width)),
		tenCharacters: context.measureText("0000000000").width,
	}
})

const lines = (scroller: Locator, selector: string) => scroller.locator(selector).first().evaluate(element => {
	const range = document.createRange()
	range.selectNodeContents(element)
	return new Set(Array.from(range.getClientRects(), rect => Math.round(rect.top))).size
})

for (const theme of ["dark", "light"]) {
	test(`tables wrap inside the message panel and one too wide for it scrolls on its own in ${theme}`, async ({ desktop: { app, page }, backend }, testInfo) => {
		const hud = await open(app, page, backend, theme)
		const ordinary = hud.panel.locator(".agent-hud__markdown-table-scroll", { has: page.getByRole("columnheader", { name: "Work item", exact: true }) })
		const many = hud.panel.locator(".agent-hud__markdown-table-scroll", { has: page.getByRole("columnheader", { name: "Date", exact: true }) })
		for (const size of [wide, narrow]) {
			await setNativeViewport(app, page, size[0], size[1], size[2])
			expect((await show(hud, testInfo, size, "Tables", tables)).sideways).toBe(0)
			const fitted = await fit(ordinary)
			expect(fitted.hidden).toBe(0)
			expect(fitted.overflow).toBeLessThanOrEqual(1)
			await expect(ordinary.locator("td:nth-child(2)").first()).toHaveCSS("text-align", "right")
			for (const selector of ["tbody td:last-child", "a", "code"]) expect(await lines(ordinary, selector)).toBeGreaterThan(1)
			const columns = await fit(many)
			expect(columns.overflow).toBeLessThanOrEqual(1)
			expect(columns.narrowest).toBeGreaterThanOrEqual(columns.tenCharacters - 1)
			if (size === narrow) {
				expect(await lines(ordinary, "th:last-child")).toBeGreaterThan(1)
				expect(columns.hidden).toBeGreaterThan(0)
			} else expect(columns.hidden).toBe(0)
		}
	})

	test(`source links sit below the image while separate paragraphs and inline images keep their layout in ${theme}`, async ({ desktop: { app, page }, backend }, testInfo) => {
		const hud = await open(app, page, backend, theme)
		for (const size of [wide, narrow]) {
			await setNativeViewport(app, page, size[0], size[1], size[2])
			for (const [title, separator] of [["Link on the next line", "\n"], ["Link after a break", "<br>"], ["Link on the same line", " "]]) {
				const shown = await show(hud, testInfo, size, title, `${picture("Alley")}${separator}${link("Alley")}`)
				expect(centered(shown.images[0], shown.message)).toBe(true)
				expect(centered(shown.links[0], shown.images[0])).toBe(true)
				expect(shown.links[0].top).toBeGreaterThanOrEqual(shown.images[0].bottom)
				expect(shown.sideways).toBe(0)
			}
			const parted = await show(hud, testInfo, size, "Link after a blank line", `${picture("Alley")}\n\n${link("Alley")}`)
			expect(centered(parted.images[0], parted.message)).toBe(true)
			expect(parted.links[0].top).toBeGreaterThanOrEqual(parted.images[0].bottom)
			expect(near(parted.links[0].left, parted.message.left)).toBe(true)
			const several = await show(hud, testInfo, size, "Images on consecutive lines", names.map(picture).join("\n"))
			expect(size === narrow ? column(several.images) : row(several.images)).toBe(true)
			const after = await show(hud, testInfo, size, "Text on the line before", `Text before the image.\n${picture("Alley")}`)
			expect(size === narrow ? under(after.images[0], after.text) : beside(after.images[0], after.text)).toBe(true)
			for (const shown of [parted, several, after]) expect(shown.sideways).toBe(0)
		}
	})

	test(`seven captioned images reflow with the panel in ${theme}`, async ({ desktop: { app, page }, backend }, testInfo) => {
		const hud = await open(app, page, backend, theme)
		const gallery = [...names, ...names, "Alley"].map(name => `${picture(name)}<br>**${name}**<br>${link(name)}`).join("\n\n")
		for (const [size, columns] of [[wide, 3], [medium, 2], [narrow, 1]] as const) {
			await setNativeViewport(app, page, size[0], size[1], size[2])
			const shown = await show(hud, testInfo, size, "Places to visit", gallery)
			await expect(hud.panel.getByRole("heading", { name: "Places to visit" })).toHaveCSS("text-align", "center")
			expect(shown.sideways).toBe(0)
			expect(shown.cells).toHaveLength(0)
			expect(shown.images).toHaveLength(7)
			for (const [i, image] of shown.images.entries()) {
				expect(centered(shown.links[i], image)).toBe(true)
				expect(shown.links[i].top).toBeGreaterThanOrEqual(image.bottom)
				if (i % columns) expect(row([shown.images[i - 1], image])).toBe(true)
				else if (i) expect(image.top).toBeGreaterThan(shown.links[i - 1].bottom)
			}
		}
	})

	test(`headings, prose and standalone breaks separate image rows in ${theme}`, async ({ desktop: { app, page }, backend }, testInfo) => {
		const hud = await open(app, page, backend, theme)
		const pair = [picture("Alley"), `${picture("Bar")}<br>${link("Bar")}`]
		const content = [
			...pair, "### More places", ...pair, "### Directions", paragraph,
			'<h3 align="left">One more stop</h3>', picture("Alley"), "<br>", `${picture("Counter")}  \n${paragraph}`,
		]
		const shown = await show(hud, testInfo, wide, "Separate groups", content.join("\n\n"))
		await expect(hud.panel.getByRole("heading", { name: "More places" })).toHaveCSS("text-align", "center")
		await expect(hud.panel.getByRole("heading", { name: "Directions" })).toHaveCSS("text-align", "left")
		await expect(hud.panel.getByRole("heading", { name: "One more stop" })).toHaveCSS("text-align", "left")
		expect(shown.sideways).toBe(0)
		expect(shown.images).toHaveLength(6)
		expect(row(shown.images.slice(0, 2))).toBe(true)
		expect(row(shown.images.slice(2, 4))).toBe(true)
		expect(shown.images[2].top).toBeGreaterThan(shown.links[0].bottom)
		expect(shown.images[4].top).toBeGreaterThan(shown.links[1].bottom)
		expect(shown.images[5].top).toBeGreaterThan(shown.images[4].bottom)
		for (const image of shown.images.slice(4)) expect(centered(image, shown.message)).toBe(true)
		expect(shown.text.right - shown.text.left).toBeLessThanOrEqual(360)
	})

	test(`images in table cells form a row with a caption under each or a paragraph beside in ${theme}`, async ({ desktop: { app, page }, backend }, testInfo) => {
		const hud = await open(app, page, backend, theme)
		for (const size of [wide, narrow]) {
			await setNativeViewport(app, page, size[0], size[1], size[2])
			for (const [title, content] of Object.entries(captioned)) {
				const shown = await show(hud, testInfo, size, title, content)
				expect(row(shown.images)).toBe(true)
				expect(shown.links.map((caption, index) => under(caption, shown.images[index]))).toEqual([true, true, true])
				expect([shown.sideways, ...shown.hidden]).toEqual([0, 0])
			}
			for (const [title, content] of Object.entries(besideText)) {
				const shown = await show(hud, testInfo, size, title, content)
				expect(row(shown.cells)).toBe(true)
				expect(shown.images[0].right).toBeLessThanOrEqual(shown.cells[0].right)
				expect([shown.sideways, ...shown.hidden]).toEqual([0, 0])
			}
		}
	})
}

test("an image inside a tag the HUD does not allow is not shown", async ({ desktop: { app, page }, backend }, testInfo) => {
	const hud = await open(app, page, backend, "dark")
	await setNativeViewport(app, page, wide[0], wide[1], wide[2])
	const shown = await show(hud, testInfo, wide, "Image inside a div", `<div>${rawPicture("Alley")}</div>`)
	expect(shown.images).toEqual([])
	await expect(hud.panel.locator("img")).toHaveCount(0)
})
