import { _electron, expect } from "@playwright/test"
import { mkdtemp, rm } from "node:fs/promises"
import { tmpdir } from "node:os"
import path from "node:path"
import { json, launchArgs, startupDone, test, toast } from "./native"

const screen = ".startup"
const launchButton = "button:text-is('Launch')"

test("disabled imports are explained while the HUD stays usable", async ({ desktop: { page }, fakeBackend }) => {
	fakeBackend.handlers.set("GET /ready", response => json(response, { status: "ready", warning: "Example disabled. See Environment." }))
	await page.reload()
	await startupDone(page)
	await expect(toast(page, "Import warning")).toContainText("Example disabled. See Environment.")
	await expect(page.locator(launchButton)).toBeEnabled()
})

test("the launch animation plays, then fades into the HUD already drawn beneath it", async ({ fakeBackend }) => {
	const directory = await mkdtemp(path.join(tmpdir(), "robozium-startup-"))
	try {
		const app = await _electron.launch({
			args: launchArgs(fakeBackend.url),
			chromiumSandbox: true,
			cwd: directory,
			env: { ...process.env, ROBOZIUM_DESKTOP_TEST_DATA: path.join(directory, "profile") },
			timeout: 15_000,
		})
		try {
			const page = await app.firstWindow()
			expect(await app.evaluate(({ BrowserWindow }) => new Promise(resolve => {
				const window = BrowserWindow.getAllWindows()[0]
				const shown = () => resolve(window.webContents.executeJavaScript(
					"({ intro: document.querySelector(\".startup[data-stage='intro']\") !== null, loading: [...document.fonts].filter(face => face.status === 'loading').length })"))
				if (window.isVisible()) shown()
				else window.once("show", shown)
			}))).toEqual({ intro: true, loading: 0 })
			await expect(page.locator(`${screen}[data-stage='intro']`)).toBeVisible()
			await expect(page.locator(launchButton)).toHaveCount(1)
			await expect(page.locator(`${screen} .startup__hud`)).toHaveCount(0)
			await page.locator(`${screen}[data-stage='handoff']`).waitFor({ timeout: 15_000 })
			await expect(page.locator(launchButton)).toBeVisible()
			await startupDone(page)
			await page.locator(launchButton).click()
		} finally {
			await app.close()
		}
	} finally {
		await rm(directory, { recursive: true, force: true })
	}
})

test("a failed start shows its reason and Retry in a toast, leaving the loader in place", async ({ desktop: { app, page } }) => {
	await app.evaluate(({ ipcMain }) => {
		let status: object = { state: "error", message: 'Podman is unavailable. Run "podman info" in a terminal to see why, then retry.' }
		Reflect.set(globalThis, "retries", 0)
		for (const channel of ["backend-status", "retry-backend"]) ipcMain.removeHandler(`desktop:${channel}`)
		ipcMain.handle("desktop:backend-status", () => status)
		ipcMain.handle("desktop:retry-backend", () => {
			Reflect.set(globalThis, "retries", Reflect.get(globalThis, "retries") + 1)
			status = { state: "ready", message: "Backend ready" }
		})
	})
	await page.emulateMedia({ reducedMotion: "reduce" })
	await page.reload()
	const failure = toast(page, "Robozium could not start")
	await expect(failure).toContainText('Podman is unavailable. Run "podman info" in a terminal to see why, then retry.')
	await expect(page.locator(launchButton)).toHaveCount(0)
	expect(await page.locator(`${screen} .startup__loading`).evaluate(loader => {
		const rect = loader.getBoundingClientRect()
		return Math.abs(rect.y + rect.height / 2 - innerHeight / 2) < 1
	})).toBe(true)
	await failure.getByRole("button", { name: "Retry", exact: true }).click()
	await startupDone(page)
	await expect(page.locator(launchButton)).toBeVisible()
	expect(await app.evaluate(() => Reflect.get(globalThis, "retries"))).toBe(1)
})

test("a rebuild reads Updating with a progress bar, then fades to Loading without moving the label", async ({ desktop: { app, page } }) => {
	await app.evaluate(({ ipcMain }) => {
		Reflect.set(globalThis, "status", { state: "starting", message: "Building the backend…", stage: "updating", progress: 0.45 })
		ipcMain.removeHandler("desktop:backend-status")
		ipcMain.handle("desktop:backend-status", () => Reflect.get(globalThis, "status"))
	})
	await page.emulateMedia({ reducedMotion: "reduce" })
	await page.reload()
	const label = page.locator(`${screen} .startup__label`)
	const bar = page.getByRole("progressbar")
	await expect(label).toHaveAttribute("data-label", "updating")
	await expect(bar).toHaveAccessibleName("Updating")
	const version = page.locator(`${screen} .app-version`)
	await expect(version).toHaveText(`V${await app.evaluate(({ app }) => app.getVersion())}`)
	await expect(bar).toHaveAttribute("aria-valuenow", "45")
	await expect(bar.locator(".startup__progress-segment[data-active]")).toHaveCount(9)
	const place = () => label.evaluate(element => JSON.stringify(element.getBoundingClientRect()))
	const updatingPlace = await place()

	await app.evaluate(() => Reflect.set(globalThis, "status", { state: "starting", message: "Starting the backend…", progress: 0.96 }))
	await expect(label).toHaveAttribute("data-label", "loading")
	await expect(bar).toHaveAttribute("aria-valuenow", "96")
	await expect(bar).toHaveAccessibleName("Loading")
	await expect(version).toHaveCount(0)
	expect(await place()).toBe(updatingPlace)

	await app.evaluate(() => Reflect.set(globalThis, "status", { state: "ready", message: "Backend ready" }))
	await startupDone(page)
})

test("a start without a rebuild shows neither Updating nor a progress bar", async ({ desktop: { app, page } }) => {
	await app.evaluate(({ ipcMain }) => {
		Reflect.set(globalThis, "status", { state: "starting", message: "Starting the backend…" })
		ipcMain.removeHandler("desktop:backend-status")
		ipcMain.handle("desktop:backend-status", () => Reflect.get(globalThis, "status"))
	})
	await page.emulateMedia({ reducedMotion: "reduce" })
	await page.reload()
	await expect(page.locator(`${screen} .startup__label`)).toBeVisible()
	await expect(page.locator(`${screen} .startup__label`)).not.toHaveAttribute("data-updating")
	await expect(page.getByRole("progressbar")).toHaveCount(0)
	await app.evaluate(() => Reflect.set(globalThis, "status", { state: "ready", message: "Backend ready" }))
	await startupDone(page)
})

test("a failed rebuild clears the bar, so a retry that builds nothing shows none", async ({ desktop: { app, page } }) => {
	await app.evaluate(({ ipcMain }) => {
		Reflect.set(globalThis, "status", { state: "starting", message: "Building the backend…", progress: 0.9 })
		for (const channel of ["backend-status", "retry-backend"]) ipcMain.removeHandler(`desktop:${channel}`)
		ipcMain.handle("desktop:backend-status", () => Reflect.get(globalThis, "status"))
		ipcMain.handle("desktop:retry-backend", () => Reflect.set(globalThis, "status", { state: "starting", message: "Starting the backend…" }))
	})
	await page.emulateMedia({ reducedMotion: "reduce" })
	await page.reload()
	const bar = page.getByRole("progressbar")
	await expect(bar).toHaveAttribute("aria-valuenow", "90")
	await app.evaluate(() => Reflect.set(globalThis, "status", { state: "error", message: "The backend did not start." }))
	const failure = toast(page, "Robozium could not start")
	await expect(failure).toBeVisible()
	await expect(bar).toHaveCount(0)
	await failure.getByRole("button", { name: "Retry", exact: true }).click()
	await expect(page.locator(`${screen} .startup__label`)).toContainText("Starting the backend…")
	await expect(bar).toHaveCount(0)
	await app.evaluate(() => Reflect.set(globalThis, "status", { state: "ready", message: "Backend ready" }))
	await startupDone(page)
})

test("closing covers the HUD with Stopping while the backend stops, without an outage toast", async ({ desktop: { app, page }, fakeBackend }) => {
	await expect(page.locator(launchButton)).toBeVisible()
	await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].webContents.send("desktop:closing"))
	const label = page.locator(`${screen} .startup__label`)
	await expect(label).toHaveAttribute("data-label", "stopping")
	await expect(label).toHaveText("Stopping runs and the backend…")
	await expect(page.getByRole("progressbar")).toHaveCount(0)
	fakeBackend.handlers.set("GET /ready", response => json(response, { detail: "Stopping" }, 503))
	const checks = fakeBackend.requests.filter(request => request.path === "/ready").length
	await expect.poll(() => fakeBackend.requests.filter(request => request.path === "/ready").length, { timeout: 10_000 }).toBeGreaterThan(checks)
	await expect(page.getByRole("region", { name: "Notifications" }).locator(".agent-error-toast--visible")).toHaveCount(0)
	await expect(label).toHaveAttribute("data-label", "stopping")
})

test("closing during the launch animation still shows Stopping", async ({ fakeBackend }) => {
	const directory = await mkdtemp(path.join(tmpdir(), "robozium-startup-"))
	try {
		const app = await _electron.launch({
			args: launchArgs(fakeBackend.url),
			chromiumSandbox: true,
			cwd: directory,
			env: { ...process.env, ROBOZIUM_DESKTOP_TEST_DATA: path.join(directory, "profile") },
			timeout: 15_000,
		})
		try {
			const page = await app.firstWindow()
			await expect(page.locator(`${screen}[data-stage='intro']`)).toBeVisible()
			await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].webContents.send("desktop:closing"))
			await expect(page.locator(`${screen} .startup__label`)).toHaveAttribute("data-label", "stopping")
		} finally {
			await app.close()
		}
	} finally {
		await rm(directory, { recursive: true, force: true })
	}
})

test("a document loaded during the close, such as a reload, shows Stopping from the status", async ({ desktop: { app, page } }) => {
	await app.evaluate(({ ipcMain }) => {
		ipcMain.removeHandler("desktop:backend-status")
		ipcMain.handle("desktop:backend-status", () => ({ state: "stopping", message: "Stopping runs and the backend…" }))
	})
	await page.reload()
	await expect(page.locator(`${screen} .startup__label`)).toHaveAttribute("data-label", "stopping")
	await expect(page.getByRole("region", { name: "Notifications" }).locator(".agent-error-toast--visible")).toHaveCount(0)
})
