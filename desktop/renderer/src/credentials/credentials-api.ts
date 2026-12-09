import { z } from "zod"
import { type DesktopApiClient } from "../api/client"
import { parsePayload } from "../api/payload"

export interface CredentialStatus {
	available: boolean
	locked: boolean
	setupRequired: boolean
	restartRequired: boolean
}

const CredentialStatus: z.ZodType<CredentialStatus> = z.object({
	available: z.boolean(), locked: z.boolean(), setup_required: z.boolean(), restart_required: z.boolean(),
}).transform(({ available, locked, setup_required: setupRequired, restart_required: restartRequired }) =>
	({ available, locked, setupRequired, restartRequired }))

const parseCredentialStatus = (value: unknown): CredentialStatus =>
	parsePayload(CredentialStatus, value, "The backend returned an invalid secrets status.")

export async function getCredentialStatus(client: DesktopApiClient, signal: AbortSignal): Promise<CredentialStatus> {
	return parseCredentialStatus(await client.request("/credentials", { signal }))
}

export async function unlockCredentials(client: DesktopApiClient, password: string, signal: AbortSignal): Promise<CredentialStatus> {
	return parseCredentialStatus(await client.request("/credentials/unlock", { method: "POST", json: { password }, signal }))
}

export async function clearCredentials(client: DesktopApiClient, signal: AbortSignal): Promise<CredentialStatus> {
	return parseCredentialStatus(await client.request("/credentials/clear", { method: "POST", signal }))
}
