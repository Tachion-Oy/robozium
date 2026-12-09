import { useEffect, useState } from "react"
import type { DesktopApiClient } from "../api/client"
import { withDeadline } from "../api/request"
import { getProjectSelection, listCapabilities, type CapabilitySelection, type CapabilityView } from "./capabilities-api"
import { resolveCapabilitySelection } from "./capabilities"

export interface CapabilitiesState {
	catalog: CapabilityView[] | null
	/** Saved choices reconciled with the catalogue, before the user edits them. */
	initialSelection: CapabilitySelection | null
	error: string | null
	retry: () => void
}

/** A project that changes while the selector is open is the same draft under a new name: its capabilities stay shown while they load again. */
export function useCapabilities(client: DesktopApiClient, project: string | null, active: boolean): CapabilitiesState {
	const [loaded, setLoaded] = useState<{
		catalog: CapabilityView[]
		initialSelection: CapabilitySelection
	} | null>(null)
	const [error, setError] = useState<{ project: string | null; message: string } | null>(null)
	const [attempt, setAttempt] = useState(0)
	useEffect(() => {
		if (!active) return
		const controller = new AbortController()
		const load = async () => {
			try {
				const [catalog, savedSelection] = await withDeadline(controller.signal, signal => Promise.all([
					listCapabilities(client, signal),
					project === null ? null : getProjectSelection(client, project, signal),
				]))
				if (controller.signal.aborted) return
				setError(null)
				setLoaded({ catalog, initialSelection: resolveCapabilitySelection(catalog, savedSelection) })
			} catch (error) {
				if (!controller.signal.aborted) {
					setError({ project, message: error instanceof Error ? error.message : "Could not load capabilities." })
				}
			}
		}
		void load()
		return () => {
			controller.abort()
			setError(null)
		}
	}, [client, active, attempt, project])
	useEffect(() => {
		if (!active) return
		return () => setLoaded(null)
	}, [client, active])
	return {
		catalog: loaded?.catalog ?? null,
		initialSelection: loaded?.initialSelection ?? null,
		error: error?.project === project ? error.message : null,
		retry: () => {
			setError(null)
			setAttempt((value) => value + 1)
		},
	}
}
