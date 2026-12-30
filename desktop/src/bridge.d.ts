export interface BackendStatus {
	state: "starting" | "ready" | "error" | "stopping"
	message: string
	action?: "choose-hub-folder"
	stage?: "updating"
	progress?: number
}

export interface HostServiceStatus {
	name: string
	state: "starting" | "running" | "failed" | "unsupported"
	message: string
	endpoint: string
	log: string
}

export interface HubFolderStatus {
	current: string | null
	selected: string | null
	choosable: boolean
}

export type HubFolderPick = { folder: string; needsConfirmation: boolean } | null

export type AppTheme = "dark" | "light"

export type ZoomState = { factor: number; canZoomIn: boolean; canZoomOut: boolean }

export interface DesktopBridge {
	readonly theme: AppTheme
	setTheme(theme: AppTheme): Promise<void>
	getBackendConnection(): Promise<{ baseUrl: string }>
	getBackendStatus(): Promise<BackendStatus>
	getHostServices(): Promise<HostServiceStatus[]>
	retryBackend(): Promise<void>
	restartApp(): Promise<void>
	onClosing(listener: () => void): () => void
	onWindowHidden(listener: () => void): () => void
	getVersion(): Promise<string>
	painted(): Promise<void>
	writeClipboardText(text: string): Promise<void>
	saveChartPng(bytes: Uint8Array): Promise<void>
	saveReplyPdf(): Promise<void>
	getMessageLog(): Promise<{ open: boolean }>
	setMessageLog(open: boolean): Promise<{ open: boolean }>
	getZoom(): Promise<ZoomState>
	zoom(direction: 1 | -1): Promise<ZoomState>
	openExternal(url: string): Promise<void>
	openHubFile(file: string): Promise<void>
	openProjectFolder(project: string): Promise<void>
	showOnboardingFile(): Promise<void>
	getHubFolder(): Promise<HubFolderStatus>
	chooseHubFolder(): Promise<HubFolderPick>
	useHubFolder(): Promise<HubFolderStatus>
	openHubFolder(): Promise<void>
}

declare global {
	interface Window {
		robozium: DesktopBridge
	}
}
