import { expect, type Locator, type Page } from "@playwright/test"
import type { ServerResponse } from "node:http"
import { chmod, mkdir, symlink, writeFile } from "node:fs/promises"
import path from "node:path"
import { test, json, view } from "./run-fixture"
import { captureNative, setNativeViewport, toast, viewTrigger } from "./native"
import { project, type Backend } from "./selection-fixture"

type Entry = { name: string; value: string | null; secret: boolean; configured: boolean; overridden: boolean }
const entry = (name: string, value: string | null, secret = false): Entry =>
	({ name, value, secret, configured: true, overridden: false })
const environment = (overrides: Record<string, unknown> = {}) => ({
	revision: "r1", entries: [] as Entry[], overrides: [], requires_password: false, editable: true,
	offered: {}, suggestions: [], example_errors: [], imports: [], ...overrides,
})
const panel = (page: Page) => page.getByRole("region", { name: "Environment settings" })
const editor = (page: Page) => page.getByRole("form", { name: "Variable editor" })
const saveForm = (page: Page) => page.getByRole("form", { name: "Save environment settings" })
const saves = (backend: Backend) => backend.requests.filter(request => request.method === "POST" && request.path === "/credentials/environment")
const alert = (page: Page, title: string) => page.getByRole("alert").filter({ hasText: title })

/** The backend's status: a successful write that applies on restart sets `restart`. */
function credentials(backend: Backend) {
	const state = { restart: false }
	backend.handlers.set("GET /credentials", response => json(response,
		{ available: false, locked: false, removable: false, setup_required: false, restart_required: state.restart }))
	return state
}

async function openEnvironment(page: Page, backend: Backend) {
	await backend.open()
	await view(page, "Environment")
	await expect(panel(page)).toBeVisible()
}

test("a failed load offers Retry in a toast, then the variables show with secrets masked", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /credentials/environment", response => json(response, { detail: "Storage unavailable" }, 503))
	await openEnvironment(page, backend)
	const failure = toast(page, "Could not load settings")
	await expect(failure).toContainText("Storage unavailable")
	// The panel keeps its layout: no retry row appears under the lead line.
	await expect(panel(page).getByRole("button", { name: "Retry" })).toHaveCount(0)
	backend.handlers.set("GET /credentials/environment", response => json(response, environment({
		entries: [entry("PLAIN_SETTING", "visible"), entry("API_KEY", null, true)], overrides: ["API_KEY"],
	})))
	await failure.getByRole("button", { name: "Retry" }).click()
	await expect(failure).toHaveCount(0)
	await expect(panel(page).getByLabel("Current value for PLAIN_SETTING")).toHaveText("visible")
	await expect(panel(page).getByLabel("Current value for API_KEY")).toHaveText("●●●●●●●●")
	await expect(panel(page)).toContainText("Manual .env overrides: API_KEY.")
})

test("while runs are active a variable can be changed, and saving cancels them first", async ({ desktop: { page }, backend }) => {
	let editable = false
	backend.handlers.set("GET /credentials/environment", response => json(response, environment({ editable, entries: [entry("A", "1")] })))
	backend.handlers.set("GET /projects", response => json(response, [project("busy", { status: "running", run_id: "r" }), project("idle")]))
	backend.handlers.set("POST /projects/busy/cancel", response => { editable = true; json(response, { ok: true }) })
	backend.handlers.set("POST /credentials/environment", response => json(response, { status: "saved" }))
	await openEnvironment(page, backend)
	await expect(toast(page, "Runs are active")).toContainText("Saving asks to cancel them first.")
	await expect(saveForm(page).getByRole("button", { name: "Reset environment" })).toBeDisabled()
	await expect(panel(page).getByRole("button", { name: "Browse folder" })).toBeDisabled()
	await panel(page).getByRole("button", { name: "Change A" }).click()
	await editor(page).getByLabel("Value for A").fill("2")
	await editor(page).getByRole("button", { name: "Apply" }).click()
	await saveForm(page).getByRole("button", { name: "Save", exact: true }).click()
	expect(saves(backend)).toHaveLength(0)
	await saveForm(page).getByRole("button", { name: "Cancel 1 running project and save" }).click()
	await expect(page.getByRole("status").filter({ hasText: "Settings saved" })).toBeVisible()
	expect(backend.requests.filter(request => request.path.endsWith("/cancel")).map(request => request.path)).toEqual(["/projects/busy/cancel"])
	expect(saves(backend).map(request => request.body)).toEqual([{ revision: "r1", entries: [{ name: "A", value: "2", secret: false }], password: null }])
})

test("returning after the work stopped shows no paused toast from the earlier reading", async ({ desktop: { page }, backend }) => {
	let editable = false
	let pending: ServerResponse | undefined
	const answer = (response: ServerResponse) => json(response, environment({ editable, entries: [entry("A", "1")] }))
	backend.handlers.set("GET /credentials/environment", answer)
	await openEnvironment(page, backend)
	await expect(toast(page, "Runs are active")).toBeVisible()
	await view(page, "Runs Overview")
	// The work stops while another screen shows, and the first reading on return is slow.
	editable = true
	backend.handlers.set("GET /credentials/environment", response => { pending = response })
	await view(page, "Environment")
	await expect.poll(() => pending).toBeDefined()
	await expect(toast(page, "Runs are active")).toHaveCount(0)
	backend.handlers.set("GET /credentials/environment", answer)
	answer(pending!)
	await expect(panel(page).getByRole("button", { name: "Add variable" })).toBeEnabled()
	await expect(toast(page, "Runs are active")).toHaveCount(0)
})

test("a new secret is validated, encrypted with a confirmed password and saved once", async ({ desktop: { page }, backend }) => {
	let current = environment()
	backend.handlers.set("GET /credentials/environment", response => json(response, current))
	backend.handlers.set("POST /credentials/environment", response => {
		current = environment({ revision: "r2", requires_password: true, entries: [entry("API_KEY", null, true)] })
		json(response, { status: "saved" })
	})
	await openEnvironment(page, backend)
	await panel(page).getByRole("button", { name: "Add variable" }).click()
	await editor(page).getByLabel("Name").fill("API_KEY_ENCRYPTED")
	await editor(page).getByLabel("Value for API_KEY_ENCRYPTED").fill("throwaway")
	await editor(page).getByRole("button", { name: "Apply" }).click()
	await expect(alert(page, "Invalid variable")).toContainText("reserved _ENCRYPTED suffix")
	await alert(page, "Invalid variable").getByRole("button", { name: "Dismiss" }).click()
	// A name that starts with a digit is told so, not about the suffix it does not have.
	await editor(page).getByLabel("Name").fill("13241234")
	await editor(page).getByRole("button", { name: "Apply" }).click()
	await expect(alert(page, "Invalid variable")).toContainText("starting with a letter or an underscore")
	await expect(alert(page, "Invalid variable")).not.toContainText("_ENCRYPTED")
	await editor(page).getByLabel("Name").fill("API_KEY")
	await editor(page).getByRole("switch", { name: "Secret" }).click()
	await expect(editor(page).getByLabel("Value for API_KEY")).toHaveAttribute("type", "password")
	await editor(page).getByRole("button", { name: "Apply" }).click()
	await expect(panel(page).getByLabel("Current value for API_KEY")).toHaveText("●●●●●●●●")
	// The password is asked for only in the dialog, twice for a new encryption.
	await expect(saveForm(page).getByLabel("Encryption password")).toHaveCount(0)
	const submit = saveForm(page).getByRole("button", { name: "Encrypt and save" })
	await submit.click()
	const prompt = page.getByRole("dialog", { name: "Encrypt and save" })
	await expect(prompt.getByLabel("Encryption password")).toBeFocused()
	await prompt.getByLabel("Encryption password").fill("test password")
	await prompt.getByLabel("Confirm password").fill("other")
	await prompt.getByRole("button", { name: "Encrypt and save" }).click()
	await expect(prompt.getByRole("alert")).toHaveText("The passwords do not match.")
	expect(saves(backend)).toHaveLength(0)
	await prompt.getByLabel("Encryption password").fill("test password")
	await prompt.getByLabel("Confirm password").fill("test password")
	await prompt.getByRole("button", { name: "Encrypt and save" }).click()
	await expect(prompt).toHaveCount(0)
	await expect(page.getByRole("status").filter({ hasText: "Settings saved" })).toContainText("then enter your password")
	expect(saves(backend).map(request => request.body)).toEqual([{
		revision: "r1", entries: [{ name: "API_KEY", value: "throwaway", secret: true }], password: "test password",
	}])
})

test("saved encryption asks for its password once, and a refused save closes the dialog and says why", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /credentials/environment", response => json(response, environment({ requires_password: true, entries: [entry("API_KEY", null, true), entry("A", "1")] })))
	backend.handlers.set("POST /credentials/environment", response => json(response, { detail: "Wrong password" }, 400))
	await openEnvironment(page, backend)
	await panel(page).getByRole("button", { name: "Change A", exact: true }).click()
	await editor(page).getByLabel("Value for A").fill("2")
	await editor(page).getByRole("button", { name: "Apply" }).click()
	await saveForm(page).getByRole("button", { name: "Encrypt and save" }).click()
	const prompt = page.getByRole("dialog", { name: "Encrypt and save" })
	await expect(prompt.getByLabel("Confirm password")).toHaveCount(0)
	await prompt.getByLabel("Encryption password").fill("wrong")
	await prompt.getByLabel("Encryption password").press("Enter")
	// The modal dialog closes, so the reason and the rest of the window are never hidden behind it.
	await expect(prompt).toHaveCount(0)
	await expect(alert(page, "Could not save settings")).toContainText("Wrong password")
	await expect(panel(page).getByRole("button", { name: "Restart app" })).toBeEnabled()
	await expect(panel(page).getByLabel("Current value for A", { exact: true })).toHaveText("2")
	expect(saves(backend).map(request => (request.body as { password: string }).password)).toEqual(["wrong"])
})

test("a save refused as a conflict closes the dialog instead of asking for the password again", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /credentials/environment", response => json(response, environment({ requires_password: true, entries: [entry("API_KEY", null, true), entry("A", "1")] })))
	backend.handlers.set("POST /credentials/environment", response => json(response, { detail: "Settings changed elsewhere. Refresh before saving." }, 409))
	await openEnvironment(page, backend)
	await panel(page).getByRole("button", { name: "Change A", exact: true }).click()
	await editor(page).getByLabel("Value for A").fill("2")
	await editor(page).getByRole("button", { name: "Apply" }).click()
	await saveForm(page).getByRole("button", { name: "Encrypt and save" }).click()
	const prompt = page.getByRole("dialog", { name: "Encrypt and save" })
	await prompt.getByLabel("Encryption password").fill("right")
	await prompt.getByLabel("Encryption password").press("Enter")
	await expect(prompt).toHaveCount(0)
	await expect(alert(page, "Could not save settings")).toContainText("Settings changed elsewhere")
	await expect(panel(page).getByLabel("Current value for A", { exact: true })).toHaveText("2")
})

test("a save that the backend accepted is reported as saved even when reading the settings after it fails", async ({ desktop: { page }, backend }) => {
	let fail = false
	let saved = false
	const suggestions = [{ name: "SUGGESTED", value: "x", secret: false, source: "tool", folder: "tool" }]
	backend.handlers.set("GET /credentials/environment", response => fail
		? json(response, { detail: "Unavailable" }, 503)
		: json(response, environment(saved ? { revision: "r2", entries: [entry("A", "2")], suggestions } : { entries: [entry("A", "1")], suggestions })))
	backend.handlers.set("POST /credentials/environment", response => { saved = true; fail = true; json(response, { status: "saved" }) })
	await openEnvironment(page, backend)
	await panel(page).getByRole("button", { name: "Delete SUGGESTED" }).click()
	await panel(page).getByRole("button", { name: "Confirm deleting SUGGESTED" }).click()
	await panel(page).getByRole("button", { name: "Change A" }).click()
	await editor(page).getByLabel("Value for A").fill("2")
	await editor(page).getByRole("button", { name: "Apply" }).click()
	await saveForm(page).getByRole("button", { name: "Save" }).click()
	await expect(page.getByRole("status").filter({ hasText: "Settings saved" })).toBeVisible()
	await expect(alert(page, "Could not save settings")).toHaveCount(0)
	// The settings are read again from scratch once the backend answers, so nothing reads as unsaved.
	fail = false
	await expect(panel(page).getByLabel("Current value for A")).toHaveText("2")
	// The suggestion the user removed stays removed, so nothing reads as unsaved.
	await expect(panel(page).getByRole("button", { name: "Delete SUGGESTED" })).toHaveCount(0)
	await expect(saveForm(page).getByRole("button", { name: "Save" })).toBeDisabled()
	expect(saves(backend)).toHaveLength(1)
})

test("a refused save keeps the edits, and polling does not overwrite them", async ({ desktop: { page }, backend }) => {
	let reads = 0
	backend.handlers.set("GET /credentials/environment", response => { reads++; json(response, environment({ revision: `r${reads}`, entries: [entry("A", "1")] })) })
	backend.handlers.set("POST /credentials/environment", response => json(response, { detail: "Settings changed elsewhere. Refresh before saving." }, 409))
	await page.clock.install()
	await openEnvironment(page, backend)
	await panel(page).getByRole("button", { name: "Change A" }).click()
	await editor(page).getByLabel("Value for A").fill("2")
	await editor(page).getByRole("button", { name: "Apply" }).click()
	const seen = reads
	await page.clock.fastForward(4001)
	await expect.poll(() => reads).toBeGreaterThan(seen)
	await expect(panel(page).getByLabel("Current value for A")).toHaveText("2")
	await saveForm(page).getByRole("button", { name: "Save" }).click()
	await expect(alert(page, "Could not save settings")).toContainText("Settings changed elsewhere")
	await expect(panel(page).getByLabel("Current value for A")).toHaveText("2")
	await page.clock.fastForward(30_000)
	expect(saves(backend)).toHaveLength(1)
	// The edit was made against the first revision the screen loaded.
	expect(saves(backend)[0].body).toMatchObject({ revision: "r1" })
})

test("edits survive leaving the screen, and Escape closes the open editor", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /credentials/environment", response => json(response, environment({ entries: [entry("A", "1")] })))
	await openEnvironment(page, backend)
	await panel(page).getByRole("button", { name: "Delete A" }).click()
	await panel(page).getByRole("button", { name: "Confirm deleting A" }).click()
	await expect(panel(page).getByLabel("Current value for A")).toHaveCount(0)
	await view(page, "Runs Overview")
	await view(page, "Environment")
	await expect(panel(page).getByLabel("Current value for A")).toHaveCount(0)
	await expect(saveForm(page).getByRole("button", { name: "Save" })).toBeEnabled()
	const add = panel(page).getByRole("button", { name: "Add variable" })
	await add.click()
	await expect(editor(page)).toBeVisible()
	await page.keyboard.press("Escape")
	await expect(editor(page)).toHaveCount(0)
	await expect(add).toBeFocused()
})

test("Delete asks first, and Keep leaves the variable as it was", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /credentials/environment", response => json(response, environment({ entries: [entry("API_KEY", null, true)] })))
	await openEnvironment(page, backend)
	await panel(page).getByRole("button", { name: "Delete API_KEY" }).click()
	const confirm = panel(page).getByRole("button", { name: "Confirm deleting API_KEY" })
	await expect(confirm).toHaveText("Yes, delete")
	await expect(panel(page).getByRole("button", { name: "Change API_KEY" })).toHaveCount(0)
	await panel(page).getByRole("button", { name: "Keep" }).click()
	await expect(confirm).toHaveCount(0)
	await expect(panel(page).getByLabel("Current value for API_KEY")).toHaveText("●●●●●●●●")
	await expect(panel(page).getByRole("button", { name: "Change API_KEY" })).toBeEnabled()
	await expect(saveForm(page).getByRole("button", { name: "Save" })).toBeDisabled()
	await panel(page).getByRole("button", { name: "Delete API_KEY" }).click()
	await confirm.click()
	await expect(panel(page).getByLabel("Current value for API_KEY")).toHaveCount(0)
	await expect(saveForm(page).getByRole("button", { name: "Save" })).toBeEnabled()
	expect(saves(backend)).toHaveLength(0)
})

test("an offered setting is saved over the saved one by name, without a value", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /credentials/environment", response => json(response, environment({
		requires_password: true, entries: [entry("LOGIN_TOKEN", null, true)],
		offered: { LOGIN_TOKEN: 1 },
	})))
	backend.handlers.set("POST /credentials/environment", response => json(response, { status: "saved" }))
	await openEnvironment(page, backend)
	await saveForm(page).getByRole("button", { name: "Encrypt and save" }).click()
	const prompt = page.getByRole("dialog", { name: "Encrypt and save" })
	await prompt.getByLabel("Encryption password").fill("test password")
	await prompt.getByRole("button", { name: "Encrypt and save" }).click()
	await expect(prompt).toHaveCount(0)
	expect(saves(backend).map(request => request.body)).toEqual([{
		revision: "r1", entries: [{ name: "LOGIN_TOKEN", value: null, secret: true }], password: "test password",
	}])
})

test("an offered setting can be given a typed value before it is saved", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /credentials/environment", response => json(response, environment({
		requires_password: true, offered: { LOGIN_TOKEN: 1 },
	})))
	backend.handlers.set("POST /credentials/environment", response => json(response, { status: "saved" }))
	await openEnvironment(page, backend)
	await panel(page).getByRole("button", { name: "Change LOGIN_TOKEN" }).click()
	await editor(page).getByLabel("Value for LOGIN_TOKEN").fill("typed")
	await editor(page).getByRole("switch", { name: "Secret" }).click()
	await editor(page).getByRole("button", { name: "Apply" }).click()
	await expect(panel(page).getByLabel("Current value for LOGIN_TOKEN")).toHaveText("typed")
	await saveForm(page).getByRole("button", { name: "Encrypt and save" }).click()
	const prompt = page.getByRole("dialog", { name: "Encrypt and save" })
	await prompt.getByLabel("Encryption password").fill("test password")
	await prompt.getByRole("button", { name: "Encrypt and save" }).click()
	await expect(prompt).toHaveCount(0)
	expect(saves(backend).map(request => request.body)).toEqual([{
		revision: "r1", entries: [{ name: "LOGIN_TOKEN", value: "typed", secret: false }], password: "test password",
	}])
})

test("a deleted offered setting stays away until it is offered again", async ({ desktop: { page }, backend }) => {
	let current = environment({ offered: { LOGIN_TOKEN: 1 } })
	backend.handlers.set("GET /credentials/environment", response => json(response, current))
	await page.clock.install()
	await openEnvironment(page, backend)
	await panel(page).getByRole("button", { name: "Delete LOGIN_TOKEN" }).click()
	await panel(page).getByRole("button", { name: "Confirm deleting LOGIN_TOKEN" }).click()
	await expect(panel(page).getByLabel("Current value for LOGIN_TOKEN")).toHaveCount(0)
	current = environment({ entries: [entry("OTHER", "read again")], offered: { LOGIN_TOKEN: 1 } })
	await page.clock.fastForward(2001)
	await expect(panel(page).getByLabel("Current value for OTHER")).toHaveText("read again")
	await expect(panel(page).getByLabel("Current value for LOGIN_TOKEN")).toHaveCount(0)
	current = environment({ entries: [entry("OTHER", "read again")], offered: { LOGIN_TOKEN: 2 } })
	await page.clock.fastForward(2001)
	await expect(panel(page).getByLabel("Current value for LOGIN_TOKEN")).toHaveText("●●●●●●●●")
})

test("variables without a value are marked until one is applied", async ({ desktop: { page }, backend }) => {
	const suggestions = [{ name: "NEEDED", value: "", secret: true, source: "tool", folder: "search" }]
	backend.handlers.set("GET /credentials/environment", response => json(response,
		environment({ entries: [entry("FILLED", "1"), entry("BLANK", ""), entry("API_KEY", null, true)], suggestions })))
	await openEnvironment(page, backend)
	const variable = (name: string) => panel(page).getByLabel(`Current value for ${name}`).locator("..")
	await expect(panel(page).getByLabel("Current value for NEEDED")).toHaveText("Not set")
	await expect(variable("NEEDED")).toContainText("NEEDED [search]")
	await expect(variable("NEEDED")).toHaveAttribute("data-missing", "")
	await expect(panel(page).getByLabel("Current value for BLANK")).toHaveText("Empty")
	await expect(variable("BLANK")).toHaveAttribute("data-missing", "")
	await expect(variable("FILLED")).not.toHaveAttribute("data-missing")
	await expect(variable("API_KEY")).not.toHaveAttribute("data-missing")
	await panel(page).getByRole("button", { name: "Change NEEDED" }).click()
	await editor(page).getByLabel("Value for NEEDED").fill("secret")
	await editor(page).getByRole("button", { name: "Apply" }).click()
	await expect(panel(page).getByLabel("Current value for NEEDED")).toHaveText("●●●●●●●●")
	await expect(variable("NEEDED")).not.toHaveAttribute("data-missing")
})

test("reset deletes the saved settings on its click, once", async ({ desktop: { page }, backend }) => {
	let pending: ServerResponse | undefined
	backend.handlers.set("GET /credentials/environment", response => json(response, environment({ requires_password: true, entries: [entry("API_KEY", null, true)] })))
	backend.handlers.set("DELETE /credentials/environment", response => { pending = response })
	await openEnvironment(page, backend)
	const reset = saveForm(page).getByRole("button", { name: "Reset environment" })
	await reset.click()
	await expect.poll(() => pending).toBeDefined()
	// A second click while the reset runs is not another reset.
	await expect(reset).toBeDisabled()
	backend.handlers.set("GET /credentials/environment", response => json(response, environment()))
	json(pending!, { status: "reset" })
	await expect(page.getByRole("status").filter({ hasText: "Environment reset" })).toBeVisible()
	await expect(panel(page).getByLabel("Current value for API_KEY")).toHaveCount(0)
	expect(backend.requests.filter(request => request.method === "DELETE")).toHaveLength(1)
})

for (const theme of ["dark", "light"]) {
	test(`the screen fits narrow zoomed windows in ${theme} with an open editor`, async ({ desktop: { app, page }, backend }, testInfo) => {
		const longName = "VERY_LONG_SETTING_" + "NAME_".repeat(20)
		backend.handlers.set("GET /credentials/environment", response => json(response, environment({
			requires_password: true, entries: [entry(longName, "value-".repeat(30)), entry("API_KEY", null, true)],
		})))
		await openEnvironment(page, backend)
		if (theme === "light") await page.getByRole("button", { name: "Toggle color theme" }).click()
		await panel(page).getByRole("button", { name: "Change API_KEY" }).click()
		for (const [width, height, zoom] of [[1260, 780, 1], [640, 420, 1], [640, 420, 1.25]]) {
			await setNativeViewport(app, page, width, height, zoom)
			await expect(editor(page)).toBeVisible()
			await expect(saveForm(page).getByRole("button", { name: "Encrypt and save" })).toBeVisible()
			expect(await page.evaluate(() => document.documentElement.scrollHeight === innerHeight
				&& document.documentElement.scrollWidth === innerWidth)).toBe(true)
			const screenshot = testInfo.outputPath(`environment-${theme}-${width}-${zoom}.png`)
			await writeFile(screenshot, (await captureNative(app, page, width, height))!)
			await testInfo.attach(`environment-${theme}-${width}-${zoom}.png`, { path: screenshot, contentType: "image/png" })
		}
	})
}

test("an import's wait mark centres on the HUD, not on the window, while the message log is open", async ({ desktop: { app, page }, backend }, testInfo) => {
	const folder = testInfo.outputPath("local_tool")
	await mkdir(path.join(folder, "tools", "search"), { recursive: true })
	await writeFile(path.join(folder, "robozium.json"), JSON.stringify({ tools: ["tools/search"] }))
	await writeFile(path.join(folder, "tools", "search", "__init__.py"), "")
	credentials(backend)
	backend.handlers.set("GET /credentials/environment", response => json(response, environment()))
	// The upload stays pending, so the wait lasts.
	backend.handlers.set("POST /credentials/environment/import", () => undefined)
	await openEnvironment(page, backend)
	await page.getByRole("button", { name: "Show message log" }).click()
	await expect(panel(page).getByRole("button", { name: "Browse folder" })).toBeEnabled()
	await panel(page).getByLabel("Choose tool or skill folder").setInputFiles(folder)
	const wait = page.getByRole("status", { name: "Importing local_tool…" })
	await expect(wait).toBeVisible()
	// Side by side, then stacked under the HUD.
	for (const width of [1260, 1000]) {
		await setNativeViewport(app, page, width, 780, 1)
		const [mark, hud] = await Promise.all([wait.locator(".agent-hud__logo"), page.locator(".workspace__panes > .agent-hud")]
			.map(async locator => (await locator.boundingBox())!))
		expect(Math.abs(mark.x + mark.width / 2 - hud.x - hud.width / 2)).toBeLessThan(1)
		expect(Math.abs(mark.y + mark.height / 2 - hud.y - hud.height / 2)).toBeLessThan(1)
	}
})

test("importing a folder uploads the files its catalog lists under their relative paths and asks for a restart", async ({ desktop: { page }, backend }, testInfo) => {
	const folder = testInfo.outputPath("local_tool")
	await mkdir(path.join(folder, "tools", "search", "nested"), { recursive: true })
	await mkdir(path.join(folder, ".venv"), { recursive: true })
	await writeFile(path.join(folder, "robozium.json"), JSON.stringify({ tools: ["tools/search"], env: [".env.example"] }))
	await writeFile(path.join(folder, "tools", "search", "__init__.py"), "")
	await writeFile(path.join(folder, "tools", "search", "nested", "helper.py"), "")
	await mkdir(path.join(folder, "tools", "search", "__pycache__"), { recursive: true })
	await writeFile(path.join(folder, "tools", "search", "__pycache__", "helper.cpython-313.pyc"), "")
	await mkdir(path.join(folder, "tools", "search", ".venv", "lib"), { recursive: true })
	await writeFile(path.join(folder, "tools", "search", ".venv", "lib", "model.bin"), "")
	await writeFile(path.join(folder, "tools", "search", ".env"), "SECRET=value\n")
	await writeFile(path.join(folder, ".env.example"), "LOCAL_TOOL_KEY=\n")
	await writeFile(path.join(folder, ".venv", "unlisted.py"), "")
	await writeFile(path.join(folder, "README.md"), "")
	let current = environment()
	const status = credentials(backend)
	backend.handlers.set("GET /credentials/environment", response => json(response, current))
	backend.handlers.set("POST /credentials/environment/import", response => json(response, { detail: "An imported folder named local_tool already exists" }, 409))
	await openEnvironment(page, backend)
	const picker = panel(page).getByLabel("Choose tool or skill folder")
	// The chooser accepts a folder only once settings have loaded, as Browse shows.
	await expect(panel(page).getByRole("button", { name: "Browse folder" })).toBeEnabled()
	await picker.setInputFiles(folder)
	await expect(alert(page, "Import failed")).toContainText("already exists")
	await expect(panel(page).getByLabel("Selected tool or skill folder")).toHaveValue("local_tool")
	// A refused import changes nothing, so the app stays unlocked.
	await expect(toast(page, "Restart required")).toHaveCount(0)
	const imported = { name: "local_tool", active: false, error: null, variables: ["LOCAL_TOOL_KEY"],
		capabilities: [{ name: "local_tool", kind: "tool", selectable: true, loading: null }] }
	let pending: ServerResponse | undefined
	backend.handlers.set("POST /credentials/environment/import", response => { pending = response })
	await panel(page).getByRole("button", { name: "Import", exact: true }).click()
	// The screen shows the wait and takes no input until the outcome arrives.
	await expect(page.getByRole("status", { name: "Importing local_tool…" })).toBeVisible()
	await expect(panel(page).locator(".agent-hud__busy-content").first()).toHaveAttribute("inert", "")
	current = environment({ imports: [imported] })
	// The catalog is read before the upload starts, so the request may arrive after the busy state.
	await expect.poll(() => pending).toBeDefined()
	status.restart = true
	json(pending!, { imported, suggestions: [{ name: "LOCAL_TOOL_KEY", value: "", secret: false, source: "local_tool", folder: "local_tool" }] })
	await expect(page.getByRole("status", { name: "Importing local_tool…" })).toHaveCount(0)
	await expect(panel(page).locator(".agent-hud__busy-content").first()).not.toHaveAttribute("inert")
	await expect(page.getByRole("status").filter({ hasText: "Imported" })).toContainText("Tool local_tool found and imported. Available after restart.")
	await expect(toast(page, "Restart required")).toContainText("Restart to apply your changes.")
	await expect(panel(page)).toContainText("Available on next start")
	// Until Restart app, only Environment stays open: no runs and no dependency checks.
	await viewTrigger(page).click()
	const menu = page.getByRole("listbox", { name: "HUD view" })
	await expect(menu.getByRole("option", { name: "Runs Overview", exact: true })).toBeDisabled()
	await expect(menu.getByRole("option", { name: "Dependencies", exact: true })).toBeDisabled()
	await expect(menu.getByRole("option", { name: "Environment", exact: true })).toBeEnabled()
	await page.keyboard.press("Escape")
	// More imports and settings stay available.
	await expect(panel(page).getByRole("button", { name: "Browse folder" })).toBeEnabled()
	const uploads = backend.requests.filter(request => request.path === "/credentials/environment/import")
	expect(uploads).toHaveLength(2)
	for (const name of ["local_tool/robozium.json", "local_tool/tools/search/__init__.py", "local_tool/tools/search/nested/helper.py", "local_tool/.env.example"]) {
		expect(uploads[1].body).toContain(`name="files"; filename="${name}"`)
	}
	for (const name of ["local_tool/.venv/unlisted.py", "local_tool/README.md", "local_tool/tools/search/__pycache__/helper.cpython-313.pyc",
		"local_tool/tools/search/.venv/lib/model.bin", "local_tool/tools/search/.env"]) {
		expect(uploads[1].body).not.toContain(`filename="${name}"`)
	}
})

/** A folder's files and subfolders; `null` is a folder Chromium refuses to read, as one with links out of the tree. */
type Tree = { [name: string]: string | Tree | null }

/**
 * Synthetic drags cannot hold a real folder, so the drop carries a fake directory per top
 * folder. A real drop in the app offers a directory handle, which is read first; `entries`
 * leaves it out to test the entry reader. Both fakes answer by name only, as the reader asks,
 * and a `null` folder refuses every read.
 */
async function drop(target: Locator, folders: Tree, reader: "handle" | "entries" = "handle") {
	await target.evaluate((element, { folders, reader }) => {
		type Tree = { [name: string]: string | Tree | null }
		type Node = string | Tree | null
		const refused = () => new DOMException("Reading the folder was not allowed.", "NotAllowedError")
		const missing = (name: string) => new DOMException(`${name} is not in the folder.`, "NotFoundError")
		const child = (node: Tree | null, name: string, kind: "file" | "directory"): Node => {
			if (node === null) throw refused()
			const value = node[name]
			if (value === undefined || (kind === "file") !== (typeof value === "string")) throw missing(name)
			return value
		}
		const handle = (name: string, node: Node): object => typeof node === "string"
			? { kind: "file", name, getFile: async () => new File([node], name) }
			: { kind: "directory", name,
				getFileHandle: async (file: string) => handle(file, child(node, file, "file")),
				getDirectoryHandle: async (folder: string) => handle(folder, child(node, folder, "directory")),
				values: async function* () {
					if (node === null) throw refused()
					for (const [name, value] of Object.entries(node)) yield handle(name, value)
				} }
		type Done = (entry: object) => void
		type Fail = (error: DOMException) => void
		const answer = (node: Tree | null, name: string, kind: "file" | "directory", done: Done, fail: Fail) => {
			try {
				done(entry(name, child(node, name, kind)))
			} catch (error) {
				fail(error as DOMException)
			}
		}
		const entry = (name: string, node: Node): object => typeof node === "string"
			? { isFile: true, isDirectory: false, name, file: (done: (file: File) => void) => done(new File([node], name)) }
			: { isFile: false, isDirectory: true, name,
				getFile: (file: string, _options: unknown, done: Done, fail: Fail) => answer(node, file, "file", done, fail),
				getDirectory: (folder: string, _options: unknown, done: Done, fail: Fail) => answer(node, folder, "directory", done, fail),
				createReader: () => {
					let read = false
					return { readEntries: (done: (entries: object[]) => void, fail: Fail) => {
						if (node === null) return fail(refused())
						const batch = read ? [] : Object.entries(node).map(([name, value]) => entry(name, value))
						read = true
						done(batch)
					} }
				} }
		const items = Object.entries(folders).map(([name, node]) => ({
			kind: "file", type: "", getAsFile: () => null, webkitGetAsEntry: () => entry(name, node),
			...reader === "handle" && { getAsFileSystemHandle: async () => handle(name, node) },
		}))
		const data = { types: ["Files"], items, files: [], dropEffect: "copy" }
		for (const type of ["dragenter", "drop"]) {
			const event = new DragEvent(type, { bubbles: true, cancelable: true })
			Object.defineProperty(event, "dataTransfer", { value: data })
			element.dispatchEvent(event)
		}
	}, { folders, reader })
}

/** A checkout: the catalog's packages beside files, caches and virtual environments the import leaves alone. */
const checkout: Tree = {
	"robozium.json": JSON.stringify({ tools: ["tools/search"], env: [".env.example"] }),
	".env.example": "DROPPED_KEY=\n",
	"README.md": "",
	tools: { search: {
		"__init__.py": "", nested: { "helper.py": "" }, __pycache__: { "helper.cpython-313.pyc": "" }, ".env": "SECRET=value\n",
		// Hidden entries inside a package are skipped by name, never opened.
		".venv": null,
	} },
	// A virtual environment whose links point out of the tree: Chromium refuses to read it, and the drop never asks.
	".venv": null,
}
const uploaded = ["dropped_tool/robozium.json", "dropped_tool/.env.example", "dropped_tool/tools/search/__init__.py", "dropped_tool/tools/search/nested/helper.py"]
const leftAlone = ["dropped_tool/README.md", "dropped_tool/tools/search/__pycache__/helper.cpython-313.pyc", "dropped_tool/tools/search/.env"]

for (const reader of ["handle", "entries"] as const) {
	test(`a dropped folder read from its ${reader === "handle" ? "directory handle" : "entries"} uploads only the files its catalog lists, under their relative paths`, async ({ desktop: { page }, backend }) => {
		backend.handlers.set("GET /credentials/environment", response => json(response, environment()))
		let pending: ServerResponse | undefined
		backend.handlers.set("POST /credentials/environment/import", response => { pending = response })
		await openEnvironment(page, backend)
		const form = page.getByRole("form", { name: "Import tool or skill" })
		await expect(form.getByRole("button", { name: "Browse folder" })).toBeEnabled()
		await drop(form, { dropped_tool: checkout }, reader)
		await expect(form.getByLabel("Selected tool or skill folder")).toHaveValue("dropped_tool")
		await expect(page.getByRole("status", { name: "Importing dropped_tool…" })).toBeVisible()
		await expect.poll(() => pending).toBeDefined()
		const imported = { name: "dropped_tool", active: false, error: null, variables: ["DROPPED_KEY"],
			capabilities: [{ name: "search", kind: "tool", selectable: true, loading: null }] }
		json(pending!, { imported, suggestions: [] })
		await expect(page.getByRole("status").filter({ hasText: "Imported" })).toContainText("Tool search found and imported.")
		const [upload] = backend.requests.filter(request => request.path === "/credentials/environment/import")
		for (const name of uploaded) expect(upload.body).toContain(`name="files"; filename="${name}"`)
		for (const name of leftAlone) expect(upload.body).not.toContain(`filename="${name}"`)
		expect(upload.body).not.toContain(".venv")
	})
}

test("a dropped folder that cannot be read says so and uploads nothing", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /credentials/environment", response => json(response, environment()))
	await openEnvironment(page, backend)
	const form = page.getByRole("form", { name: "Import tool or skill" })
	await expect(form.getByRole("button", { name: "Browse folder" })).toBeEnabled()
	await drop(form, { locked_tool: null })
	await expect(alert(page, "Import failed")).toContainText("Robozium was not allowed to read the folder.")
	expect(backend.requests.filter(request => request.path === "/credentials/environment/import")).toHaveLength(0)
})

test("a drop without a catalog, or of more than one folder, is refused before anything is uploaded", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /credentials/environment", response => json(response, environment()))
	await openEnvironment(page, backend)
	const form = page.getByRole("form", { name: "Import tool or skill" })
	await expect(form.getByRole("button", { name: "Browse folder" })).toBeEnabled()
	await drop(form, { loose_tool: { "__init__.py": "" } })
	await expect(page.getByRole("alert").filter({ hasText: "robozium.json is missing at the folder root" })).toBeVisible()
	await drop(form, { one: { "robozium.json": "{}" }, two: { "robozium.json": "{}" } })
	await expect(page.getByRole("alert").filter({ hasText: "Drop one folder." })).toBeVisible()
	expect(backend.requests.filter(request => request.path === "/credentials/environment/import")).toHaveLength(0)
})

test("dropping a real checkout reads only the catalog paths and never its virtual environment", async ({ desktop: { page }, backend }, testInfo) => {
	const folder = testInfo.outputPath("real_tool")
	await mkdir(path.join(folder, "tools", "search"), { recursive: true })
	await mkdir(path.join(folder, ".venv", "bin"), { recursive: true })
	await mkdir(path.join(folder, ".venv", "locked"))
	await writeFile(path.join(folder, "robozium.json"), JSON.stringify({ tools: ["tools/search"], env: [".env.example"] }))
	await writeFile(path.join(folder, ".env.example"), "REAL_KEY=\n")
	await writeFile(path.join(folder, "tools", "search", "__init__.py"), "")
	await writeFile(path.join(folder, "README.md"), "")
	// A virtual environment as uv makes one: its interpreter links out of the tree. A folder
	// nobody may list stands for whatever else Chromium refuses to read; the import never asks.
	await symlink("/usr/bin/env", path.join(folder, ".venv", "bin", "python"))
	await chmod(path.join(folder, ".venv", "locked"), 0)
	backend.handlers.set("GET /credentials/environment", response => json(response, environment()))
	let pending: ServerResponse | undefined
	backend.handlers.set("POST /credentials/environment/import", response => { pending = response })
	await openEnvironment(page, backend)
	const form = page.getByRole("form", { name: "Import tool or skill" })
	await expect(form.getByRole("button", { name: "Browse folder" })).toBeEnabled()
	// The DevTools protocol drops the real folder as the desktop does, so Chromium offers its handle.
	const box = (await form.boundingBox())!
	const at = { x: box.x + box.width / 2, y: box.y + box.height / 2 }
	const data = { items: [], files: [folder], dragOperationsMask: 1 }
	const session = await page.context().newCDPSession(page)
	for (const type of ["dragEnter", "dragOver", "drop"] as const) await session.send("Input.dispatchDragEvent", { type, ...at, data })
	await expect(form.getByLabel("Selected tool or skill folder")).toHaveValue("real_tool")
	await expect.poll(() => pending).toBeDefined()
	const imported = { name: "real_tool", active: false, error: null, variables: ["REAL_KEY"],
		capabilities: [{ name: "search", kind: "tool", selectable: true, loading: null }] }
	json(pending!, { imported, suggestions: [] })
	await expect(page.getByRole("status").filter({ hasText: "Imported" })).toContainText("Tool search found and imported.")
	const [upload] = backend.requests.filter(request => request.path === "/credentials/environment/import")
	for (const name of ["real_tool/robozium.json", "real_tool/.env.example", "real_tool/tools/search/__init__.py"]) {
		expect(upload.body).toContain(`name="files"; filename="${name}"`)
	}
	expect(upload.body).not.toContain("README.md")
	expect(upload.body).not.toContain(".venv")
})

test("a folder without robozium.json is refused before anything is uploaded", async ({ desktop: { page }, backend }, testInfo) => {
	const folder = testInfo.outputPath("loose_tool")
	await mkdir(folder, { recursive: true })
	await writeFile(path.join(folder, "__init__.py"), "")
	backend.handlers.set("GET /credentials/environment", response => json(response, environment()))
	await openEnvironment(page, backend)
	await expect(panel(page).getByRole("button", { name: "Browse folder" })).toBeEnabled()
	await panel(page).getByLabel("Choose tool or skill folder").setInputFiles(folder)
	await expect(alert(page, "Import failed")).toContainText("robozium.json is missing at the folder root")
	expect(backend.requests.filter(request => request.path === "/credentials/environment/import")).toHaveLength(0)
})

test("an import that did not load shows why and can be removed", async ({ desktop: { page }, backend }) => {
	const broken = { name: "old_tool", active: false, variables: [], capabilities: [],
		error: "old_tool: robozium.json is missing at the folder root" }
	let current = environment({ imports: [broken] })
	backend.handlers.set("GET /credentials/environment", response => json(response, current))
	backend.handlers.set("DELETE /credentials/environment/imports/old_tool", response => {
		current = environment()
		json(response, { status: "removed" })
	})
	await openEnvironment(page, backend)
	const imports = panel(page).getByRole("region", { name: "Tools and skills" })
	await expect(imports).toContainText("old_tool Not loaded")
	await expect(imports).toContainText("robozium.json is missing at the folder root")
	await expect(imports).not.toContainText("Available on next start")
	await imports.getByRole("button", { name: "Remove old_tool" }).click()
	await imports.getByRole("button", { name: "Confirm removing old_tool" }).click()
	await expect(imports).toContainText("No imports yet.")
})

test("removing an import asks for confirmation, keeps it on failure, and asks for a restart", async ({ desktop: { page }, backend }) => {
	const imported = { name: "local_tool", active: true, error: null, variables: [],
		capabilities: [{ name: "local_tool", kind: "tool", selectable: true, loading: null }] }
	let current = environment({ imports: [imported] })
	const status = credentials(backend)
	backend.handlers.set("GET /credentials/environment", response => json(response, current))
	backend.handlers.set("DELETE /credentials/environment/imports/local_tool", response => json(response, { detail: "Stop all runs first" }, 409))
	await openEnvironment(page, backend)
	const imports = panel(page).getByRole("region", { name: "Tools and skills" })
	await imports.getByRole("button", { name: "Remove local_tool" }).click()
	await imports.getByRole("button", { name: "Confirm removing local_tool" }).click()
	await expect(alert(page, "Remove failed")).toContainText("Stop all runs first")
	await expect(imports.getByText("local tool", { exact: true })).toBeVisible()
	backend.handlers.set("DELETE /credentials/environment/imports/local_tool", response => {
		current = environment()
		status.restart = true
		json(response, { status: "removed" })
	})
	await imports.getByRole("button", { name: "Remove local_tool" }).click()
	await imports.getByRole("button", { name: "Confirm removing local_tool" }).click()
	await expect(page.getByRole("status").filter({ hasText: "Removed" })).toContainText("Removed local_tool. Takes effect after restart.")
	await expect(imports).toContainText("No imports yet.")
	await expect(toast(page, "Restart required")).toContainText("Restart to apply your changes.")
	expect(backend.requests.filter(request => request.method === "DELETE" && request.path === "/credentials/environment/imports/local_tool")).toHaveLength(2)
})

test("Restart app covers the HUD until the app exits, expects the outage, and a close shows Stopping", async ({ desktop: { app, page }, backend }) => {
	// The relaunch never finishes, as when the app is about to exit.
	await app.evaluate(({ ipcMain }) => {
		ipcMain.removeHandler("desktop:relaunch")
		ipcMain.handle("desktop:relaunch", () => new Promise<void>(() => {}))
	})
	backend.handlers.set("GET /credentials/environment", response => json(response, environment()))
	await openEnvironment(page, backend)
	await panel(page).getByRole("button", { name: "Restart app" }).click()
	await expect(page.locator(".startup[data-stage='loading']")).toBeVisible()
	// The covered HUD is inert: keyboard focus never reaches its controls.
	await expect(page.locator(".backend-startup__app")).toHaveAttribute("inert", "")
	for (let step = 0; step < 6; step++) {
		await page.keyboard.press("Tab")
		expect(await page.evaluate(() => Boolean(document.activeElement?.closest(".backend-startup__app")))).toBe(false)
	}
	// The backend goes away during the restart: an expected outage, not a failure toast.
	const before = backend.requests.filter(request => request.path === "/ready").length
	backend.handlers.set("GET /ready", response => json(response, { detail: "Restarting" }, 503))
	await expect.poll(() => backend.requests.filter(request => request.path === "/ready").length, { timeout: 10_000 }).toBeGreaterThan(before)
	await expect(toast(page, "Backend unavailable")).toHaveCount(0)
	await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].webContents.send("desktop:closing"))
	await expect(page.locator(".startup .startup__label")).toHaveAttribute("data-label", "stopping")
})

test("while the backend is disconnected, Environment stops reading the settings", async ({ desktop: { page }, backend }) => {
	backend.handlers.set("GET /credentials/environment", response => json(response, environment({ entries: [entry("A", "1")] })))
	await page.clock.install()
	await openEnvironment(page, backend)
	await expect(panel(page).getByLabel("Current value for A")).toHaveText("1")
	const reads = () => backend.requests.filter(request => request.path === "/credentials/environment").length
	backend.handlers.set("GET /ready", response => json(response, { detail: "Backend gone" }, 503))
	backend.handlers.set("GET /credentials/environment", response => json(response, { detail: "Backend gone" }, 503))
	// The next readiness check fails, which disconnects the HUD.
	await page.clock.fastForward(5001)
	await expect(toast(page, "Backend unavailable")).toBeVisible()
	const disconnected = reads()
	// The settings poll every two seconds while connected; disconnected, they wait.
	await page.clock.fastForward(10_000)
	expect(reads()).toBe(disconnected)
})

test("Restart app refuses unsaved edits and restarts once they are saved", async ({ desktop: { app, page }, backend }) => {
	await app.evaluate(({ ipcMain }) => {
		ipcMain.removeHandler("desktop:relaunch")
		ipcMain.handle("desktop:relaunch", () => { Reflect.set(globalThis, "relaunches", (Reflect.get(globalThis, "relaunches") ?? 0) + 1) })
	})
	const relaunches = () => app.evaluate(() => Reflect.get(globalThis, "relaunches") ?? 0)
	backend.handlers.set("GET /credentials/environment", response => json(response, environment({ entries: [entry("A", "1")] })))
	backend.handlers.set("POST /credentials/environment", response => {
		backend.handlers.set("GET /credentials/environment", reply => json(reply, environment({ revision: "r2" })))
		json(response, { status: "saved" })
	})
	await openEnvironment(page, backend)
	await panel(page).getByRole("button", { name: "Delete A" }).click()
	await panel(page).getByRole("button", { name: "Confirm deleting A" }).click()
	const restart = panel(page).getByRole("button", { name: "Restart app" })
	await restart.click()
	// The toast only informs; the button stays live and nothing is remembered.
	await expect(toast(page, "Unsaved changes")).toContainText("Save or undo your changes before restarting.")
	expect(await relaunches()).toBe(0)
	await expect(restart).toBeEnabled()
	await saveForm(page).getByRole("button", { name: "Save" }).click()
	await expect(page.getByRole("status").filter({ hasText: "Settings saved" })).toBeVisible()
	await restart.click()
	await expect.poll(relaunches).toBe(1)
	await expect(panel(page).getByRole("button", { name: "Restarting…" })).toBeDisabled()
	// The loading screen stays until the app exits; this stub never does.
	await expect(page.locator(".startup[data-stage='loading']")).toBeVisible()
})
