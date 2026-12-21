import { expect } from "@playwright/test"
import { json, message, output, prepareRun, snapshot, start, test } from "./run-fixture"

test("saved prose reveals controls and decodes Unicode without creating markup or changing code", async ({ desktop: { page }, backend }) => {
	const content = [
		"Déjà vu — 東京 🙂\u0014\u001a\u001f\0\ufffd",
		String.raw`Escapes: \u2014 \ud83d\ude42 \u0014 \u0000`,
		String.raw`\u003cimg src="https\u003a//example.invalid/x"\u003e \u005bclick\u005d(https\u003a//example.invalid)`,
		String.raw`[unsafe](javascript:alert(1)) <file src="../secret">outside</file>`,
		"`\\u2014 \\u0014`",
		"```text\n\\u2014 \\u0014\n```",
	].join("\n\n")
	prepareRun(backend)
	backend.handlers.set("GET /run/run-one", response =>
		json(response, snapshot({ message_trace: [message(1, content)] })),
	)
	await start(page, backend)
	const panel = output(page)
	await expect(panel).toContainText(String.raw`Déjà vu — 東京 🙂\u0014\u001a\u001f\u0000�`)
	await expect(panel).toContainText(String.raw`Escapes: — 🙂 \u0014 \u0000`)
	await expect(panel).toContainText('<img src="https://example.invalid/x"> [click](https://example.invalid)')
	await expect(panel).toContainText("unsafe outside")
	await expect(panel.locator("a, img")).toHaveCount(0)
	await expect(panel.locator("code")).toHaveText([String.raw`\u2014 \u0014`, String.raw`\u2014 \u0014`])
})
