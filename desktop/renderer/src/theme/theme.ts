import type { AppTheme } from "../../../src/bridge"
import { showNotificationToast } from "../feedback/notices"

export type { AppTheme }

export function applyTheme(theme: AppTheme): void {
	document.documentElement.dataset.theme = theme
	document.documentElement.style.colorScheme = theme
}

let switching: ViewTransition | null = null

export async function toggleTheme(): Promise<void> {
	const theme: AppTheme = document.documentElement.dataset.theme === "light" ? "dark" : "light"
	if (matchMedia("(prefers-reduced-motion: reduce)").matches) applyTheme(theme)
	else {
		const root = document.documentElement
		const transition = document.startViewTransition(() => applyTheme(theme))
		switching = transition
		root.dataset.themeSwitching = ""
		try {
			await transition.ready
		} catch {}
		try {
			await transition.finished
		} finally {
			if (switching === transition) delete root.dataset.themeSwitching
		}
	}
	try {
		await window.robozium.setTheme(theme)
	} catch {
		showNotificationToast({ tone: "warning", title: "Theme not saved", message: "The theme applies until Robozium closes." })
	}
}
