import { expect, type Page } from "@playwright/test"
import type { ServerResponse } from "node:http"
import { writeFile } from "node:fs/promises"
import { test, json, project, prepareRun, launchButton, runStatus, view, snapshot, expectOverview, replyBox } from "./run-fixture"
import type { Backend } from "./selection-fixture"
import { captureNative, inlineAlerts, setNativeViewport, toast, viewTrigger } from "./native"

const catalog = [
	{ name: "base_tool", kind: "tool", selectable: false, loading: null },
	{ name: "web_search", kind: "tool", selectable: true, loading: null },
	{ name: "notes", kind: "skill", selectable: true, loading: "automatic" },
]
const row = (page: Page, slug: string) => page.locator(".agent-hud__project-row", { hasText: slug })
const selector = (page: Page) => page.getByRole("form", { name: "Capability selector" })
const capability = (page: Page, name: string) => selector(page).getByRole("checkbox", { name, exact: true })
const writes = (backend: Backend) => backend.requests.filter(request => request.method !== "GET")
	.map(({ method, path, body }) => ({ method, path, body }))
const listings = (backend: Backend) => backend.requests.filter(request => request.method === "GET" && request.path === "/projects").length

test("the overview shows backend statuses and polls every three seconds only while visible", async ({ desktop: { page }, backend }) => {
	const now = 1_800_000_000
	await page.clock.install({ time: now * 1000 })
	let rows = [
		project("running-project", { status: "running", run_id: "r1", created_at: now - 125 }),
		project("waiting-project", { status: "awaiting_user_input", run_id: "r2" }),
		project("cancelling-project", { status: "cancelling", run_id: "r3" }),
		project("syncing-project", { status: "syncing" }),
		project("dormant-project"),
	]
	backend.handlers.set("GET /projects", response => json(response, rows))
	await backend.open()
	for (const [slug, label] of [["running", "RUNNING"], ["waiting", "WAITING"], ["cancelling", "CANCELLING"], ["syncing", "SYNCING"], ["dormant", "DORMANT"]]) {
		const status = row(page, `${slug}-project`).getByText(label, { exact: true })
		await expect(status).toBeVisible()
		await expect(status).toHaveCSS("font-weight", slug === "dormant" ? "400" : "700")
	}
	await expect(row(page, "running-project").locator(".agent-hud__row-status")).toHaveAttribute("data-live")
	await expect(row(page, "dormant-project").locator(".agent-hud__row-status")).not.toHaveAttribute("data-live")
	await row(page, "running-project").hover()
	await expect(row(page, "running-project").locator(".agent-hud__project-summary")).toHaveCSS("filter", "none")
	await expect(row(page, "running-project")).toContainText("2m ago")
	await expect(row(page, "running-project").getByRole("button")).toHaveText(["Open", "Details", "Cancel", "Delete"])
	await expect(launchButton(page, "running-project")).toHaveCount(0)
	await expect(row(page, "dormant-project").getByRole("button")).toHaveText(["Launch", "Details", "Cancel", "Delete"])
	await expect(launchButton(page, "dormant-project")).toBeEnabled()
	await expect(row(page, "syncing-project").getByRole("button", { name: "Details", exact: true })).toBeDisabled()
	await expect(row(page, "running-project").getByRole("button", { name: "Cancel", exact: true })).toBeEnabled()
	await expect(row(page, "syncing-project").getByRole("button", { name: "Cancel", exact: true })).toBeEnabled()
	await expect(row(page, "dormant-project").getByRole("button", { name: "Cancel", exact: true })).toBeDisabled()
	await expect(row(page, "running-project").getByRole("button", { name: "Delete", exact: true })).toBeDisabled()
	const before = listings(backend)
	await page.clock.fastForward(3000)
	await expect.poll(() => listings(backend)).toBe(before + 1)
	backend.handlers.set("GET /projects", response => json(response, { detail: "Busy" }, 503))
	await page.clock.fastForward(3000)
	await expect.poll(() => listings(backend)).toBe(before + 2)
	await expect(row(page, "dormant-project")).toBeVisible()
	await view(page, "Environment")
	const hidden = listings(backend)
	await page.clock.fastForward(10_000)
	expect(listings(backend)).toBe(hidden)
	rows = [project("dormant-project")]
	backend.handlers.set("GET /projects", response => json(response, rows))
	await view(page, "Runs Overview")
	await expect(page.getByText("Refreshing project status")).toHaveCount(0)
	await expect(row(page, "running-project")).toHaveCount(0)
	expect(listings(backend)).toBe(hidden + 1)
})

test("New Project creates once, saves the chosen capabilities, then launches and opens the run", async ({ desktop: { page }, backend }) => {
	let created: ServerResponse | undefined
	backend.handlers.set("GET /capabilities", response => json(response, catalog))
	backend.handlers.set("POST /projects", (response, body) => { expect(body).toEqual({ name: "Fresh work" }); created = response })
	prepareRun(backend, "run-fresh", "fresh-work")
	await backend.open()
	await page.getByRole("button", { name: "New Project", exact: true }).click()
	await expect(selector(page).getByRole("heading", { name: "New Project" })).toBeVisible()
	const launch = selector(page).locator('button[type="submit"]')
	await expect(launch).toHaveAccessibleName("Launch")
	await expect(capability(page, "base tool")).toBeDisabled()
	await expect(capability(page, "base tool")).toHaveAttribute("aria-checked", "true")
	await expect(capability(page, "base tool").locator(".agent-hud__capability-badge")).toHaveText("Tool")
	await expect(capability(page, "notes").locator(".agent-hud__capability-badge")).toHaveText("Skill")
	await expect(launch).toBeDisabled()
	await page.getByRole("textbox", { name: "Project name" }).fill("Fresh work")
	await capability(page, "web search").click()
	await capability(page, "notes").click()
	await expect(capability(page, "web search")).toHaveAttribute("aria-checked", "true")
	await launch.evaluate(button => { (button as HTMLButtonElement).click(); (button as HTMLButtonElement).click() })
	await expect.poll(() => created).toBeDefined()
	await expect(launch).toBeDisabled()
	await expect(launch).toHaveAccessibleName("Launching…")
	json(created!, { slug: "fresh-work" })
	await expect(runStatus(page)).toContainText("fresh-work")
	const selection = { web_search: true, notes: "automatic" }
	expect(writes(backend)).toEqual([
		{ method: "POST", path: "/projects", body: { name: "Fresh work" } },
		{ method: "POST", path: "/capabilities/fresh-work", body: selection },
		{ method: "POST", path: "/run/create", body: { project: "fresh-work", capabilities: selection } },
	])
})

test("a failed launch keeps the selector draft and launching again reuses the created project", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /capabilities", response => json(response, catalog))
	backend.handlers.set("POST /projects", response => json(response, { slug: "fresh-work" }))
	backend.handlers.set("POST /run/create", response => json(response, { detail: "Runner unavailable" }, 503))
	await backend.open()
	await page.getByRole("button", { name: "New Project", exact: true }).click()
	await page.getByRole("textbox", { name: "Project name" }).fill("Fresh work")
	await capability(page, "web search").click()
	await selector(page).getByRole("button", { name: "Launch", exact: true }).click()
	await expect(page.getByRole("alert").locator("p")).toHaveText(["Launch failed", "API request failed (503): Runner unavailable"])
	await expect(selector(page).getByRole("heading", { name: "Project: fresh-work" })).toBeVisible()
	await expect(capability(page, "web search")).toHaveAttribute("aria-checked", "true")
	prepareRun(backend, "run-fresh", "fresh-work")
	await selector(page).getByRole("button", { name: "Launch", exact: true }).click()
	await expect(runStatus(page)).toContainText("fresh-work")
	expect(writes(backend).filter(write => write.path === "/projects")).toHaveLength(1)
	expect(writes(backend).filter(write => write.path === "/run/create")).toHaveLength(2)
})

test("Details restores saved choices, and Escape or Cancel returns to the overview", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /capabilities", response => json(response, catalog))
	backend.handlers.set("GET /capabilities/existing-project", response => json(response, { web_search: true }))
	await backend.open()
	await row(page, "existing-project").getByRole("button", { name: "Details", exact: true }).click()
	await expect(selector(page).getByRole("heading", { name: "Project: existing-project" })).toBeFocused()
	await expect(capability(page, "web search")).toHaveAttribute("aria-checked", "true")
	await expect(capability(page, "notes")).toHaveAttribute("aria-checked", "false")
	await expect(page.getByRole("textbox", { name: "Project name" })).toHaveValue("existing-project")
	await expect(page.getByRole("textbox", { name: "Project name" })).not.toBeEditable()
	await page.keyboard.press("Escape")
	await expect(selector(page)).toHaveCount(0)
	await row(page, "existing-project").getByText("existing-project").click()
	await expect(selector(page)).toHaveCount(0)
	const background = () => row(page, "existing-project").evaluate(element => getComputedStyle(element).backgroundColor)
	await page.mouse.move(0, 0)
	const resting = await background()
	await row(page, "existing-project").getByRole("button", { name: "Details", exact: true }).hover()
	await expect.poll(background).not.toBe(resting)
	await row(page, "existing-project").getByText("existing-project").hover()
	await expect(row(page, "existing-project").getByText("existing-project")).toHaveCSS("cursor", "default")
	await expect(page.getByRole("button", { name: "New Project", exact: true })).toBeVisible()
	expect(writes(backend)).toEqual([])
})

test("the capability selector belongs to Runs Overview and is dropped on leaving it", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /capabilities", response => json(response, catalog))
	await backend.open()
	await page.getByRole("button", { name: "New Project", exact: true }).click()
	await page.getByRole("textbox", { name: "Project name" }).fill("Draft")
	await viewTrigger(page).click()
	const views = page.getByRole("listbox", { name: "HUD view" })
	await expect(views.getByRole("option")).toHaveText(["Current Runs", "Runs Overview●", "Dependencies", "Environment"])
	await views.getByRole("option", { name: "Environment", exact: true }).click()
	await view(page, "Runs Overview")
	await expect(row(page, "existing-project")).toBeVisible()
	await expect(selector(page)).toHaveCount(0)
})

test("Details shows a running project's tools and skills, with Back and Open from its row and Back from the run header, and Update sends a change to the run", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /projects", response => json(response, [project("existing-project", { status: "running", run_id: "run-one" })]))
	backend.handlers.set("GET /capabilities", response => json(response, catalog))
	backend.handlers.set("GET /capabilities/existing-project", response => json(response, { web_search: true }))
	backend.handlers.set("POST /capabilities/existing-project", (response, body) => json(response, body))
	prepareRun(backend)
	await backend.open()
	const details = row(page, "existing-project").getByRole("button", { name: "Details", exact: true })
	const actions = selector(page).locator(".agent-hud__capability-actions").getByRole("button")
	const changed = selector(page).getByRole("region", { name: "Selectable" }).getByText("Changed", { exact: true })
	await details.click()
	await expect(selector(page)).toContainText("Run in progress: only the selectable tools and skills can be changed.")
	await expect(capability(page, "web search")).toHaveAttribute("aria-checked", "true")
	for (const control of [
		capability(page, "base tool"), page.getByRole("textbox", { name: "Project name" }),
		selector(page).getByRole("button", { name: "Rename", exact: true }), selector(page).getByRole("button", { name: "Archive", exact: true }),
	]) await expect(control).toBeDisabled()
	await expect(actions).toHaveText(["Back", "Open"])
	await capability(page, "web search").click()
	await expect(changed).toBeVisible()
	await expect(actions).toHaveText(["Update", "Cancel"])
	await actions.last().click()
	await expect(capability(page, "web search")).toHaveAttribute("aria-checked", "true")
	await expect(changed).toHaveCount(0)
	await expect(actions).toHaveText(["Back", "Open"])
	await actions.first().click()
	await details.click()
	await actions.last().click()
	await expect(runStatus(page)).toContainText("existing-project")
	const header = page.locator(".agent-hud__header").getByRole("button", { name: "Details", exact: true })
	await replyBox(page).fill("Kept draft")
	await header.click()
	await expect(viewTrigger(page)).toHaveAccessibleName("Current Runs")
	await expect(actions).toHaveText(["Back"])
	for (const control of [capability(page, "base tool"), header, page.getByRole("button", { name: "Move panel divider down" })]) await expect(control).toBeDisabled()
	await actions.click()
	await expect(replyBox(page)).toHaveValue("Kept draft")
	await header.click()
	await capability(page, "web search").click()
	await capability(page, "web search").click()
	await expect(changed).toHaveCount(0)
	await capability(page, "notes").click()
	await expect(capability(page, "notes")).toHaveAttribute("aria-checked", "mixed")
	await page.keyboard.press("Escape")
	await expect(capability(page, "notes")).toHaveAttribute("aria-checked", "false")
	await expect(actions).toHaveText(["Back"])
	await capability(page, "notes").click()
	await expect(actions).toHaveText(["Update", "Cancel"])
	await actions.first().click()
	await expect(actions).toHaveText(["Back"])
	await expect(changed).toHaveCount(0)
	await expect(capability(page, "notes")).toHaveAttribute("aria-checked", "mixed")
	await view(page, "Environment")
	await view(page, "Current Runs")
	await expect(replyBox(page)).toHaveValue("Kept draft")
	expect(writes(backend)).toEqual([
		{ method: "POST", path: "/capabilities/existing-project?run_id=run-one", body: { web_search: true, notes: "on_demand" } },
	])
})

test("a skill steps through off, always on and on demand, and launches with the chosen loading", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /capabilities", response => json(response, catalog))
	backend.handlers.set("GET /capabilities/existing-project", response => json(response, { notes: "on_demand" }))
	prepareRun(backend)
	await backend.open()
	await row(page, "existing-project").getByRole("button", { name: "Details", exact: true }).click()
	await expect(selector(page).getByRole("list", { name: "Chip colours" }).getByRole("listitem")).toHaveText(["Off", "On demand", "Always on"])
	await expect(capability(page, "notes")).toHaveAttribute("aria-checked", "mixed")
	await capability(page, "notes").click()
	await expect(capability(page, "notes")).toHaveAttribute("aria-checked", "false")
	await capability(page, "notes").click()
	await expect(capability(page, "notes")).toHaveAttribute("aria-checked", "true")
	await capability(page, "notes").click()
	await expect(capability(page, "notes")).toHaveAttribute("aria-checked", "mixed")
	await capability(page, "web search").click()
	await capability(page, "web search").click()
	await expect(capability(page, "web search")).toHaveAttribute("aria-checked", "false")
	await selector(page).getByRole("button", { name: "Launch", exact: true }).click()
	await expect(runStatus(page)).toContainText("existing-project")
	const selection = { notes: "on_demand" }
	expect(writes(backend)).toEqual([
		{ method: "POST", path: "/capabilities/existing-project", body: selection },
		{ method: "POST", path: "/run/create", body: { project: "existing-project", capabilities: selection } },
	])
})

test("capability load failures show in a toast and recover through Retry", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /capabilities", response => json(response, { detail: "Catalogue unavailable" }, 503))
	await backend.open()
	await page.getByRole("button", { name: "New Project", exact: true }).click()
	await page.getByRole("textbox", { name: "Project name" }).fill("Later")
	const failure = toast(page, "Could not load capabilities")
	await expect(failure).toContainText("Catalogue unavailable")
	await expect(inlineAlerts(page)).toHaveCount(0)
	await expect(selector(page).getByRole("button", { name: "Launch", exact: true })).toBeDisabled()
	backend.handlers.set("GET /capabilities", response => json(response, catalog))
	await failure.getByRole("button", { name: "Retry", exact: true }).click()
	await expect(failure).toHaveCount(0)
	await expect(capability(page, "web search")).toBeVisible()
	await expect(selector(page).getByRole("button", { name: "Launch", exact: true })).toBeEnabled()
})

test("Open opens active runs and returns to the current run", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /projects", response => json(response, [
		project("live-project", { status: "awaiting_user_input", run_id: "run-live" }), project("existing-project"),
	]))
	const live = prepareRun(backend, "run-live", "live-project")
	await backend.open()
	await page.getByRole("button", { name: "Open live-project", exact: true }).click()
	await expect(runStatus(page)).toContainText("live-project")
	await expect.poll(() => live.streams.length).toBe(1)
	await view(page, "Runs Overview")
	await page.getByRole("button", { name: "Open live-project", exact: true }).click()
	await expect(runStatus(page)).toContainText("live-project")
	expect(live.streams).toHaveLength(1)
	expect(writes(backend)).toEqual([])
})

for (const theme of ["dark", "light"]) {
	test(`the overview keeps one gap below the selectors before, during and after a run in ${theme}`, async ({ desktop: { page }, backend }) => {
		prepareRun(backend)
		await backend.open()
		if (theme === "light") await page.getByRole("button", { name: "Toggle color theme" }).click()
		await expect(page.locator("html")).toHaveAttribute("data-theme", theme)
		const tableGap = async () => {
			await expect(page.locator(".agent-hud__table-header")).toBeVisible()
			return page.locator(".agent-hud__box").evaluate(box => {
				const header = box.querySelector<HTMLElement>(".agent-hud__header")!
				const view = box.querySelector<HTMLElement>(".agent-hud__project-view")!
				return view.offsetTop - (header.offsetTop + header.offsetHeight)
			})
		}
		const header = page.locator(".agent-hud__header")
		const headerMargin = () => header.evaluate(element => getComputedStyle(element).marginBottom)
		const fresh = await tableGap()
		const freshMargin = await headerMargin()
		await page.locator(".agent-hud__project-row", { hasText: "existing-project" }).getByRole("button", { name: "Details", exact: true }).click()
		await expect(page.getByRole("form", { name: "Capability selector" })).toBeVisible()
		expect(await headerMargin()).toBe(freshMargin)
		await page.getByRole("button", { name: "Cancel", exact: true }).click()
		await launchButton(page, "existing-project").click()
		await expect(replyBox(page)).toBeFocused()
		await view(page, "Runs Overview")
		expect(await tableGap()).toBe(fresh)
		await page.locator(".agent-hud__project-row", { hasText: "existing-project" }).getByRole("button", { name: "Details", exact: true }).click()
		await expect(page.getByRole("form", { name: "Capability selector" })).toBeVisible()
		expect(await headerMargin()).toBe(freshMargin)
		await page.getByRole("button", { name: "Cancel", exact: true }).click()
		backend.handlers.set("GET /run/run-one", response => json(response, snapshot({ status: "cancelled" })))
		await view(page, "Current Runs")
		await expectOverview(page)
		expect(await tableGap()).toBe(fresh)
	})
}

test("no project name is singled out while several runs are live", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /projects", response => json(response, [
		project("first-project", { status: "awaiting_user_input", run_id: "run-first" }),
		project("second-project", { status: "awaiting_user_input", run_id: "run-second" }),
	]))
	prepareRun(backend, "run-first", "first-project")
	await backend.open()
	await page.getByRole("button", { name: "Open first-project", exact: true }).click()
	await expect(runStatus(page)).toContainText("first-project")
	await view(page, "Runs Overview")
	const names = page.locator(".agent-hud__project-row .agent-hud__project-summary > span > span:nth-child(2)")
	await expect(names).toHaveText(["first-project", "second-project"])
	const looks = await names.evaluateAll(elements => elements.map(element => {
		const style = getComputedStyle(element)
		return { color: style.color, textShadow: style.textShadow, animation: style.animationName }
	}))
	expect(looks[0]).toEqual(looks[1])
	await expect(page.locator(".agent-hud__project-row[aria-current]")).toHaveCount(0)
})

test("cancel and delete settle through listings and report refused or failed writes", async ({ desktop: { page }, backend }) => {
	let rows = [project("busy", { status: "running", run_id: "run-busy" }), project("old")]
	backend.handlers.set("GET /projects", response => json(response, rows))
	backend.handlers.set("POST /projects/busy/cancel", response => json(response, { ok: false }))
	await backend.open()
	const cancel = row(page, "busy").getByRole("button", { name: "Cancel", exact: true })
	await cancel.click()
	const alert = (title: string) => page.getByRole("alert").filter({ hasText: title })
	await expect(alert("Cancel failed").locator("p")).toHaveText(["Cancel failed", 'Could not cancel "busy".', "The project is still active. Try again."])
	await expect(row(page, "busy")).toContainText("RUNNING")
	backend.handlers.set("POST /projects/busy/cancel", response => json(response, { ok: true }))
	await cancel.click()
	await expect(row(page, "busy")).toContainText("CANCELLING")
	rows = [project("busy"), project("old")]
	await expect(row(page, "busy")).toContainText("DORMANT")
	backend.handlers.set("DELETE /projects/old", response => json(response, { detail: "Project is busy" }, 409))
	await row(page, "old").getByRole("button", { name: "Delete", exact: true }).click()
	await row(page, "old").getByRole("button", { name: "Confirm?", exact: true }).click()
	await expect(alert("Deletion failed").locator("p")).toHaveText(["Deletion failed", 'Could not delete "old".', "The project was not deleted. Try again."])
	await expect(row(page, "old")).toContainText("DORMANT")
	backend.handlers.set("DELETE /projects/old", response => json(response, { ok: true }))
	await row(page, "old").getByRole("button", { name: "Delete", exact: true }).click()
	await row(page, "old").getByRole("button", { name: "Confirm?", exact: true }).click()
	rows = [project("busy")]
	await expect(row(page, "old")).toHaveCount(0)
	expect(writes(backend).map(write => `${write.method} ${write.path}`)).toEqual([
		"POST /projects/busy/cancel", "POST /projects/busy/cancel", "DELETE /projects/old", "DELETE /projects/old",
	])
})

test("a cancellation keeps its row locked until the request settles, even if a listing reports dormant", async ({ desktop: { page }, backend }) => {
	let rows = [project("existing-project", { status: "running", run_id: "old-run" })]
	let cancellation: ServerResponse | undefined
	backend.handlers.set("GET /projects", response => json(response, rows))
	backend.handlers.set("POST /projects/existing-project/cancel", response => { cancellation = response })
	await backend.open()
	await page.clock.install()
	await row(page, "existing-project").getByRole("button", { name: "Cancel", exact: true }).click()
	await expect.poll(() => cancellation).toBeDefined()
	rows = [project("existing-project")]
	const before = listings(backend)
	await page.clock.fastForward(1000)
	await expect.poll(() => listings(backend)).toBeGreaterThan(before)
	await expect(row(page, "existing-project")).toContainText("CANCELLING")
	await expect(launchButton(page, "existing-project")).toBeDisabled()
	json(cancellation!, { ok: true })
	await expect(row(page, "existing-project")).toContainText("DORMANT")
	await expect(launchButton(page, "existing-project")).toBeEnabled()
})

test("Rename saves the new name on Enter or a second click, keeps the draft, and reports a refusal with the field still editable", async ({ desktop: { page }, backend }) => {
	let rows = [project("existing-project")]
	backend.handlers.set("GET /projects", response => json(response, rows))
	backend.handlers.set("GET /capabilities", response => json(response, catalog))
	backend.handlers.set("GET /capabilities/existing-project", response => json(response, {}))
	let reload: ServerResponse | undefined
	backend.handlers.set("GET /capabilities/new-name", response => { reload = response })
	let refuse = true
	backend.handlers.set("POST /projects/existing-project/rename", response => {
		if (refuse) return json(response, { detail: "A project with this name already exists." }, 409)
		rows = [project("new-name")]
		json(response, { slug: "new-name" })
	})
	await backend.open()
	await row(page, "existing-project").getByRole("button", { name: "Details", exact: true }).click()
	await capability(page, "web search").click()
	const field = page.getByRole("textbox", { name: "Project name" })
	const launch = selector(page).getByRole("button", { name: "Launch", exact: true })

	await expect(field).not.toBeEditable()
	await selector(page).getByRole("button", { name: "Rename", exact: true }).click()
	await expect(field).toBeFocused()
	await expect(field).toBeEditable()
	await expect(launch).toBeDisabled()
	await page.keyboard.type("Dropped")
	await page.keyboard.press("Escape")
	await expect(field).toHaveValue("existing-project")
	await expect(field).not.toBeEditable()
	await expect(selector(page).getByRole("heading", { name: "Project: existing-project" })).toBeFocused()
	await expect(selector(page).getByRole("heading", { name: "Project: existing-project" })).toHaveCSS("outline-style", "none")
	await expect(launch).toBeEnabled()
	expect(writes(backend)).toEqual([])

	await selector(page).getByRole("button", { name: "Rename", exact: true }).click()
	await page.keyboard.type("New Name")
	await page.keyboard.press("Enter")
	await expect(toast(page, "Rename failed")).toContainText("A project with this name already exists.")
	await expect(field).toHaveValue("New Name")
	await expect(selector(page).getByRole("heading", { name: "Project: existing-project" })).toBeVisible()

	refuse = false
	await selector(page).getByRole("button", { name: "Rename", exact: true }).click()
	await expect(selector(page).getByRole("heading", { name: "Project: new-name" })).toBeVisible()
	await expect(field).toHaveValue("new-name")
	await expect(field).not.toBeEditable()
	await expect.poll(() => reload).toBeDefined()
	await expect(capability(page, "web search")).toHaveAttribute("aria-checked", "true")
	json(reload!, {})
	await expect(capability(page, "web search")).toHaveAttribute("aria-checked", "true")
	expect(writes(backend)).toEqual([
		{ method: "POST", path: "/projects/existing-project/rename", body: { name: "New Name" } },
		{ method: "POST", path: "/projects/existing-project/rename", body: { name: "New Name" } },
	])
	await page.keyboard.press("Escape")
	await expect(row(page, "new-name")).toBeVisible()
	await expect(row(page, "existing-project")).toHaveCount(0)
})

test("reopening Edit waits for fresh choices instead of offering the previous ones", async ({ desktop: { page }, backend }) => {
	let saved: unknown = null
	backend.handlers.set("GET /capabilities", response => json(response, catalog))
	backend.handlers.set("GET /capabilities/existing-project", response => json(response, saved))
	backend.handlers.set("POST /capabilities/existing-project", (response, body) => { saved = body; json(response, body) })
	prepareRun(backend)
	backend.handlers.set("GET /run/run-one", response => json(response, snapshot({ status: "completed" })))
	await backend.open()
	await row(page, "existing-project").getByRole("button", { name: "Details", exact: true }).click()
	await capability(page, "web search").click()
	await selector(page).getByRole("button", { name: "Launch", exact: true }).click()
	await expectOverview(page)
	expect(saved).toEqual({ web_search: true })
	let refreshing: ServerResponse | undefined
	backend.handlers.set("GET /capabilities/existing-project", response => { refreshing = response })
	await row(page, "existing-project").getByRole("button", { name: "Details", exact: true }).click()
	await expect.poll(() => refreshing).toBeDefined()
	await expect(selector(page).getByRole("status")).toHaveText("Loading capabilities…")
	await expect(selector(page).locator('button[type="submit"]')).toBeDisabled()
	json(refreshing!, saved)
	await expect(capability(page, "web search")).toHaveAttribute("aria-checked", "true")
	expect(writes(backend).filter(write => write.path === "/capabilities/existing-project")).toHaveLength(1)
})

test("a failed first listing reports the error in a toast with Retry instead of an empty hub", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /projects", response => json(response, { detail: "Storage unreadable" }, 500))
	await backend.open({ awaitOverview: false })
	const failure = toast(page, "Could not load projects")
	await expect(failure).toContainText("API request failed (500): Storage unreadable")
	await expect(inlineAlerts(page)).toHaveCount(0)
	await expect(page.getByText("No projects", { exact: true })).toHaveCount(0)
	backend.handlers.set("GET /projects", response => json(response, [project("existing-project")]))
	await failure.getByRole("button", { name: "Retry", exact: true }).click()
	await expect(launchButton(page, "existing-project")).toBeVisible()
	await expect(page.getByRole("alert")).toHaveCount(0)
})

for (const theme of ["dark", "light"]) {
	test(`long project names fit narrow zoomed windows in ${theme}`, async ({ desktop: { app, page }, backend }, testInfo) => {
		const longName = "project-" + "long-name-".repeat(20)
		backend.handlers.set("GET /projects", response => json(response, [project(longName), project("short")]))
		await backend.open()
		if (theme === "light") await page.getByRole("button", { name: "Toggle color theme" }).click()
		for (const [width, height, zoom] of [[1260, 780, 1], [640, 420, 1], [640, 420, 1.25]]) {
			await setNativeViewport(app, page, width, height, zoom)
			await expect(launchButton(page, longName)).toBeVisible()
			expect(await page.evaluate(() => document.documentElement.scrollHeight === innerHeight
				&& document.documentElement.scrollWidth === innerWidth)).toBe(true)
			expect(await page.locator(".agent-hud__table-scroll").evaluate(scroller => {
				const rows = [...scroller.querySelectorAll(".agent-hud__project-row")].map(row => ({
					summary: row.querySelector(".agent-hud__project-summary")!.getBoundingClientRect(),
					actions: row.querySelector(".agent-hud__row-actions")!.getBoundingClientRect(),
				}))
				const placed = rows.every(({ summary, actions }) => actions.top >= summary.bottom - 1
					? Math.abs(actions.left - summary.left) < 1
					: actions.left >= summary.right - 1)
				return { fits: scroller.scrollWidth <= scroller.clientWidth, placed }
			})).toEqual({ fits: true, placed: true })
			const screenshot = testInfo.outputPath(`overview-${theme}-${width}-${zoom}.png`)
			await writeFile(screenshot, (await captureNative(app, page, width, height))!)
			await testInfo.attach(`overview-${theme}-${width}-${zoom}.png`, { path: screenshot, contentType: "image/png" })
		}
	})
}

test("light-theme row actions center their uppercase labels at the untrimmed height", async ({ desktop: { app, page }, backend }) => {
	await backend.open()
	if (await page.locator("html").getAttribute("data-theme") !== "light") await page.getByRole("button", { name: "Toggle color theme" }).click()
	await expect(page.locator("html")).toHaveAttribute("data-theme", "light")
	const button = row(page, "existing-project").getByRole("button", { name: "Delete", exact: true })
	const [actual, untrimmed] = await button.evaluate(element => {
		const measure = (untrimmed: boolean) => {
			const copy = element.cloneNode(true) as HTMLElement
			copy.style.setProperty("position", "absolute")
			if (untrimmed) {
				copy.style.setProperty("text-box", "normal")
				copy.style.setProperty("padding-block", "0.48rem")
			}
			document.body.append(copy)
			const height = copy.getBoundingClientRect().height
			copy.remove()
			return height
		}
		return [measure(false), measure(true)]
	})
	expect(actual).toBeCloseTo(untrimmed, 1)
	const png = await button.screenshot({ animations: "disabled" })
	const { height, inkRows } = await app.evaluate(({ nativeImage }, data) => {
		const image = nativeImage.createFromBuffer(Buffer.from(data, "base64"))
		const { width, height } = image.getSize()
		const bitmap = image.toBitmap()
		const pixel = (x: number, y: number) => [...bitmap.subarray((y * width + x) * 4, (y * width + x) * 4 + 3)]
		const background = pixel(Math.floor(width / 2), 3)
		const inkRows: number[] = []
		for (let y = 2; y < height - 2; y++) {
			for (let x = 6; x < width - 6; x++) {
				if (pixel(x, y).reduce((sum, value, index) => sum + Math.abs(value - background[index]), 0) > 90) { inkRows.push(y); break }
			}
		}
		return { height, inkRows }
	}, png.toString("base64"))
	const above = inkRows[0] - 1
	const below = height - 2 - inkRows[inkRows.length - 1]
	expect(Math.abs(above - below)).toBeLessThanOrEqual(1)
})

test("Archive in Edit moves a project to the archive view, and Unarchive brings it back", async ({ desktop: { page }, backend }) => {
	let rows = [project("existing-project"), project("stored", { status: "archived" })]
	backend.handlers.set("GET /projects", response => json(response, rows))
	backend.handlers.set("GET /capabilities", response => json(response, catalog))
	backend.handlers.set("GET /capabilities/existing-project", response => json(response, {}))
	backend.handlers.set("POST /projects/existing-project/archive", (response, body) => {
		const { archived } = body as { archived: boolean }
		rows = [project("existing-project", { status: archived ? "archived" : "dormant" }), rows[1]]
		json(response, { ok: true })
	})
	await backend.open()
	const archive = page.getByRole("switch", { name: "Archive", exact: true })
	const edit = () => row(page, "existing-project").getByRole("button", { name: "Details", exact: true }).click()
	await expect(row(page, "stored")).toHaveCount(0)

	await edit()
	await selector(page).getByRole("button", { name: "Archive", exact: true }).click()
	await expect(page.getByText("No projects", { exact: true })).toBeVisible()
	await archive.click()
	await expect(archive).toBeChecked()
	await expect(row(page, "existing-project")).toContainText("ARCHIVED")
	await expect(row(page, "stored").getByRole("button")).toHaveText(["Launch", "Details", "Cancel", "Delete"])
	await expect(launchButton(page, "stored")).toBeDisabled()

	await edit()
	await expect(selector(page).getByRole("button", { name: "Launch", exact: true })).toBeDisabled()
	await selector(page).getByRole("button", { name: "Unarchive", exact: true }).click()
	await expect(row(page, "existing-project")).toContainText("DORMANT")
	await expect(row(page, "stored")).toHaveCount(0)
	await archive.click()
	await archive.click()
	await expect(archive).not.toBeChecked()
	await expect(row(page, "existing-project")).toBeVisible()
	expect(writes(backend)).toEqual([
		{ method: "POST", path: "/projects/existing-project/archive", body: { archived: true } },
		{ method: "POST", path: "/projects/existing-project/archive", body: { archived: false } },
	])
})
