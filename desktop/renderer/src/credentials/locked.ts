import { ApiError } from "../api/client"
import { showErrorToast } from "../feedback/notices"
import type { CredentialsState } from "./useCredentials"

export type SecretsGate = Pick<CredentialsState, "ensureUnlocked" | "prompt" | "refresh">

export function isSecretsLocked(error: unknown): boolean {
	return error instanceof ApiError && error.status === 423
}

export function showSecretsLocked(message: string): void {
	showErrorToast({ title: "Secrets locked", message })
}

export async function promptAfterRefusal(secrets: SecretsGate, message: string): Promise<void> {
	secrets.refresh()
	if (!await secrets.prompt()) showSecretsLocked(message)
}
