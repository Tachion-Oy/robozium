import { useEffect, useRef, useState } from "react"
import type { DesktopApiClient } from "../api/client"
import { withDeadline } from "../api/request"
import { useClientLifetime } from "../api/useClientLifetime"
import type { LaunchDraft } from "../app/hud-navigation"
import { resolveCapabilitySelection } from "../capabilities/capabilities"
import { getProjectSelection, listCapabilities, saveProjectSelection } from "../capabilities/capabilities-api"
import { isSecretsLocked, promptAfterRefusal, showSecretsLocked, type SecretsGate } from "../credentials/locked"
import { showErrorToast } from "../feedback/notices"
import { createRun } from "../run/run-api"
import { archiveProject, cancelProject, createProject, deleteProject, renameProject } from "./projects-api"
import { ProjectStatus, type ProjectRow } from "./project-rows"

export type ProjectMutationKind = "cancel" | "delete"

/**
 * A mutation is "requesting" until its request settles, then "settling" until a
 * listing confirms it. A listing never ends a mutation that is still requesting,
 * so a late cancellation cannot reach a run launched in the meantime.
 */
export interface PendingMutation {
	kind: ProjectMutationKind
	phase: "requesting" | "settling"
}

export interface ProjectMutations {
	pending: ReadonlyMap<string, PendingMutation>
	/** Changes whenever a request settles, so a listing can be read again. */
	revision: number
	cancel: (slug: string) => Promise<void>
	remove: (slug: string) => Promise<void>
	/** The project's new slug, or null when the rename failed and was reported. */
	rename: (slug: string, name: string) => Promise<string | null>
	/** False when the change failed and was reported. */
	archive: (slug: string, archived: boolean) => Promise<boolean>
	/** End settling mutations whose outcome this listing shows. */
	settle: (rows: readonly ProjectRow[]) => void
	/** Launch commands outlive the selector; failures remain visible after dismissal. A launch in flight refuses another at once. */
	launch: (draft: LaunchDraft) => Promise<boolean>
	launching: boolean
	/** The existing project being launched; a new project has no row yet. */
	opening: string | null
}

export interface LaunchCallbacks {
	onLaunched: (runId: string, project: string) => void
	onProjectCreated: (name: string, project: string) => void
	/** A launch asks for the password first when the secrets are locked. */
	secrets: SecretsGate
}

const LOCKED_LAUNCH = "Unlock secrets before starting a run."

interface WriteNotice {
	title: string
	message: string
	/** Shown when the backend answers but refuses. */
	refused?: string
	/** Shown when the request itself fails. */
	failed: string
}

function confirmed({ kind }: PendingMutation, status: ProjectStatus | undefined): boolean {
	return kind === "delete" ? status === undefined : status === undefined || status === ProjectStatus.Dormant
}

export function useProjectMutations(
	client: DesktopApiClient,
	{ onLaunched, onProjectCreated, secrets }: LaunchCallbacks,
): ProjectMutations {
	const [pending, setPending] = useState<ReadonlyMap<string, PendingMutation>>(() => new Map())
	const [revision, setRevision] = useState(0)
	const lifetime = useClientLifetime(client)
	const activeLaunch = useRef<AbortController | null>(null)
	const [launching, setLaunching] = useState(false)
	const [opening, setOpening] = useState<string | null>(null)
	useEffect(() => () => {
		setPending(new Map())
		activeLaunch.current?.abort()
		activeLaunch.current = null
		setLaunching(false)
		setOpening(null)
	}, [client])

	const update = (slug: string, mutation: PendingMutation | null) => setPending(current => {
		const next = new Map(current)
		if (mutation) next.set(slug, mutation)
		else next.delete(slug)
		return next
	})

	/** Send one mutation and never repeat it; its settling changes the revision. */
	const send = async (
		slug: string,
		kind: ProjectMutationKind,
		operation: (client: DesktopApiClient, signal: AbortSignal) => Promise<boolean>,
		notice: WriteNotice,
	): Promise<void> => {
		update(slug, { kind, phase: "requesting" })
		const signal = lifetime()
		let accepted = false
		try {
			accepted = await withDeadline(signal, requestSignal => operation(client, requestSignal))
			if (!accepted) showErrorToast({ title: notice.title, message: notice.message, detail: notice.refused })
		} catch {
			if (!signal.aborted) showErrorToast({ title: notice.title, message: notice.message, detail: notice.failed })
		} finally {
			if (!signal.aborted) {
				update(slug, accepted ? { kind, phase: "settling" } : null)
				setRevision(count => count + 1)
			}
		}
	}

	/** Send one write that no row waits on; null when it failed and was reported. */
	const write = async <T,>(title: string, message: string, operation: (signal: AbortSignal) => Promise<T>): Promise<T | null> => {
		const signal = lifetime()
		try {
			return await withDeadline(signal, operation)
		} catch (error) {
			if (!signal.aborted) showErrorToast({ title, message, detail: error instanceof Error ? error.message : null })
			return null
		} finally {
			if (!signal.aborted) setRevision(count => count + 1)
		}
	}

	const launch = async ({ project, name, selection: draftSelection }: LaunchDraft): Promise<boolean> => {
		if (activeLaunch.current) return false
		const controller = new AbortController()
		activeLaunch.current = controller
		setLaunching(true)
		setOpening(project)
		const request = <T,>(operation: (signal: AbortSignal) => Promise<T>) => withDeadline(controller.signal, operation)
		try {
			if (!await secrets.ensureUnlocked()) {
				if (!controller.signal.aborted) showSecretsLocked(LOCKED_LAUNCH)
				return false
			}
			const slug = project ?? await request(signal => createProject(client, name.trim(), signal))
			if (project === null) onProjectCreated(name.trim(), slug)
			const selection = draftSelection ?? await request(async signal => {
				const [catalog, savedSelection] = await Promise.all([
					listCapabilities(client, signal), getProjectSelection(client, slug, signal),
				])
				return resolveCapabilitySelection(catalog, savedSelection)
			})
			await request(signal => saveProjectSelection(client, slug, selection, signal))
			const runId = await request(signal => createRun(client, slug, selection, signal))
			onLaunched(runId, slug)
			return true
		} catch (error) {
			if (controller.signal.aborted) return false
			if (isSecretsLocked(error)) {
				void promptAfterRefusal(secrets, LOCKED_LAUNCH)
				return false
			}
			showErrorToast({
				title: "Launch failed",
				message: error instanceof Error ? error.message : "Unable to launch project. Try again.",
			})
			return false
		} finally {
			if (activeLaunch.current === controller) {
				activeLaunch.current = null
				setLaunching(false)
				setOpening(null)
			}
		}
	}

	return {
		pending,
		revision,
		launch, launching, opening,
		cancel: async slug => {
			await send(slug, "cancel", (client, signal) => cancelProject(client, slug, signal), {
				title: "Cancel failed",
				message: `Could not cancel "${slug}".`,
				refused: "The project is still active. Try again.",
				failed: "The cancel request failed. Try again.",
			})
		},
		remove: slug => send(slug, "delete", async (client, signal) => {
			await deleteProject(client, slug, signal)
			return true
		}, {
			title: "Deletion failed",
			message: `Could not delete "${slug}".`,
			failed: "The project was not deleted. Try again.",
		}),
		rename: (slug, name) => write("Rename failed", `Could not rename "${slug}".`, signal => renameProject(client, slug, name, signal)),
		archive: async (slug, archived) => {
			const message = archived ? `Could not archive "${slug}".` : `Could not unarchive "${slug}".`
			const result = await write("Archive failed", message, signal => archiveProject(client, slug, archived, signal))
			return result !== null
		},
		settle: rows => {
			const status = new Map(rows.map(row => [row.slug, row.status] as const))
			setPending(current => {
				const next = new Map([...current].filter(([slug, mutation]) =>
					mutation.phase === "requesting" || !confirmed(mutation, status.get(slug))))
				return next.size === current.size ? current : next
			})
		},
	}
}
