import { accessSync, constants, mkdirSync, readdirSync, readFileSync, realpathSync, renameSync, statSync, writeFileSync } from "node:fs"
import path from "node:path"
import { isInside, locations } from "./backend-layout.ts"
import type { HubFolderLocation } from "./locations.ts"

export class HubFolderError extends Error {}

export interface HubFolderChoice {
	folder: string
	needsConfirmation: boolean
}

function usableFolder(folder: string, profile: string): string {
	let resolved: string
	try {
		if (!statSync(folder).isDirectory()) throw new HubFolderError(`Hub folder ${folder} is not a folder. Choose another folder.`)
		accessSync(folder, constants.R_OK | constants.W_OK)
		resolved = realpathSync(folder)
	} catch (error) {
		if (error instanceof HubFolderError) throw error
		const code = (error as NodeJS.ErrnoException).code
		throw new HubFolderError(code === "ENOENT"
			? `Hub folder ${folder} is missing. Reconnect it or choose another folder.`
			: `Hub folder ${folder} cannot be read and written. Fix its permissions or choose another folder.`)
	}
	const appData = realpathSync(profile)
	if (isInside(resolved, appData) || isInside(appData, resolved)) {
		throw new HubFolderError(`Hub folder ${folder} overlaps the app's data folder ${appData}. Choose another folder.`)
	}
	return resolved
}

export function resolveHubFolder(location: HubFolderLocation, profile: string): string {
	let recorded: string
	try {
		recorded = readFileSync(location.file, "utf8").trim()
	} catch (error) {
		if ((error as NodeJS.ErrnoException).code !== "ENOENT") {
			throw new HubFolderError(`The hub folder setting ${location.file} cannot be read. Choose the hub folder again.`)
		}
		if (location.earlierFolder && hasEntries(path.join(location.earlierFolder, locations.hubProjects))) {
			throw new HubFolderError(`Projects from an earlier version are in ${location.earlierFolder}, inside the app's data. `
				+ `Move that folder's contents into a hub folder such as ${location.defaultFolder}, then choose it.`)
		}
		mkdirSync(location.defaultFolder, { recursive: true, mode: 0o700 })
		return location.defaultFolder
	}
	if (!path.isAbsolute(recorded)) {
		throw new HubFolderError(`The hub folder setting ${location.file} does not hold an absolute folder. Choose the hub folder again.`)
	}
	return usableFolder(recorded, profile)
}

export function recordedHubFolder(location: HubFolderLocation): string | null {
	try {
		const recorded = readFileSync(location.file, "utf8").trim()
		return path.isAbsolute(recorded) ? recorded : null
	} catch {
		return null
	}
}

function hasEntries(folder: string): boolean {
	try {
		return readdirSync(folder).length > 0
	} catch {
		return false
	}
}

export function checkHubFolderChoice(folder: string, profile: string, temporary: string): HubFolderChoice {
	if (!path.isAbsolute(folder)) throw new HubFolderError("Choose an absolute folder.")
	const resolved = usableFolder(folder, profile)
	if (isInside(resolved, realpathSync(temporary))) {
		throw new HubFolderError(`Hub folder ${folder} is a temporary folder that is cleared on restart. Choose another folder.`)
	}
	const entries = readdirSync(resolved)
	return { folder: resolved, needsConfirmation: entries.length > 0 && !entries.includes(locations.hubProjects) }
}

export function saveHubFolder(location: HubFolderLocation, folder: string): void {
	writeFileSync(`${location.file}.tmp`, folder + "\n", { mode: 0o600 })
	renameSync(`${location.file}.tmp`, location.file)
}
