import { existsSync, readFileSync, renameSync, writeFileSync } from "node:fs"
import path from "node:path"
import { locations } from "./backend-layout.ts"
import type { AppTheme } from "./bridge.d.ts"

export const themeBackground: Readonly<Record<AppTheme, string>> = { dark: "#07080a", light: "#fffdf6" }

export interface DesktopSettings {
	theme: AppTheme
}

export function isAppTheme(value: unknown): value is AppTheme {
	return value === "dark" || value === "light"
}

function settingsFile(profile: string): string {
	return path.join(profile, locations.settings)
}

export function readSettings(profile: string): DesktopSettings {
	let saved: Record<string, unknown> = {}
	try {
		const value: unknown = JSON.parse(readFileSync(settingsFile(profile), "utf8"))
		if (typeof value === "object" && value !== null && !Array.isArray(value)) saved = value as Record<string, unknown>
	} catch {}
	return {
		theme: isAppTheme(saved.theme) ? saved.theme : "dark",
	}
}

export function saveSettings(profile: string, changes: Partial<DesktopSettings>): void {
	const file = settingsFile(profile)
	const settings: unknown = existsSync(file) ? JSON.parse(readFileSync(file, "utf8")) : {}
	if (typeof settings !== "object" || settings === null || Array.isArray(settings)) {
		throw new Error("settings.json does not contain an object.")
	}
	writeFileSync(`${file}.tmp`, `${JSON.stringify({ ...settings, ...changes }, null, 2)}\n`, { mode: 0o600 })
	renameSync(`${file}.tmp`, file)
}
