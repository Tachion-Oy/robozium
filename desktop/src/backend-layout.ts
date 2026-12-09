import { existsSync, mkdirSync } from "node:fs"
import path from "node:path"
import definition from "./backend-layout.json" with { type: "json" }
import { endpointType } from "./host-endpoints.ts"

export const locations = definition.desktop.locations

export function isInside(child: string, parent: string): boolean {
	const relative = path.relative(parent, child)
	return relative === "" || (!relative.startsWith("..") && !path.isAbsolute(relative))
}

export function backendEnvironment(mode: "live" | "mock", port: number): Record<string, string> {
	return { ...definition.backend.environment, ROBOZIUM_MODE: mode, ROBOZIUM_DESKTOP_API_PORT: String(port) }
}

export function backendCommand(mode: "live" | "mock", port: number): string[] {
	return definition.backend.command.map(part => part.replace("{mode}", mode).replace("{port}", String(port)))
}

export const backendStopTimeoutSeconds = definition.backend.stopTimeoutSeconds
export const backendBuildTarget = definition.backend.buildTarget

export interface HostServiceLayout {
	name: string
	platforms: string[]
	modes: string[]
	endpoint: { type: string; address: string }
	log: string
	pidFile: string
	executable: string
	arguments: string[]
}

export interface BackendMount {
	source: string
	destination: string
	writable: boolean
}

export interface BackendLayout {
	runtime: string
	hub: string
	mounts: BackendMount[]
	directories: string[]
	containerLog: string
	containerEnvironment: string
	containerId: string
	hostEnvironment: { directory: string; log: string }
	hostServices: HostServiceLayout[]
}

export function resolveBackendLayout(runtime: string, hub = path.join(runtime, locations.isolatedHub)): BackendLayout {
	if (!path.isAbsolute(runtime)) {
		throw new Error("Select an absolute desktop runtime directory.")
	}
	if (!path.isAbsolute(hub)) {
		throw new Error("Select an absolute hub folder.")
	}
	const roots = { runtime, hub }
	const resolve = (location: { root: string; path: string }): string => {
		if (location.root !== "runtime" && location.root !== "hub") {
			throw new Error("Desktop backend files must lie in the configured runtime or hub folder.")
		}
		const resolved = path.join(roots[location.root], location.path)
		if (!isInside(resolved, roots[location.root])) {
			throw new Error("Desktop backend files must lie in the configured runtime or hub folder.")
		}
		return resolved
	}
	const mounts = definition.backend.mounts.map((mount): BackendMount => ({
		source: resolve(mount),
		destination: mount.target,
		writable: !mount.readOnly,
	}))

	const mountSource = (destination: string): string => {
		const mount = mounts.find(mount => mount.destination === destination)
		if (!mount) {
			throw new Error(`Desktop layout references an unknown mount: ${destination}`)
		}
		return mount.source
	}

	const hostPath = (containerPath: string): string => {
		const mount = mounts
			.filter(mount => !path.posix.relative(mount.destination, containerPath).startsWith(".."))
			.sort((left, right) => right.destination.length - left.destination.length)[0]
		if (!mount) {
			throw new Error(`Desktop layout references a path outside every mount: ${containerPath}`)
		}
		return path.join(mount.source, path.posix.relative(mount.destination, containerPath))
	}

	const desktop = definition.desktop
	const containerEnvironment: Record<string, string> = definition.backend.environment
	const hostServices = Object.entries(desktop.hostServices.services).map(([name, service]): HostServiceLayout => {
		let address: string
		try {
			address = endpointType(service.endpoint.type).resolve(service.endpoint, { hostPath, containerEnvironment })
		} catch (error) {
			throw new Error(`Host service ${name}: ${error instanceof Error ? error.message : String(error)}`, { cause: error })
		}
		const endpoint = { type: service.endpoint.type, address }
		return {
			name,
			platforms: service.platforms,
			modes: service.modes,
			endpoint,
			log: path.join(mountSource(service.log.mount), service.log.filename),
			pidFile: path.join(runtime, desktop.hostServices.processes, `${name}.pid`),
			executable: path.join(runtime, desktop.hostServices.environment, service.executable),
			arguments: service.arguments.map(argument => {
				if (typeof argument === "string") return argument
				return "hostPath" in argument && argument.hostPath ? hostPath(argument.hostPath) : endpoint.address
			}),
		}
	})
	const directories = new Set(mounts.map(mount => mount.source))
	directories.add(path.dirname(path.join(runtime, desktop.containerEnvironment)))
	directories.add(path.join(runtime, desktop.hostServices.processes))

	return {
		runtime,
		hub: mountSource("/hub"),
		mounts,
		directories: [...directories],
		containerLog: path.join(mountSource(desktop.containerLog.mount), desktop.containerLog.filename),
		containerEnvironment: path.join(runtime, desktop.containerEnvironment),
		containerId: path.join(runtime, desktop.containerId),
		hostEnvironment: {
			directory: path.join(runtime, desktop.hostServices.environment),
			log: path.join(mountSource(desktop.hostServices.environmentLog.mount), desktop.hostServices.environmentLog.filename),
		},
		hostServices,
	}
}

export function prepareBackendRuntime(layout: BackendLayout): void {
	if (!isInside(layout.hub, layout.runtime) && !existsSync(layout.hub)) {
		throw new Error(`Hub folder ${layout.hub} is missing.`)
	}
	for (const directory of layout.directories) {
		mkdirSync(directory, { recursive: true, mode: 0o700 })
	}
}
