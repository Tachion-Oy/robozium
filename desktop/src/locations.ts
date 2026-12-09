import path from "node:path"
import { locations } from "./backend-layout.ts"

interface LocationInputs {
	packaged: boolean
	appDirectory: string
	resourcesPath: string
	userData: string
	home: string
	mode: "live" | "mock"
	profileOverride?: string
}

export interface HubFolderLocation {
	file: string
	defaultFolder: string
	earlierFolder: string | null
}

export interface DesktopLocations {
	profile: string
	source: string
	preload: string
	renderer: string
	onboarding: string
	hubFolder: HubFolderLocation | null
}

export function expandHome(location: string, home: string): string {
	return location.startsWith("~/") ? path.join(home, location.slice(2)) : location
}

export function desktopLocations(inputs: LocationInputs): DesktopLocations {
	const { packaged, appDirectory, resourcesPath, userData, home, mode, profileOverride } = inputs
	const profile = path.resolve(profileOverride ?? (packaged ? userData : path.join(appDirectory, locations.checkoutProfile)))
	const backend = packaged ? path.join(resourcesPath, locations.installedBackend) : path.join(appDirectory, locations.checkoutBackend)
	const installed = packaged && profileOverride === undefined
	const runtimeHub = path.join(profile, mode, locations.isolatedHub)
	return {
		profile,
		source: path.join(backend, packaged ? locations.installedSource : locations.checkoutSource),
		preload: path.join(appDirectory, locations.preload),
		renderer: path.join(appDirectory, locations.renderer),
		onboarding: packaged ? path.join(resourcesPath, locations.installedOnboarding) : path.join(appDirectory, locations.checkoutOnboarding),
		hubFolder: mode === "live"
			? {
				file: path.join(profile, locations.hubFolder),
				defaultFolder: installed ? expandHome(locations.defaultHub, home) : runtimeHub,
				earlierFolder: installed ? runtimeHub : null,
			}
			: null,
	}
}
