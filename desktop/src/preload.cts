import { contextBridge, ipcRenderer } from "electron"
import type { AppTheme, DesktopBridge } from "./bridge.d.ts"

const theme: AppTheme = process.argv.includes("--robozium-theme=light") ? "light" : "dark"
const bridge: DesktopBridge = {
	theme,
	setTheme: theme => ipcRenderer.invoke("desktop:set-theme", theme),
	getBackendConnection: () => ipcRenderer.invoke("desktop:backend-connection"),
	getBackendStatus: () => ipcRenderer.invoke("desktop:backend-status"),
	getHostServices: () => ipcRenderer.invoke("desktop:host-services"),
	retryBackend: () => ipcRenderer.invoke("desktop:retry-backend"),
	restartApp: () => ipcRenderer.invoke("desktop:relaunch"),
	onClosing: listener => {
		const handler = () => listener()
		ipcRenderer.on("desktop:closing", handler)
		return () => { ipcRenderer.off("desktop:closing", handler) }
	},
	onWindowHidden: listener => {
		const handler = () => listener()
		ipcRenderer.on("desktop:window-hidden", handler)
		return () => { ipcRenderer.off("desktop:window-hidden", handler) }
	},
	getVersion: () => ipcRenderer.invoke("desktop:version"),
	painted: () => ipcRenderer.invoke("desktop:painted"),
	writeClipboardText: text => ipcRenderer.invoke("desktop:write-clipboard-text", text),
	saveChartPng: bytes => ipcRenderer.invoke("desktop:save-chart-png", bytes),
	saveReplyPdf: () => ipcRenderer.invoke("desktop:save-reply-pdf"),
	getMessageLog: () => ipcRenderer.invoke("desktop:message-log"),
	setMessageLog: open => ipcRenderer.invoke("desktop:set-message-log", open),
	getZoom: () => ipcRenderer.invoke("desktop:zoom-state"),
	zoom: direction => ipcRenderer.invoke("desktop:zoom", direction),
	openExternal: url => ipcRenderer.invoke("desktop:open-external", url),
	openHubFile: file => ipcRenderer.invoke("desktop:open-hub-file", file),
	openProjectFolder: project => ipcRenderer.invoke("desktop:open-project-folder", project),
	showOnboardingFile: () => ipcRenderer.invoke("desktop:show-onboarding-file"),
	getHubFolder: () => ipcRenderer.invoke("desktop:hub-folder"),
	chooseHubFolder: () => ipcRenderer.invoke("desktop:choose-hub-folder"),
	useHubFolder: () => ipcRenderer.invoke("desktop:use-hub-folder"),
	openHubFolder: () => ipcRenderer.invoke("desktop:open-hub-folder"),
}
contextBridge.exposeInMainWorld("robozium", bridge)
