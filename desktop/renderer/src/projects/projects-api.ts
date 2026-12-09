import { z } from "zod"
import { type DesktopApiClient } from "../api/client"
import { nonBlank, orNull, parsePayload } from "../api/payload"
import { ProjectStatus, type ProjectRow } from "./project-rows"

const ProjectSummaryStatus = z.enum([
	ProjectStatus.Running, ProjectStatus.AwaitingUserInput, ProjectStatus.Cancelling, ProjectStatus.Syncing, ProjectStatus.Dormant, ProjectStatus.Archived,
])

const Created = z.object({ slug: nonBlank })
const Projects: z.ZodType<ProjectRow[]> = z.array(Created.extend({
	status: ProjectSummaryStatus,
	run_id: orNull(nonBlank),
	created_at: orNull(z.number()),
}).transform(({ slug, status, run_id: runId, created_at: createdAt }) => ({ slug, status, runId, createdAt })))
	.refine(projects => new Set(projects.map(project => project.slug)).size === projects.length)
const Acknowledgement = z.object({ ok: z.boolean() })
const Confirmed = z.object({ ok: z.literal(true) })

const parse = <T>(schema: z.ZodType<T>, value: unknown): T =>
	parsePayload(schema, value, "The backend returned an invalid selection response.")

export async function listProjects(client: DesktopApiClient, signal: AbortSignal): Promise<ProjectRow[]> {
	return parse(Projects, await client.request("/projects", { signal }))
}

/** Creation answers with the backend-chosen slug only. */
export async function createProject(client: DesktopApiClient, name: string, signal: AbortSignal): Promise<string> {
	return parse(Created, await client.request("/projects", { method: "POST", json: { name }, signal })).slug
}

const projectPath = (slug: string) => `/projects/${encodeURIComponent(slug)}`

/** False means the backend refused because the project has nothing to cancel. */
export async function cancelProject(client: DesktopApiClient, slug: string, signal: AbortSignal): Promise<boolean> {
	return parse(Acknowledgement, await client.request(`${projectPath(slug)}/cancel`, { method: "POST", signal })).ok
}

/** Renaming answers with the backend-chosen slug of the new name. */
export async function renameProject(client: DesktopApiClient, slug: string, name: string, signal: AbortSignal): Promise<string> {
	return parse(Created, await client.request(`${projectPath(slug)}/rename`, { method: "POST", json: { name }, signal })).slug
}

export async function archiveProject(client: DesktopApiClient, slug: string, archived: boolean, signal: AbortSignal): Promise<void> {
	parse(Confirmed, await client.request(`${projectPath(slug)}/archive`, { method: "POST", json: { archived }, signal }))
}

export async function deleteProject(client: DesktopApiClient, slug: string, signal: AbortSignal): Promise<void> {
	parse(Confirmed, await client.request(projectPath(slug), { method: "DELETE", signal }))
}
