import { z } from "zod"
import { type DesktopApiClient } from "../api/client"
import { nonBlank, parsePayload } from "../api/payload"

export type SkillLoading = "automatic" | "on_demand"
export type CapabilitySelection = Record<string, boolean | SkillLoading>
export interface CapabilityView {
	name: string
	kind: "tool" | "skill"
	selectable: boolean
	loading: SkillLoading | null
}

const SkillLoading = z.enum(["automatic", "on_demand"])
const CapabilitySelection: z.ZodType<CapabilitySelection> = z.record(z.string(), z.union([z.boolean(), SkillLoading]))
export const CapabilityView: z.ZodType<CapabilityView> = z.object({
	name: nonBlank,
	kind: z.enum(["tool", "skill"]),
	selectable: z.boolean(),
	loading: SkillLoading.nullable().default(null),
})
const Catalog = z.array(CapabilityView).refine(catalog => new Set(catalog.map(capability => capability.name)).size === catalog.length)
const SavedSelection = CapabilitySelection.nullable()

const parse = <T>(schema: z.ZodType<T>, value: unknown): T =>
	parsePayload(schema, value, "The backend returned an invalid capability response.")

const selectionPath = (project: string) => `/capabilities/${encodeURIComponent(project)}`

export async function listCapabilities(client: DesktopApiClient, signal: AbortSignal): Promise<CapabilityView[]> {
	return parse(Catalog, await client.request("/capabilities", { signal }))
}

export async function getProjectSelection(client: DesktopApiClient, project: string, signal: AbortSignal): Promise<CapabilitySelection | null> {
	return parse(SavedSelection, await client.request(selectionPath(project), { signal }))
}

export async function saveProjectSelection(
	client: DesktopApiClient, project: string, selection: CapabilitySelection, signal: AbortSignal, runId: string | null = null,
): Promise<void> {
	let path = selectionPath(project)
	if (runId !== null) path = `${path}?run_id=${encodeURIComponent(runId)}`
	parse(CapabilitySelection, await client.request(path, { method: "POST", json: selection, signal }))
}
