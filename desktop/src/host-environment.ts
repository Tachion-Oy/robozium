import { appendFileSync } from "node:fs"
import type { CommandOptions, runCommand } from "./host-command.ts"

interface HostEnvironmentOptions {
	uv: string
	source: string
	directory: string
	log: string
	env: NodeJS.ProcessEnv
	signal: AbortSignal
	run: typeof runCommand
}

export function hostProcessEnvironment(directory: string): NodeJS.ProcessEnv {
	return {
		...Object.fromEntries(Object.entries(process.env).filter(([name]) => !/^(ROBOZIUM_|ROBOZ_)/.test(name))),
		UV_PROJECT_ENVIRONMENT: directory,
	}
}

export async function prepareHostEnvironment(options: HostEnvironmentOptions): Promise<void> {
	const command: CommandOptions = {
		cwd: options.source,
		env: options.env,
		signal: options.signal,
		timeout: 600_000,
		log: output => appendFileSync(options.log, output, { mode: 0o600 }),
	}
	try {
		await options.run(options.uv, [
			"sync", "--project", options.source, "--locked", "--only-group", "host", "--no-install-project",
		], command)
	} catch (error) {
		options.signal.throwIfAborted()
		throw new Error(`Could not prepare host services. See ${options.log}.`, { cause: error })
	}
}
