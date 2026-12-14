import { expect, type Page } from "@playwright/test"
import { writeFile } from "node:fs/promises"
import { test, json, view } from "./run-fixture"
import { captureNative, setNativeViewport, toast } from "./native"
import type { Backend } from "./selection-fixture"

type Dependency = {
	dependency_id: string; kind: string; redacted_metadata: Record<string, string>; status: "pending" | "available" | "unavailable"
	checked_at: string | null; latency_ms: number | null; reason_code: string | null; message: string | null
}
const dependency = (id: string, overrides: Partial<Dependency> = {}): Dependency => ({
	dependency_id: id, kind: "executable", redacted_metadata: { executable: id.split(":").at(-1) ?? id }, status: "available",
	checked_at: "2026-10-11T19:17:27Z", latency_ms: 1, reason_code: null, message: null, ...overrides,
})
const failure = dependency("network:diagnostic-test", {
	kind: "network_service", redacted_metadata: { host: "bridge.invalid" }, status: "unavailable", reason_code: "connection_failed",
	message: "Unable to communicate with Bridge\nCaused by: gaierror: [Errno -2] Name or service not known",
})
const panel = (page: Page) => page.locator(".agent-hud__status-view")
const checkNow = (page: Page) => panel(page).getByRole("button", { name: "Check Now", exact: true })
const checks = (backend: Backend) => backend.requests.filter(request => request.method === "POST" && request.path === "/admin/dependencies/check")

async function openDependencies(page: Page, backend: Backend, records: Dependency[] | (() => Dependency[])) {
	backend.handlers.set("GET /admin/dependencies", response => json(response, typeof records === "function" ? records() : records))
	await backend.open()
	await view(page, "Dependencies")
	await expect(panel(page)).toBeVisible()
}

test("a failed load says so, and Check Now loads the records with their availability count", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /admin/dependencies", response => json(response, { detail: "Monitor unavailable" }, 503))
	await backend.open()
	await view(page, "Dependencies")
	await expect(toast(page, "Could not load dependencies")).toContainText("Unable to load dependency records.")
	await expect(panel(page).getByRole("alert")).toHaveCount(0)
	backend.handlers.set("POST /admin/dependencies/check", response => json(response, [dependency("executable:git"), failure]))
	await toast(page, "Could not load dependencies").getByRole("button", { name: "Check now" }).click()
	await expect(toast(page, "Could not load dependencies")).toHaveCount(0)
	await expect(panel(page).locator("p[aria-live]")).toHaveText("1 / 2 external dependencies available")
	await expect(panel(page).getByRole("cell", { name: "UNAVAILABLE", exact: true })).toBeVisible()
	expect(checks(backend)).toHaveLength(1)
})

test("an empty monitor says no dependencies are registered", async ({ desktop: { page }, backend }) => {
	await openDependencies(page, backend, [])
	await expect(panel(page)).toContainText("No dependencies registered")
	await expect(panel(page).locator("p[aria-live]")).toHaveText("0 / 0 external dependencies available")
})

test("host services have their own table and count beside the external dependencies", async ({ desktop: { app, page }, backend }) => {
	await app.evaluate(({ ipcMain }) => {
		ipcMain.removeHandler("desktop:host-services")
		ipcMain.handle("desktop:host-services", () => [
			{ name: "safe-scripts", state: "running", message: "Running.", endpoint: "/runtime/scripts.sock", log: "/runtime/safe-scripts.log" },
			{ name: "other", state: "failed", message: "Install uv, then retry.", endpoint: "/runtime/other.sock", log: "/runtime/other.log" },
		])
	})
	await openDependencies(page, backend, [dependency("executable:git"), failure, dependency("executable:awk")])
	await expect(panel(page).locator("p[aria-live]")).toHaveText(["1 / 2 host services running", "2 / 3 external dependencies available"])
	const services = panel(page).getByRole("table").filter({ has: page.getByRole("columnheader", { name: "Host service" }) })
	await expect(services.getByRole("row", { name: /safe-scripts/ })).toContainText("RUNNING")
	await expect(services.getByRole("row", { name: /other/ })).toContainText("Install uv, then retry.")
	await expect(services.getByText("executable:git")).toHaveCount(0)
})

test("status and dependency ID sort in both directions", async ({ desktop: { page }, backend }) => {
	await openDependencies(page, backend, [
		dependency("executable:zip"), dependency("executable:awk", { status: "pending", checked_at: null }), failure,
	])
	const ids = () => panel(page).locator("tbody tr td:nth-child(2) code").allTextContents()
	const header = (name: string) => panel(page).getByRole("columnheader", { name: new RegExp(`^${name}`) })
	await expect(header("Status")).toHaveAttribute("aria-sort", "ascending")
	expect(await ids()).toEqual(["executable:zip", "executable:awk", "network:diagnostic-test"])
	await header("Status").getByRole("button").click()
	await expect(header("Status")).toHaveAttribute("aria-sort", "descending")
	expect(await ids()).toEqual(["network:diagnostic-test", "executable:awk", "executable:zip"])
	await header("Dependency ID").getByRole("button").click()
	await expect(header("Dependency ID")).toHaveAttribute("aria-sort", "ascending")
	await expect(header("Status")).toHaveAttribute("aria-sort", "none")
	expect(await ids()).toEqual(["executable:awk", "executable:zip", "network:diagnostic-test"])
	await expect(panel(page).getByRole("cell", { name: "Not checked" })).toBeVisible()
})

test("a cause is copied through the native clipboard and clears once the check recovers", async ({ desktop: { app, page }, backend }) => {
	await openDependencies(page, backend, [failure])
	await expect(panel(page).getByText(/Caused by: gaierror/)).toBeVisible()
	await panel(page).getByRole("button", { name: "Copy diagnostic", exact: true }).click()
	await expect(panel(page).getByRole("button", { name: "Copied", exact: true })).toBeVisible()
	expect(await app.evaluate(({ clipboard }) => clipboard.readText())).toContain(failure.message)

	backend.handlers.set("POST /admin/dependencies/check", response => json(response, { detail: "Probe crashed" }, 500))
	await checkNow(page).click()
	await expect(page.getByRole("alert").filter({ hasText: "Dependency Check Failed" })).toContainText("Probe crashed")
	await expect(panel(page).getByText(/Caused by: gaierror/)).toBeVisible()

	let release: () => void = () => {}
	backend.handlers.set("POST /admin/dependencies/check", response => {
		release = () => json(response, [{ ...failure, status: "available", reason_code: null, message: null }])
	})
	await checkNow(page).click()
	await expect(panel(page).getByRole("button", { name: "Checking…", exact: true })).toBeDisabled()
	await expect.poll(() => checks(backend).length).toBe(2)
	release()
	await expect(panel(page).getByRole("cell", { name: "AVAILABLE", exact: true })).toBeVisible()
	await expect(panel(page).getByText(/Caused by: gaierror/)).toHaveCount(0)
	expect(checks(backend)).toHaveLength(2)
})

for (const theme of ["dark", "light"]) {
	test(`long identifiers and diagnostics stay inside their cells in ${theme}`, async ({ desktop: { app, page }, backend }, testInfo) => {
		await openDependencies(page, backend, [dependency("executable:libreoffice", { redacted_metadata: { display_name: "libreoffice", executable: "libreoffice" } }), {
			...failure, dependency_id: `network:${"long-service-identifier".repeat(8)}`,
			redacted_metadata: { [`configuration_${"location".repeat(8)}`]: `/applications/${"directory".repeat(20)}` },
			message: `Unable to reach https://example.invalid/${"endpoint".repeat(40)}\nCheck the configured service address.`,
		}])
		if (theme === "light") await page.getByRole("button", { name: "Toggle color theme" }).click()
		for (const [width, height, zoom] of [[1260, 780, 1], [640, 420, 1.25]]) {
			await setNativeViewport(app, page, width, height, zoom)
			const geometry = await panel(page).locator(".agent-hud__table-scroll").evaluate(scroller => {
				const cells = Array.from(scroller.querySelectorAll("th, td"))
				const metadataContained = Array.from(scroller.querySelectorAll("dl")).every(element => {
					const cell = element.closest("td")!.getBoundingClientRect()
					const range = document.createRange()
					range.selectNodeContents(element)
					return Array.from(range.getClientRects()).every(rect => rect.left >= cell.left - 1 && rect.right <= cell.right + 1)
				})
				return { metadataContained, cellOverflow: Math.max(...cells.map(cell => cell.scrollWidth - cell.clientWidth)) }
			})
			expect(geometry).toEqual({ metadataContained: true, cellOverflow: expect.any(Number) })
			expect(geometry.cellOverflow).toBeLessThanOrEqual(1)
			expect(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth)).toBe(true)
			expect(await panel(page).getByRole("button", { name: "Copy diagnostic" }).evaluate(button =>
				parseFloat(getComputedStyle(button).fontSize) <= parseFloat(getComputedStyle(document.documentElement).fontSize))).toBe(true)
			const screenshot = testInfo.outputPath(`dependencies-${theme}-${width}-${zoom}.png`)
			await writeFile(screenshot, (await captureNative(app, page, width, height))!)
			await testInfo.attach(`dependencies-${theme}-${width}-${zoom}.png`, { path: screenshot, contentType: "image/png" })
		}
	})
}
