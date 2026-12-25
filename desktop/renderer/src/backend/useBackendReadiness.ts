import { useEffect, useState } from "react"
import type { BackendStatus } from "../../../src/bridge"
import type { DesktopApiClient } from "../api/client"
import { withDeadline } from "../api/request"

const READINESS_TIMEOUT_MS = 3000

export function useBackendReadiness(client: DesktopApiClient | null) {
	const [status, setStatus] = useState<BackendStatus & { warning?: string }>({ state: "starting", message: "Connecting to the backend…" })
	const [attempt, setAttempt] = useState(0)

	useEffect(() => {
		if (!client) return
		let active = true
		let pollTimer: ReturnType<typeof setTimeout> | undefined
		let requestController: AbortController | undefined

		const checkReady = async () => {
			const controller = new AbortController()
			requestController = controller
			try {
				const ready = await withDeadline(controller.signal, signal => client.request("/ready", { signal }), READINESS_TIMEOUT_MS)
				if (!ready || typeof ready !== "object" || !("status" in ready) || ready.status !== "ready") {
					throw new Error("Backend is not ready.")
				}
				if (active) {
					const warning = "warning" in ready && typeof ready.warning === "string" ? ready.warning : undefined
					setStatus({ state: "ready", message: "Connected", warning })
					pollTimer = setTimeout(checkReady, 5000)
				}
			} catch {
				if (active) setStatus({ state: "error", message: "Backend connection unavailable. Check the backend and retry." })
			} finally {
				requestController = undefined
			}
		}
		void checkReady()
		return () => {
			active = false
			clearTimeout(pollTimer)
			requestController?.abort()
		}
	}, [client, attempt])

	const retryConnection = () => {
		setStatus({ state: "starting", message: "Reconnecting…" })
		setAttempt(value => value + 1)
	}
	return { status, retryConnection }
}
