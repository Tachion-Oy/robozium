import { expect, type Page } from "@playwright/test"
import type { ServerResponse } from "node:http"
import { test, json, project, prepareRun, snapshot, start, output, view, replyBox, launchButton, runStatus, delta, emit, message } from "./run-fixture"
import type { Backend } from "./selection-fixture"
import { toast, waitForPanelLayout } from "./native"

const waiting = (prompt = "p1", overrides: Record<string, unknown> = {}) =>
	snapshot({ status: "awaiting_user_input", current_prompt_id: prompt, current_prompt: `Question ${prompt}`, ...overrides })
const send = (page: Page) => page.locator(".agent-hud__send")
const earlierHistory = { message_trace: [message(1, "Earlier")] }
const replies = (backend: Backend) => backend.requests.filter(request => request.path.endsWith("/reply"))
const queuedLabel = (page: Page) => page.locator(".agent-hud__panel-label--queued")
const record = (page: Page) => page.locator(".agent-hud__dictate")
const addFiles = (page: Page) => page.locator(".agent-hud__image")
const clear = (page: Page) => page.locator(".agent-hud__clear-reply")
const geometry = (page: Page) => page.evaluate(() =>
	Array.from(document.querySelectorAll(".agent-hud__replyBox, .agent-hud__textarea, .agent-hud__panel-label:not(.agent-hud__panel-label--queued), .agent-hud__actions button"))
		.map(element => {
			const { left, top, width, height } = element.getBoundingClientRect()
			return [left, top, width, height]
		}))

async function selectEarlier(page: Page) {
	await page.getByRole("button", { name: "Previous agent message", exact: true }).click()
	await expect(output(page)).toHaveText("Earlier")
}

test("Enter and Send post one trimmed reply; Shift+Enter and IME composition do not send", async ({ desktop: { page }, backend }) => {
	prepareRun(backend)
	backend.handlers.set("GET /run/run-one", response => json(response, waiting()))
	let pending: ServerResponse | undefined
	backend.handlers.set("POST /run/run-one/reply", (response, body) => {
		expect(body).toEqual({ prompt_id: "p1", content: "First\nSecond" })
		pending = response
	})
	await start(page, backend)
	await expect(output(page)).toHaveText("Question p1")
	const editor = replyBox(page)
	await expect(send(page)).toBeDisabled()
	await editor.fill("  First")
	await editor.press("Shift+Enter")
	await editor.pressSequentially("Second ")
	await editor.dispatchEvent("keydown", { key: "Enter", isComposing: true })
	await expect(send(page)).toBeEnabled()
	expect(pending).toBeUndefined()
	await editor.press("Enter")
	await expect.poll(() => pending).toBeDefined()
	await expect(send(page)).toBeDisabled()
	await editor.press("Enter")
	await send(page).evaluate(button => (button as HTMLButtonElement).click())
	json(pending!, { ok: true })
	await expect(editor).toHaveValue("")
	expect(replies(backend)).toHaveLength(1)
})

test("a wait with an empty prompt keeps the last output, shows its cause as a toast and takes a reply", async ({ desktop: { page }, backend }) => {
	const run = prepareRun(backend)
	const history = [message(1, "Latest output")]
	let current = waiting("p1", { message_trace: history })
	backend.handlers.set("GET /run/run-one", response => json(response, current))
	const sent: unknown[] = []
	backend.handlers.set("POST /run/run-one/reply", (response, body) => {
		sent.push(body)
		current = snapshot({ message_trace: history })
		json(response, { ok: true })
	})
	await start(page, backend)
	await replyBox(page).fill("Go on")
	await send(page).click()
	emit(run.streams[0], delta(2, "Half an ans", 0))
	await expect(output(page)).toHaveText("Half an ans")
	const cause = "The request to openrouter/z-ai/glm-5.3 failed: the provider account does not have enough credit for it."
	emit(run.streams[0], { type: "runtime_event", sequence: 3, payload: { category: "llm", kind: "failed", level: "error", agent_name: "orchestrator", message: cause } })
	current = waiting("p2", { current_prompt: "", message_trace: history })
	await expect(toast(page, "Runtime error")).toContainText(cause)
	await expect(output(page)).toHaveText("Latest output")
	await replyBox(page).fill("retry")
	await replyBox(page).press("Enter")
	await expect.poll(() => sent).toEqual([{ prompt_id: "p1", content: "Go on" }, { prompt_id: "p2", content: "retry" }])
})

test("replying from history shows the agent working and follows live output until manual navigation", async ({ desktop: { page }, backend }) => {
	const run = prepareRun(backend)
	let current = waiting("p1", earlierHistory)
	backend.handlers.set("GET /run/run-one", response => json(response, current))
	backend.handlers.set("POST /run/run-one/reply", response => {
		current = snapshot(earlierHistory)
		json(response, { ok: true })
	})
	await start(page, backend)
	const section = page.locator(".agent-hud__replySection")
	await expect(output(page)).toHaveText("Question p1")
	await expect(section).not.toHaveAttribute("data-streaming")
	await selectEarlier(page)
	await replyBox(page).fill("Go on")
	await send(page).click()
	await expect(replyBox(page)).toHaveValue("")
	await expect(output(page)).toHaveText("Agent is working...")
	await expect(section).toHaveAttribute("data-streaming")
	emit(run.streams[0], delta(2, "Streaming", 0))
	await expect(output(page)).toHaveText("Streaming")
	await expect(section).toHaveAttribute("data-streaming")
	emit(run.streams[0], delta(3, " after reply", 1))
	await expect(output(page)).toHaveText("Streaming after reply")
	emit(run.streams[0], message(4, "Streaming after reply, done", "live"))
	await expect(output(page)).toHaveText("Streaming after reply, done")
	await selectEarlier(page)
})

for (const edited of [false, true]) {
	test(`an acknowledgement clears the draft only if it is unchanged; edited=${edited}`, async ({ desktop: { page }, backend }) => {
		prepareRun(backend)
		backend.handlers.set("GET /run/run-one", response => json(response, waiting()))
		let pending: ServerResponse | undefined
		backend.handlers.set("POST /run/run-one/reply", response => { pending = response })
		await start(page, backend)
		const editor = replyBox(page)
		await editor.fill("Submitted answer")
		await send(page).click()
		await expect.poll(() => pending).toBeDefined()
		if (edited) await editor.fill("Next draft")
		json(pending!, { ok: true })
		await expect(send(page)).toBeEnabled({ enabled: edited })
		await expect(editor).toHaveValue(edited ? "Next draft" : "")
	})
}

test("a queued reply stays on history through a stale prompt and jumps to the next prompt on delivery", async ({ desktop: { page }, backend }) => {
	prepareRun(backend)
	let current = waiting("p1", earlierHistory)
	backend.handlers.set("GET /run/run-one", response => json(response, current))
	backend.handlers.set("POST /run/run-one/reply", response => json(response, { ok: true }))
	await page.clock.install()
	await start(page, backend)
	const editor = replyBox(page)
	await editor.fill("Answer")
	await send(page).click()
	await expect(editor).toHaveValue("")
	await selectEarlier(page)
	await page.clock.fastForward(2001)
	await editor.fill("Too early")
	await send(page).click()
	await expect(send(page)).toHaveText("Edit")
	await expect(output(page)).toHaveText("Earlier")
	expect(replies(backend)).toHaveLength(1)
	current = waiting("p2", earlierHistory)
	let held: ServerResponse | undefined
	backend.handlers.set("POST /run/run-one/reply", response => { held = response })
	await page.clock.fastForward(2001)
	await expect(output(page)).toHaveText("Question p2")
	await expect.poll(() => held).toBeDefined()
	json(held!, { ok: true })
	await expect(editor).toHaveValue("")
	expect(replies(backend)).toHaveLength(2)
})

for (const failure of ["rejection", "refusal", "timeout"] as const) {
	test(`a reply ${failure} keeps the draft, reports it and is never repeated`, async ({ desktop: { page }, backend }) => {
		prepareRun(backend)
		backend.handlers.set("GET /run/run-one", response => json(response, waiting()))
		backend.handlers.set("POST /run/run-one/reply", response => {
			if (failure === "rejection") json(response, { detail: "Prompt already answered" }, 409)
			else if (failure === "refusal") json(response, { ok: false })
		})
		await page.clock.install()
		await start(page, backend)
		const editor = replyBox(page)
		await editor.fill("Keep me")
		await send(page).click()
		if (failure === "timeout") {
			await expect.poll(() => replies(backend)[0]?.body).toEqual({ prompt_id: "p1", content: "Keep me" })
			await page.clock.fastForward(10_001)
		}
		await expect(page.getByRole("alert").filter({ hasText: "Reply failed" }))
			.toContainText("Could not send your reply. Your draft has been kept.")
		await expect(editor).toHaveValue("Keep me")
		await expect(send(page)).toBeEnabled()
		await page.clock.fastForward(30_000)
		expect(replies(backend)).toHaveLength(1)
	})
}

test("opening another run aborts a pending reply, empties the reply box and ignores the late answer", async ({ desktop: { page }, backend }) => {
	const previous = prepareRun(backend)
	backend.handlers.set("GET /projects", response => json(response, [project("existing-project"), project("next-project")]))
	backend.handlers.set("GET /run/run-one", response => json(response, waiting()))
	let pending: ServerResponse | undefined
	let aborted = false
	backend.handlers.set("POST /run/run-one/reply", response => {
		pending = response
		response.on("close", () => { aborted = true })
	})
	await start(page, backend)
	await replyBox(page).fill("Earlier run's reply")
	await send(page).click()
	await expect.poll(() => pending).toBeDefined()
	prepareRun(backend, "next-run", "next-project")
	backend.handlers.set("GET /run/next-run", response => json(response, waiting("p2", { project: "next-project" })))
	await view(page, "Runs Overview")
	await launchButton(page, "next-project").click()
	await expect(output(page)).toHaveText("Question p2")
	await expect(replyBox(page)).toHaveValue("")
	await expect.poll(() => aborted).toBe(true)
	await expect.poll(() => previous.closed).toBe(previous.streams.length)
	await replyBox(page).fill("Next run's reply")
	json(pending!, { ok: true })
	await expect(replyBox(page)).toHaveValue("Next run's reply")
	await expect(send(page)).toBeEnabled()
	await expect(runStatus(page)).toContainText("next-project")
	await expect(page.getByRole("alert")).toHaveCount(0)
	expect(replies(backend)).toHaveLength(1)
})

for (const theme of ["dark", "light"]) {
	test(`Send while the agent works queues the reply, locks it without moving anything and delivers it when the agent asks; ${theme}`, async ({ desktop: { page }, backend }) => {
		prepareRun(backend)
		let current = snapshot()
		backend.handlers.set("GET /run/run-one", response => json(response, current))
		backend.handlers.set("POST /run/run-one/reply", (response, body) => {
			expect(body).toEqual({ prompt_id: "p1", content: "Later" })
			json(response, { ok: true })
		})
		await start(page, backend)
		if (theme === "light") {
			await page.getByRole("button", { name: "Toggle color theme" }).click()
			await expect(page.locator('html[data-theme="light"]:not([data-theme-switching])')).toHaveCount(1)
		}
		const editor = replyBox(page)
		await editor.fill("Later")
		await expect(runStatus(page)).toContainText("Running")
		await waitForPanelLayout(page)
		const resting = await geometry(page)
		await editor.press("Enter")
		await expect(queuedLabel(page)).toHaveText("Queued")
		await expect(send(page)).toHaveText("Edit")
		await waitForPanelLayout(page)
		expect(await geometry(page)).toEqual(resting)
		await expect(editor).not.toBeEditable()
		await editor.press("Enter")
		await expect(queuedLabel(page)).toBeVisible()
		for (const control of [record(page), addFiles(page), clear(page)]) await expect(control).toBeDisabled()
		expect(replies(backend)).toHaveLength(0)
		await view(page, "Runs Overview")
		current = waiting()
		await expect.poll(() => replies(backend).length).toBe(1)
		await view(page, "Current Runs")
		await expect(replyBox(page)).toHaveValue("")
		await expect(replyBox(page)).toBeEditable()
		await expect(queuedLabel(page)).toHaveCount(0)
		await expect(send(page)).toHaveText("Send")
		expect(replies(backend)).toHaveLength(1)
	})
}

test("Edit turns a queued reply back into a draft, which is not sent when the agent asks", async ({ desktop: { page }, backend }) => {
	prepareRun(backend)
	let current = snapshot({ message_trace: [message(1, "Earlier"), message(2, "Latest")] })
	backend.handlers.set("GET /run/run-one", response => json(response, current))
	await start(page, backend)
	await selectEarlier(page)
	const editor = replyBox(page)
	await editor.fill("Not yet")
	await send(page).click()
	await expect(send(page)).toHaveText("Edit")
	await send(page).click()
	await expect(send(page)).toHaveText("Send")
	await expect(output(page)).toHaveText("Earlier")
	await expect(queuedLabel(page)).toHaveCount(0)
	await expect(editor).toBeEditable()
	for (const control of [record(page), addFiles(page), clear(page)]) await expect(control).toBeEnabled()
	current = waiting()
	await expect(runStatus(page)).toContainText("Awaiting input")
	await expect(output(page)).toHaveText("Earlier")
	await page.getByRole("button", { name: "Jump to latest agent message" }).click()
	await expect(output(page)).toHaveText("Question p1")
	await expect(send(page)).toBeEnabled()
	await expect(editor).toHaveValue("Not yet")
	expect(replies(backend)).toHaveLength(0)
})

test("Send with the agent waiting never draws the queued state", async ({ desktop: { page }, backend }) => {
	prepareRun(backend)
	backend.handlers.set("GET /run/run-one", response => json(response, waiting()))
	let pending: ServerResponse | undefined
	backend.handlers.set("POST /run/run-one/reply", response => { pending = response })
	await start(page, backend)
	await replyBox(page).fill("Now")
	const frames = page.evaluate(() => new Promise<boolean[]>(resolve => {
		const queued: boolean[] = []
		const sample = () => {
			queued.push(document.querySelector("[data-queued], .agent-hud__panel-label--queued") !== null ||
				document.querySelector(".agent-hud__send")!.textContent === "Edit")
			if (document.querySelector<HTMLTextAreaElement>(".agent-hud__textarea")!.value === "") resolve(queued)
			else requestAnimationFrame(sample)
		}
		sample()
	}))
	await send(page).click()
	await expect.poll(() => pending).toBeDefined()
	await expect(replyBox(page)).toBeEditable()
	json(pending!, { ok: true })
	const drawn = await frames
	expect(drawn.length).toBeGreaterThan(1)
	expect(drawn).not.toContain(true)
})
