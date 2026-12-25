import { appendFileSync, existsSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import net from "node:net"
import path from "node:path"
import { setTimeout as delay } from "node:timers/promises"
import type { BackendStatus, HostServiceStatus } from "./bridge.d.ts"
import { BackendApi } from "./backend-api.ts"
import { loadOrCreateBackendProfile } from "./backend-profile.ts"
import { BuildProgress } from "./build-progress.ts"
import { backendBuildTarget, backendCommand, backendEnvironment, backendStopTimeoutSeconds, isInside, prepareBackendRuntime, resolveBackendLayout, type BackendLayout } from "./backend-layout.ts"
import type { BackendContainer, ContainerEngine, ContainerInspection, EngineCall } from "./container-engine.ts"
import { runAfterExit } from "./host-command.ts"
import { HostServices } from "./host-services.ts"
import { HubFolderError, resolveHubFolder } from "./hub-folder.ts"
import type { HubFolderLocation } from "./locations.ts"

interface BackendOptions {
	profile: string
	source: string
	hubFolder?: HubFolderLocation | null
	mode: "live" | "mock"
	port?: string
	engine: ContainerEngine
	fetch?: typeof fetch
	checkPort?: typeof portAvailable
	hostServices?: HostServices
	startExitGuard?: typeof runAfterExit
	readinessTimeout?: number
	pollInterval?: number
}

const STARTUP_PROGRESS = { built: 0.9, hostServices: 0.93, backend: 0.96 }

class StartupFailure extends Error {}

const LABELS = {
	project: "fi.tachion.robozium.desktop.project",
	installation: "fi.tachion.robozium.desktop.installation",
	port: "fi.tachion.robozium.desktop.port",
	build: "fi.tachion.robozium.desktop.build",
}

interface OwnedContainer {
	id: string
	running: boolean
	current: boolean
}

export function portAvailable(port: number): Promise<boolean> {
	return new Promise((resolve, reject) => {
		const server = net.createServer()
		server.once("error", (error: NodeJS.ErrnoException) => {
			if (error.code === "EADDRINUSE") {
				resolve(false)
			} else {
				reject(error)
			}
		})
		server.listen(port, "127.0.0.1", () => {
			server.close(() => resolve(true))
		})
	})
}

export class BackendController {
	private status: BackendStatus = { state: "starting", message: "Checking the container engine…" }
	private pendingStartup?: Promise<void>
	private pendingShutdown?: Promise<void>
	private startupAbort = new AbortController()
	private closing = false
	private ownershipVerified = false
	private disarmExitGuard?: () => void
	private readonly settings: ReturnType<typeof loadOrCreateBackendProfile>
	private launchedLayout?: BackendLayout
	private buildId = ""
	private readonly engine: ContainerEngine
	private readonly hostServices: HostServices
	private readonly api: BackendApi
	private readonly options: BackendOptions

	constructor(options: BackendOptions) {
		this.options = options
		this.settings = loadOrCreateBackendProfile(options.profile, options.mode, options.port)
		this.engine = options.engine
		this.hostServices = options.hostServices ?? new HostServices()
		this.api = new BackendApi(this.connection().baseUrl, options.fetch)
	}

	snapshot(): BackendStatus {
		return { ...this.status }
	}

	private report(status: BackendStatus): void {
		if (!this.closing) this.status = status
	}

	hostServiceStatus(): HostServiceStatus[] {
		return this.hostServices.status()
	}

	get hubDirectory(): string {
		return this.layout.hub
	}

	private get layout(): BackendLayout {
		if (!this.launchedLayout) throw new Error("The backend has not been launched.")
		return this.launchedLayout
	}

	connection(): { baseUrl: string } {
		return { baseUrl: `http://127.0.0.1:${this.settings.port}` }
	}

	start(): Promise<void> {
		if (this.closing) {
			return Promise.reject(new Error("Robozium is closing."))
		}
		if (this.pendingStartup) {
			return this.pendingStartup
		}
		if (this.status.state === "ready") {
			return Promise.resolve()
		}

		this.startupAbort = new AbortController()
		this.status = { state: "starting", message: `Checking ${this.engine.name}…` }
		this.pendingStartup = this.withStatus(() => this.launch())

		return this.pendingStartup
	}

	close(): Promise<void> {
		if (this.pendingShutdown) {
			return this.pendingShutdown
		}

		this.closing = true
		const runsPossible = this.status.state === "ready"
		this.status = { state: "stopping", message: "Stopping runs and the backend…" }
		this.startupAbort.abort()
		this.pendingShutdown = this.stopBackend(runsPossible)
		return this.pendingShutdown
	}

	private async withStatus(operation: () => Promise<void>): Promise<void> {
		try {
			await operation()
		} catch (error) {
			if (!this.closing) {
				const message = error instanceof Error ? error.message : String(error)
				this.status = error instanceof HubFolderError ? { state: "error", message, action: "choose-hub-folder" } : { state: "error", message }
			}
			throw error
		} finally {
			this.pendingStartup = undefined
		}
	}

	private async launch(): Promise<void> {
		const { runtime } = this.settings
		const hub = this.options.hubFolder ? resolveHubFolder(this.options.hubFolder, path.dirname(runtime)) : undefined
		this.launchedLayout = resolveBackendLayout(runtime, hub)
		prepareBackendRuntime(this.layout)
		await this.engine.prepare(this.call())
		this.buildId = this.readBuildId()

		await this.verifyRuntimeOwnership()
		if (this.disarmExitGuard === undefined) {
			this.disarmExitGuard = this.armExitGuard()
		}
		const built = await this.ensureImage()

		this.report({ state: "starting", message: "Starting host services…", ...built && { progress: STARTUP_PROGRESS.hostServices } })
		await this.hostServices.start(this.layout, this.options.mode, this.options.source, this.startupAbort.signal)
		this.report({ state: "starting", message: "Starting the backend…", ...built && { progress: STARTUP_PROGRESS.backend } })
		const containers = await this.ownedContainers()
		if (!(containers.length === 1 && containers[0].running && containers[0].current)) {
			await this.removeContainers(containers)
			await this.runContainer()
		}
		await this.ownedContainers()
		try {
			await this.waitUntilReady()
		} catch (error) {
			if (!(error instanceof StartupFailure) || this.closing || !existsSync(this.importMarker)) throw error
			this.report({ state: "starting", message: "Restarting without imports for this session…" })
			await this.removeContainers(await this.ownedContainers())
			await this.runContainer(true)
			await this.ownedContainers()
			await this.waitUntilReady()
		}
	}

	private get importMarker(): string {
		return path.join(path.dirname(this.layout.containerLog), "loading-imports")
	}

	private async runContainer(skipImports = false): Promise<void> {
		rmSync(this.importMarker, { force: true })
		const { project, installation, port } = this.settings
		const container: BackendContainer = {
			name: `${project}-api`,
			image: `${project}-api`,
			labels: { [LABELS.project]: project, [LABELS.installation]: installation, [LABELS.port]: String(port), [LABELS.build]: this.buildId },
			mounts: this.layout.mounts,
			environment: { ...backendEnvironment(this.options.mode, port), ROBOZIUM_SKIP_IMPORTS: skipImports ? "1" : "0" },
			environmentFile: this.layout.containerEnvironment,
			idFile: this.layout.containerId,
			command: backendCommand(this.options.mode, port),
			port,
			stopTimeoutSeconds: backendStopTimeoutSeconds,
		}
		await this.engine.run(container, this.call({ timeout: 120_000, log: this.log }))
	}

	private armExitGuard(): () => void {
		let startGuard = runAfterExit
		if (this.options.startExitGuard !== undefined) {
			startGuard = this.options.startExitGuard
		}

		const stopContainer = this.engine.stopRecorded(this.layout.containerId, backendStopTimeoutSeconds)
		const stopServices = this.hostServices.stopRecorded(this.layout, this.options.mode)

		const commands = [stopContainer.command]
		for (const stopService of stopServices) {
			commands.push(stopService)
		}

		const disarm = startGuard(commands, stopContainer.env)
		return disarm
	}

	private async removeContainers(containers: OwnedContainer[]): Promise<void> {
		if (containers.length === 0) return
		const running = containers.filter(container => container.running).map(container => container.id)
		if (running.length > 0) await this.engine.stop(running, backendStopTimeoutSeconds, this.call({ timeout: 60_000 }))
		await this.engine.remove(containers.map(container => container.id), this.call())
	}

	private readBuildId(): string {
		let buildId: string
		try {
			const manifestPath = path.join(this.options.source, "build-id.json")
			buildId = JSON.parse(readFileSync(manifestPath, "utf8")).id
		} catch {
			throw new Error("Backend files are missing. Rebuild or reinstall Robozium.")
		}

		if (!/^[a-f0-9]{64}$/.test(buildId)) {
			throw new Error("Invalid backend build identifier. Restage the backend files.")
		}
		return buildId
	}

	private async verifyRuntimeOwnership(): Promise<void> {
		const containers = await this.ownedContainers()
		const portIsAvailable = await (this.options.checkPort ?? portAvailable)(this.settings.port)
		const ownedBackendIsRunning = containers.some(container => container.running)

		if (!portIsAvailable && !ownedBackendIsRunning) {
			throw new Error(
				`API port ${this.settings.port} is already in use. ` +
				"Close the other application or choose a different desktop API port.",
			)
		}
		this.ownershipVerified = true
	}

	private async ownedContainers(overrides: Partial<EngineCall> = {}): Promise<OwnedContainer[]> {
		const ids = await this.engine.list(LABELS.project, this.settings.project, this.call(overrides))
		const containers: OwnedContainer[] = []

		for (const id of ids) {
			const container = await this.engine.inspect(id, this.call(overrides))
			containers.push({ id, running: container.running, current: this.validateOwnership(container) })
		}
		return containers
	}

	private validateOwnership(container: ContainerInspection): boolean {
		const { project, installation, port } = this.settings
		const expectedLabels = {
			[LABELS.project]: project,
			[LABELS.installation]: installation,
			[LABELS.port]: String(port),
		}
		const labelsMatch = Object.entries(expectedLabels).every(([label, expected]) => {
			return container.labels?.[label] === expected
		})
		const mountsMatch = this.layout.mounts.every(expected => {
			const anyHubSource = isInside(expected.source, this.layout.hub)
			return container.mounts.some(mount => {
				return mount.destination === expected.destination
					&& (anyHubSource || mount.source === expected.source)
					&& mount.writable === expected.writable
			})
		})

		if (!labelsMatch || !mountsMatch) {
			throw new Error("Container ownership or mounts do not match this desktop installation. No containers were changed.")
		}
		return container.labels[LABELS.build] === this.buildId
			&& this.layout.mounts.every(expected => container.mounts.some(mount => mount.destination === expected.destination && mount.source === expected.source))
	}

	private async ensureImage(): Promise<boolean> {
		const image = `${this.settings.project}-api`
		const cachedBuildId = await this.engine.imageLabel(image, LABELS.build, this.call())
		if (cachedBuildId === this.buildId) {
			return false
		}
		const updating = cachedBuildId !== undefined

		let dockerfile = ""
		try {
			dockerfile = readFileSync(path.join(this.options.source, "Dockerfile"), "utf8")
		} catch {}
		const progress = new BuildProgress(dockerfile, updating)
		const building = (fraction: number): BackendStatus => ({
			state: "starting",
			...updating
				? { message: "Updating the backend…", stage: "updating" as const }
				: { message: "Building the backend. The first launch requires internet and can take several minutes…" },
			progress: STARTUP_PROGRESS.built * fraction,
		})
		this.report(building(0))
		await this.engine.build({
			image,
			context: this.options.source,
			target: backendBuildTarget,
			buildArguments: { ROBOZIUM_DESKTOP_BUILD_ID: this.buildId },
		}, this.call({
			timeout: 1800_000,
			log: output => {
				this.log(output)
				this.report(building(progress.push(output)))
			},
		}))
		return true
	}

	private async waitUntilReady(): Promise<void> {
		const deadline = Date.now() + (this.options.readinessTimeout ?? 180_000)

		while (Date.now() < deadline) {
			this.startupAbort.signal.throwIfAborted()
			if (await this.api.ready(this.startupAbort.signal)) {
				this.startupAbort.signal.throwIfAborted()
				this.report({ state: "ready", message: "Backend ready" })
				return
			}
			await this.failIfStopped()

			await delay(this.options.pollInterval ?? 500, undefined, { signal: this.startupAbort.signal })
		}
		if (existsSync(this.importMarker)) await this.startupLogs((await this.ownedContainers())[0])
		throw new StartupFailure(`Backend readiness timed out. Check ${this.layout.containerLog} and retry.`)
	}

	private async startupLogs(container?: OwnedContainer): Promise<string> {
		if (!container) return ""
		let output = ""
		try {
			output = await this.engine.logs(container.id, 80, this.call({ timeout: 5000 }))
			if (output && existsSync(this.importMarker)) {
				const file = path.join(path.dirname(this.layout.containerLog), "import-failure.log")
				rmSync(file, { force: true })
				writeFileSync(file, output, { flag: "wx", mode: 0o600 })
			}
		} catch {
			// A diagnostic failure must not block recovery.
			this.startupAbort.signal.throwIfAborted()
		}
		return output
	}

	private async failIfStopped(): Promise<void> {
		const containers = await this.ownedContainers()
		if (containers.length === 0 || containers.some(container => container.running)) return
		const output = await this.startupLogs(containers[0])
		// Arbitrary exception messages may contain credentials. Keep only known diagnostics or the exception type.
		const reason = output.split("\n").reverse().map(line => line.trim().match(
			/^(?:ValueError: Unexpected folders in sandbox root \/hub: [\w .,-]+$|AttributeError: '[\w.]+' object has no attribute '\w+'$|[\w.]*(?:Error|Exception)\b)/,
		)?.[0]).find(Boolean)
		throw new StartupFailure(`The backend stopped during startup${reason ? `: ${reason}` : ""}. Check podman logs ${containers[0].id.slice(0, 12)} and retry.`)
	}

	private async stopBackend(runsPossible: boolean): Promise<void> {
		try {
			await this.pendingStartup
		} catch {}
		try {
			if (!this.ownershipVerified) {
				return
			}

			const cleanup = () => ({ signal: AbortSignal.timeout(45_000), timeout: 45_000 })
			const containers = await this.ownedContainers(cleanup())
			if (runsPossible) await this.stopRuns(containers)
			if (containers.length > 0) {
				const ids = containers.map(container => container.id)
				await this.engine.stop(ids, backendStopTimeoutSeconds, this.call(cleanup()))
			}
		} finally {
			await this.hostServices.stop()
		}
		this.disarmExitGuard?.()
		this.disarmExitGuard = undefined
	}

	private async stopRuns(containers: OwnedContainer[]): Promise<void> {
		if (!containers.some(container => container.running)) return
		const signal = AbortSignal.timeout(20_000)
		const failed = (error: unknown) => this.log(`Runs were not cancelled before the backend stopped: ${error instanceof Error ? error.message : String(error)}\n`)
		try {
			const cancels = await Promise.allSettled((await this.api.activeProjects(signal)).map(slug => this.api.cancelProject(slug, signal)))
			for (const cancel of cancels) if (cancel.status === "rejected") failed(cancel.reason)
			while ((await this.api.activeProjects(signal)).length > 0) await delay(this.options.pollInterval ?? 250, undefined, { signal })
		} catch (error) {
			failed(error)
		}
	}

	private call(overrides: Partial<EngineCall> = {}): EngineCall {
		return { signal: this.startupAbort.signal, ...overrides }
	}

	private readonly log = (output: string) => {
		appendFileSync(this.layout.containerLog, output, { mode: 0o600 })
	}
}
