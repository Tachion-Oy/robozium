export function bridgeErrorMessage(error: unknown): string | null {
	return error instanceof Error ? error.message.replace(/^Error invoking remote method '[^']+': (?:\w*Error: )?/, "") : null
}
