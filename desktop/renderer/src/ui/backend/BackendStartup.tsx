import { useEffect, useState } from "react"
import { useBackendStartup } from "../../backend/useBackendStartup"
import { useBackendReadiness } from "../../backend/useBackendReadiness"
import { useStartupScreen } from "../../backend/useStartupScreen"
import { Toast } from "../feedback/Toast"
import { App } from "../app/App"
import { ToastViewport } from "../feedback/ToastViewport"
import { StartupScreen } from "../startup/StartupScreen"
import { StartupHubFolder } from "./StartupHubFolder"
import "./backend-startup.css"

export interface BackendOperations {
	restartApp: () => Promise<void>
}

export function BackendStartup() {
	const { startup, retryStartup } = useBackendStartup()
	const { status: readiness, retryConnection } = useBackendReadiness(startup.state === "ready" ? startup.client : null)
	const [hasOpenedHud, setHasOpenedHud] = useState(false)
	const status = startup.state !== "ready" ? startup : readiness
	const starting = startup.state !== "ready" ? startup : null
	const screen = useStartupScreen(status.state === "ready", startup.state === "stopping")

	useEffect(() => {
		if (status.state === "ready") setHasOpenedHud(true)
	}, [status.state])

	const backend: BackendOperations = {
		restartApp: () => screen.cover(() => window.robozium.restartApp()),
	}
	const expectedOutage = screen.mode !== null && screen.busy
	const hubFolderFailure = startup.state === "error" && startup.action === "choose-hub-folder"
	const startupFailed = startup.state === "error"
	const failed = status.state === "error" && !expectedOutage && !hubFolderFailure
	const reconnecting = status.state !== "ready" && status.state !== "error" && hasOpenedHud && screen.mode === null
	return <>
		<div className="backend-startup__app" inert={screen.mode !== null}>
			{startup.state === "ready" && (hasOpenedHud || status.state === "ready") && <App
				client={startup.client}
				connected={status.state === "ready"}
				covered={screen.mode !== null}
				operating={screen.busy}
				backend={backend} />}
		</div>
		{screen.mode && <StartupScreen
			key={screen.closing ? "closing" : "startup"}
			mode={screen.mode}
			ready={screen.ready}
			status={screen.closing ? "Stopping runs and the backend…" : status.message}
			label={screen.closing ? "stopping" : starting?.stage === "updating" ? "updating" : "loading"}
			progress={screen.closing ? undefined : starting?.progress}
			onFaded={screen.dismiss} />}
		{hubFolderFailure && !expectedOutage && <StartupHubFolder message={status.message} onRetry={retryStartup} />}
		{failed && <Toast tone="error" title={startupFailed ? "Robozium could not start" : "Backend unavailable"} message={status.message}
			actions={[{ label: "Retry", onClick: startupFailed ? retryStartup : retryConnection }]} />}
		{reconnecting && <Toast tone="warning" title="Backend connection" message={status.message} />}
		{screen.mode === null && readiness.warning && <Toast tone="warning" title="Import warning" message={readiness.warning} />}
		<ToastViewport />
	</>
}
