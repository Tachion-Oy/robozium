import { bridgeErrorMessage } from "../feedback/bridge-error"
import { showErrorToast } from "../feedback/notices"

async function report(open: () => Promise<void>, target = "link") {
	try {
		await open()
	} catch (error) {
		showErrorToast({ title: `Could not open ${target}`, message: `The ${target} could not be opened.`, detail: bridgeErrorMessage(error) })
	}
}

export function openExternalLink(url: string): void {
	void report(() => window.robozium.openExternal(url))
}

export function openProjectFolder(project: string): void {
	void report(() => window.robozium.openProjectFolder(project), "project folder")
}

export function openHubFolder(): void {
	void report(() => window.robozium.openHubFolder(), "hub folder")
}

export function showOnboardingFile(): void {
	void report(() => window.robozium.showOnboardingFile(), "onboarding file")
}

export function openHubFile(path: string): void {
	void report(() => window.robozium.openHubFile(path))
}
