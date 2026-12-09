import { z } from "zod"
import { type DesktopApiClient } from "../api/client"
import { nonBlank, orNull, parsePayload } from "../api/payload"

export interface RunAttachment {
	id: string
	name: string
	path: string
	kind: "image" | "file"
	uploadId: string | null
}

const RunAttachment: z.ZodType<RunAttachment> = z.object({ id: nonBlank, name: z.string(), path: nonBlank, kind: z.enum(["image", "file"]), upload_id: orNull(z.string()) })
	.transform(({ id, name, path, kind, upload_id: uploadId }) => ({ id, name, path, kind, uploadId }))
const RunAttachments = z.array(RunAttachment)

const parse = <T>(schema: z.ZodType<T>, value: unknown): T =>
	parsePayload(schema, value, "The backend returned an invalid attachment.")

const filesPath = (runId: string) => `/run/${encodeURIComponent(runId)}/files`

export async function listRunAttachments(client: DesktopApiClient, runId: string, signal: AbortSignal): Promise<RunAttachment[]> {
	return parse(RunAttachments, await client.request(filesPath(runId), { signal }))
}

export async function uploadRunAttachment(
	client: DesktopApiClient, runId: string, file: File, uploadId: string, signal: AbortSignal,
): Promise<RunAttachment> {
	const query = new URLSearchParams({ filename: file.name, upload_id: uploadId })
	return parse(RunAttachment, await client.request(`${filesPath(runId)}?${query}`, { method: "POST", bytes: file, signal }))
}

export async function deleteRunAttachments(
	client: DesktopApiClient, runId: string, attachmentId: string | undefined, signal: AbortSignal,
): Promise<void> {
	const suffix = attachmentId === undefined ? "" : `/${encodeURIComponent(attachmentId)}`
	await client.request(`${filesPath(runId)}${suffix}`, { method: "DELETE", signal })
}

export function hubFileUrl(client: DesktopApiClient, path: string): string {
	return client.url(`/files/${path.split("/").map(encodeURIComponent).join("/")}`)
}
