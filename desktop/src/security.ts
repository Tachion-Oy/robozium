import type { BrowserWindow, WebContents } from "electron"

interface PermissionDetails {
	isMainFrame?: boolean
	requestingUrl?: string
	mediaType?: string
}

export function permissionAllowed(
	window: BrowserWindow, webContents: WebContents | null, documentUrl: string, permission: string, details: PermissionDetails,
): boolean {
	if (window.isDestroyed() || webContents !== window.webContents || !details.isMainFrame) return false
	if (details.requestingUrl !== documentUrl) return false
	return permission === "media" && details.mediaType === "audio"
}

export function permissionRequestAllowed(
	window: BrowserWindow, webContents: WebContents, documentUrl: string, permission: string,
	details: PermissionDetails & { mediaTypes?: string[] },
): boolean {
	const mediaTypes = details.mediaTypes
	const mediaType = mediaTypes?.length && mediaTypes.every(type => type === "audio") ? "audio" : "unknown"
	return permissionAllowed(window, webContents, documentUrl, permission, { ...details, mediaType })
}

export function droppedFolderReadAllowed(
	documentUrl: string, webContents: WebContents | null, permission: string, requestingOrigin: string,
	details: { fileAccessType?: string; filePath?: string },
): boolean {
	if (webContents !== null || permission !== "fileSystem" || details.fileAccessType !== "readable" || !details.filePath) return false
	try {
		const requester = new URL(requestingOrigin), document = new URL(documentUrl)
		return requester.protocol === document.protocol && requester.host === document.host
	} catch {
		return false
	}
}
