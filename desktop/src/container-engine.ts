import type { BackendMount } from "./backend-layout.ts"

export interface BackendContainer {
	name: string
	image: string
	labels: Record<string, string>
	mounts: BackendMount[]
	environment: Record<string, string>
	environmentFile: string
	idFile: string
	command: string[]
	port: number
	stopTimeoutSeconds: number
}

export interface ImageBuild {
	image: string
	context: string
	target: string
	buildArguments: Record<string, string>
}

export interface ContainerInspection {
	labels: Record<string, string>
	running: boolean
	mounts: BackendMount[]
}

export interface EngineCall {
	signal: AbortSignal
	timeout?: number
	log?: (text: string) => void
}

export interface ContainerEngine {
	readonly name: string
	prepare(call: EngineCall): Promise<void>
	imageLabel(image: string, label: string, call: EngineCall): Promise<string | undefined>
	build(build: ImageBuild, call: EngineCall): Promise<void>
	list(label: string, value: string, call: EngineCall): Promise<string[]>
	inspect(id: string, call: EngineCall): Promise<ContainerInspection>
	run(container: BackendContainer, call: EngineCall): Promise<void>
	stop(ids: string[], timeoutSeconds: number, call: EngineCall): Promise<void>
	stopRecorded(idFile: string, timeoutSeconds: number): { command: string[]; env: NodeJS.ProcessEnv }
	remove(ids: string[], call: EngineCall): Promise<void>
	logs(id: string, lines: number, call: EngineCall): Promise<string>
}
