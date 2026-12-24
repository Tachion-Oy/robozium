import { expect, type Page } from "@playwright/test"
import type { ServerResponse } from "node:http"
import { documentUrl, preload, runTrigger, waitForPanelLayout } from "./native"
import { test, expectOverview, json, prepareRun, project, snapshot, start, replyBox, view } from "./run-fixture"

// A fake device gives the permitted microphone a signal under Xvfb.
test.use({ launchSwitches: ["--use-fake-device-for-media-stream"] })

const record = (page: Page) => page.locator(".agent-hud__dictate")
const send = (page: Page) => page.locator(".agent-hud__send")
const waiting = () => snapshot({ status: "awaiting_user_input", current_prompt_id: "p1", current_prompt: "Question p1" })

async function observeMicrophone(page: Page, delayFirst = false) {
	const device = await page.evaluateHandle(delayFirst => {
		const tracks: MediaStreamTrack[] = []
		let release!: () => void
		const permission = new Promise<void>(resolve => { release = resolve })
		const open = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
		navigator.mediaDevices.getUserMedia = async constraints => {
			const stream = await open(constraints)
			tracks.push(...stream.getAudioTracks())
			if (delayFirst && tracks.length === 1) await permission
			return stream
		}
		return { tracks, release }
	}, delayFirst)
	return {
		states: () => device.evaluate(({ tracks }) => tracks.map(track => track.readyState)),
		release: () => device.evaluate(({ release }) => release()),
	}
}

async function beginRecording(page: Page) {
	await record(page).click()
	await expect(record(page)).toHaveAccessibleName("Stop")
	await page.waitForFunction(() => Boolean(document.querySelector(".agent-hud__dictate-meter [data-active]")))
}

test("zoom and layout keep recording until another view stops the microphone and transcribes the draft", async ({ desktop: { page }, backend }) => {
	prepareRun(backend)
	backend.handlers.set("GET /credentials/environment", response => json(response, {
		revision: "r1", entries: [], overrides: [], requires_password: false, idle: true,
		suggestions: [], example_errors: [], imports: [],
	}))
	backend.handlers.set("POST /transcribe", response => json(response, { text: "words" }))
	await start(page, backend)
	const microphone = await observeMicrophone(page)
	await replyBox(page).fill("Draft")
	await beginRecording(page)
	for (const name of ["Zoom in", "Zoom out", "Move panel divider up", "Show message log"]) {
		await page.getByRole("button", { name, exact: true }).click()
		await expect(record(page)).toHaveAccessibleName("Stop")
	}
	expect(await microphone.states()).toEqual(["live"])
	await view(page, "Environment")
	await expect.poll(microphone.states).toEqual(["ended"])
	await expect.poll(() => backend.requests.filter(request => request.path === "/transcribe")).toHaveLength(1)
	await view(page, "Current Runs")
	await expect(replyBox(page)).toHaveValue("Draft words")
	await expect(record(page)).toHaveAccessibleName("Record")
})

test("Details and hiding the window stop dictation without resuming on return", async ({ desktop: { page, app }, backend }) => {
	prepareRun(backend)
	backend.handlers.set("POST /transcribe", response => json(response, { text: "words" }))
	await start(page, backend)
	const microphone = await observeMicrophone(page)
	await beginRecording(page)
	await page.getByRole("button", { name: "Details", exact: true }).click()
	await expect.poll(microphone.states).toEqual(["ended"])
	await page.getByRole("button", { name: "Back", exact: true }).click()
	await expect(replyBox(page)).toHaveValue("words")
	await beginRecording(page)
	await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].hide())
	await expect.poll(microphone.states).toEqual(["ended", "ended"])
	await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].show())
	await expect(replyBox(page)).toHaveValue("words words")
	await expect(record(page)).toHaveAccessibleName("Record")
})

test("leaving during microphone permission cannot revive the old recording", async ({ desktop: { page }, backend }) => {
	prepareRun(backend)
	backend.handlers.set("GET /admin/dependencies", response => json(response, []))
	await start(page, backend)
	const microphone = await observeMicrophone(page, true)
	await record(page).click()
	await expect.poll(microphone.states).toEqual(["live"])
	await view(page, "Dependencies")
	await view(page, "Current Runs")
	await beginRecording(page)
	await microphone.release()
	await expect.poll(microphone.states).toEqual(["ended", "live"])
	await expect(record(page)).toHaveAccessibleName("Stop")
	expect(backend.requests.filter(request => request.path === "/transcribe")).toHaveLength(0)
})

test("a completed run releases the microphone without uploading the abandoned recording", async ({ desktop: { page }, backend }) => {
	prepareRun(backend)
	let current = snapshot()
	backend.handlers.set("GET /run/run-one", response => json(response, current))
	await page.clock.install()
	await start(page, backend)
	const microphone = await observeMicrophone(page)
	await beginRecording(page)
	current = snapshot({ status: "completed" })
	await page.clock.fastForward(2001)
	await expectOverview(page)
	await expect.poll(microphone.states).toEqual(["ended"])
	expect(backend.requests.filter(request => request.path === "/transcribe")).toHaveLength(0)
})

for (const stage of ["recording", "transcribing"]) {
	test(`switching runs while ${stage} discards the old dictation`, async ({ desktop: { page }, backend }) => {
		prepareRun(backend, "run-first", "first-project")
		prepareRun(backend, "run-second", "second-project")
		backend.handlers.set("GET /projects", response => json(response, [
			project("first-project", { status: "running", run_id: "run-first" }),
			project("second-project", { status: "running", run_id: "run-second" }),
		]))
		let pending: ServerResponse | undefined
		backend.handlers.set("POST /transcribe", response => { pending = response })
		await backend.open()
		await page.getByRole("button", { name: "Open first-project" }).click()
		const microphone = await observeMicrophone(page)
		await beginRecording(page)
		if (stage === "transcribing") {
			await record(page).click()
			await expect.poll(() => pending).toBeDefined()
		}
		await runTrigger(page).click()
		await page.getByRole("option", { name: "second-project" }).click()
		await expect(runTrigger(page)).toHaveAttribute("title", "second-project")
		await expect.poll(microphone.states).toEqual(["ended"])
		await expect(record(page)).toHaveAccessibleName("Record")
		if (stage === "transcribing") await expect.poll(() => pending?.closed).toBe(true)
		else expect(pending).toBeUndefined()
		await expect(replyBox(page)).toHaveValue("")
		await expect(page.getByRole("alert")).toHaveCount(0)
	})
}

test("the five-minute limit stops once, warns and transcribes, with a fresh timer per recording", async ({ desktop: { page }, backend }) => {
	prepareRun(backend)
	backend.handlers.set("POST /transcribe", response => json(response, { text: "words" }))
	await start(page, backend)
	await page.clock.install()
	const microphone = await observeMicrophone(page)
	const warning = page.getByRole("status").filter({ hasText: "Maximum recording time reached" })
	await beginRecording(page)
	await page.clock.fastForward(120_000)
	await record(page).click()
	await expect(replyBox(page)).toHaveValue("words")
	await beginRecording(page)
	await page.clock.fastForward(240_000)
	await expect(warning).toHaveCount(0)
	await expect(record(page)).toHaveAccessibleName("Stop")
	await page.clock.fastForward(60_000)
	await expect(warning).toContainText("Recording stopped after 5 minutes.")
	await expect.poll(microphone.states).toEqual(["ended", "ended"])
	await expect(replyBox(page)).toHaveValue("words words")
	await expect(record(page)).toHaveAccessibleName("Record")
	expect(backend.requests.filter(request => request.path === "/transcribe")).toHaveLength(2)
})

test("Record dictates into the draft: recording, transcribing, then the text joins the draft", async ({ desktop: { page }, backend }) => {
	prepareRun(backend)
	backend.handlers.set("GET /run/run-one", response => json(response, waiting()))
	let pending: ServerResponse | undefined
	let upload = ""
	backend.handlers.set("POST /transcribe", (response, body) => {
		upload = String(body)
		pending = response
	})
	await start(page, backend)
	await replyBox(page).fill("Draft ")
	await expect(record(page)).toBeEnabled()
	await record(page).click()
	await expect(record(page)).toHaveAttribute("aria-pressed", "true")
	await expect(record(page)).toHaveAccessibleName("Stop")
	const meter = page.locator(".agent-hud__dictate-meter")
	await expect(meter).toBeVisible()
	expect(await meter.locator(".agent-hud__dictate-meter-segment").evaluateAll(segments =>
		segments.map(segment => segment.getBoundingClientRect().width > 0))).toEqual(Array(6).fill(true))
	expect(await meter.evaluate(element => new Promise<boolean>(resolve => {
		const lit = new MutationObserver(() => {
			if (!element.querySelector("[data-active]")) return
			lit.disconnect()
			resolve(true)
		})
		lit.observe(element, { subtree: true, attributes: true })
		setTimeout(() => resolve(false), 4000)
	}))).toBe(true)
	await page.waitForTimeout(500)
	await record(page).click()
	await expect(record(page)).toHaveAccessibleName("Transcribing voice input")
	await expect(record(page)).toBeDisabled()
	await expect.poll(() => pending).toBeDefined()
	expect(upload).toContain('filename="recording.webm"')
	expect(upload).toMatch(/Content-Type: audio\/webm/)
	json(pending!, { text: " dictated words " })
	await expect(replyBox(page)).toHaveValue("Draft dictated words")
	await expect(record(page)).toHaveAccessibleName("Record")
	await expect(record(page)).toBeEnabled()
})

test("a reply cannot be queued while a recording or its transcription runs", async ({ desktop: { page }, backend }) => {
	prepareRun(backend)
	let pending: ServerResponse | undefined
	backend.handlers.set("POST /transcribe", response => { pending = response })
	await start(page, backend)
	await replyBox(page).fill("Draft")
	await expect(send(page)).toBeEnabled()
	await record(page).click()
	await expect(record(page)).toHaveAccessibleName("Stop")
	await expect(send(page)).toBeDisabled()
	await page.waitForTimeout(500)
	await record(page).click()
	await expect.poll(() => pending).toBeDefined()
	await expect(send(page)).toBeDisabled()
	json(pending!, { text: "dictated" })
	await expect(replyBox(page)).toHaveValue("Draft dictated")
	await expect(send(page)).toBeEnabled()
})

test("light Record is as wide while it records as at rest, and stays where it is", async ({ desktop: { page }, backend }) => {
	prepareRun(backend)
	backend.handlers.set("GET /run/run-one", response => json(response, waiting()))
	await start(page, backend)
	await page.getByRole("button", { name: "Toggle color theme" }).click()
	await expect(page.locator('html[data-theme="light"]:not([data-theme-switching])')).toHaveCount(1)
	await waitForPanelLayout(page)
	const box = () => record(page).evaluate(button => {
		const { left, top, width, height } = button.getBoundingClientRect()
		return { left, top, width, height }
	})
	const resting = await box()
	await record(page).click()
	await expect(page.locator(".agent-hud__dictate-meter")).toBeVisible()
	expect(await box()).toEqual(resting)
})

test("a missing key is a notice, a provider failure an error, and both keep the draft", async ({ desktop: { page }, backend }) => {
	prepareRun(backend)
	backend.handlers.set("GET /run/run-one", response => json(response, waiting()))
	const detail = "Dictation needs an API key for groq. Add it under Environment, then record again."
	backend.handlers.set("POST /transcribe", response => json(response, { detail }, 409))
	await start(page, backend)
	await replyBox(page).fill("Keep me")
	await record(page).click()
	await expect(record(page)).toHaveAttribute("aria-pressed", "true")
	await page.waitForTimeout(500)
	await record(page).click()
	const notice = page.getByRole("status").filter({ hasText: "Dictation unavailable" })
	await expect(notice).toContainText(detail)
	await expect(notice).not.toContainText("API request failed")
	await expect(page.getByRole("alert")).toHaveCount(0)
	await notice.getByRole("button", { name: "Dismiss info notification" }).click()

	const reason = "Groq transcription failed: APIConnectionError: Connection error."
	backend.handlers.set("POST /transcribe", response => json(response, { detail: reason }, 502))
	await record(page).click()
	await expect(record(page)).toHaveAttribute("aria-pressed", "true")
	await page.waitForTimeout(500)
	await record(page).click()
	await expect(page.getByRole("alert").filter({ hasText: "Transcription failed" })).toContainText(reason)
	await expect(replyBox(page)).toHaveValue("Keep me")
	await expect(record(page)).toBeEnabled()
})

test("only the app's own document may use the microphone, and only for audio", async ({ desktop: { app, page } }) => {
	const media = (constraints: MediaStreamConstraints) => page.evaluate(async constraints => {
		try {
			const stream = await navigator.mediaDevices.getUserMedia(constraints)
			stream.getTracks().forEach(track => track.stop())
			return "allowed"
		} catch (error) {
			return (error as Error).name
		}
	}, constraints)
	expect(await media({ audio: true })).toBe("allowed")
	expect(await media({ video: true })).toBe("NotAllowedError")
	expect(await media({ audio: true, video: true })).toBe("NotAllowedError")
	expect(await page.evaluate(() => Notification.requestPermission())).toBe("denied")
	expect(await app.evaluate(async ({ BrowserWindow }, { documentUrl, preload }) => {
		const other = new BrowserWindow({ show: false, webPreferences: { preload, sandbox: true, contextIsolation: true, nodeIntegration: false } })
		try {
			await other.loadURL(documentUrl)
			return await other.webContents.executeJavaScript(
				`navigator.mediaDevices.getUserMedia({ audio: true }).then(() => "allowed", error => error.name)`)
		} finally { other.destroy() }
	}, { documentUrl, preload })).toBe("NotAllowedError")
})
