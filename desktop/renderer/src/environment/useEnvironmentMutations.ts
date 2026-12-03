// This app's writes to the saved settings, one at a time. The draft reads and
// edits them; App passes each write's outcome to it. Requests use the desktop
// client under its lifetime and deadlines, and an import has a longer deadline than
// other requests. The backend owns whether a restart is required.
import { useEffect, useRef, useState } from "react"
import { ApiError, type DesktopApiClient } from "../api/client"
import { withDeadline } from "../api/request"
import { useClientLifetime } from "../api/useClientLifetime"
import { showErrorToast, showNotificationToast } from "../feedback/notices"
import {
	getEnvironment, importEnvironment, IMPORT_TIMEOUT_MS, removeEnvironmentImport, replaceEnvironmentFile, resetEnvironment, saveEnvironment,
	type EnvironmentEntry, type EnvironmentImportResult, type EnvironmentView,
} from "./environment-api"

type Operation = "save" | "import" | "remove" | "file" | "reset"

/** Read synchronously by the draft's polling, so no read started before a write is applied after it. */
export interface EnvironmentWrites {
	pending: boolean
	isWriting: () => boolean
	/** Changes when a write starts. */
	version: () => number
}

export interface EnvironmentOutcomes {
	/** A save or key file replaced the saved settings; `next` is read after it. */
	onReplaced: (next: EnvironmentView) => void
	onImported: (result: EnvironmentImportResult) => void
	onRemoved: (name: string) => void
	onReset: () => void
	/** A write applied, but reading the settings after it failed; they are read again from scratch. */
	onUnread: () => void
	/** After every write, even a failed one: it may have loaded keys or required a restart, which the backend status reports. */
	onSettled: () => void
}

export interface EnvironmentMutations extends EnvironmentWrites {
	saving: boolean
	save: (password: string, entries: EnvironmentEntry[], revision: string) => Promise<boolean>
	importPackage: (files: File[]) => Promise<boolean>
	/** Deletes an imported package's copy; its capabilities stay loaded until restart. */
	removeImport: (name: string) => Promise<boolean>
	/** Resolves to an error to show beside the key file, or null once it is in use. */
	replaceFile: (file: File, password: string, revision: string) => Promise<string | null>
	reset: () => Promise<boolean>
}

/** During first-start setup (`setupRequired`) a save loads the keys at once, as an adopted key file does. */
export function useEnvironmentMutations(
	client: DesktopApiClient, setupRequired: boolean, restartRequired: boolean, outcomes: EnvironmentOutcomes,
): EnvironmentMutations {
	const [operation, setOperation] = useState<Operation | null>(null)
	const lifetime = useClientLifetime(client)
	const writing = useRef(false)
	const version = useRef(0)
	// A new client discards the previous client's write with its lifetime.
	useEffect(() => () => {
		setOperation(null)
		writing.current = false
	}, [client])

	/** Runs one write at a time; an aborted write returns `ignored` without reporting. */
	const run = async <T,>(
		kind: Operation,
		ignored: T,
		write: (client: DesktopApiClient, signal: AbortSignal) => Promise<T>,
		failed: (cause: unknown) => T,
	): Promise<T> => {
		if (writing.current) return ignored
		writing.current = true
		version.current++
		setOperation(kind)
		const signal = lifetime()
		try {
			return await write(client, signal)
		} catch (cause) {
			return signal.aborted ? ignored : failed(cause)
		} finally {
			if (!signal.aborted) {
				writing.current = false
				setOperation(null)
				outcomes.onSettled()
			}
		}
	}
	const failure = (title: string, fallback: string) => (cause: unknown) => {
		showErrorToast({ title, message: cause instanceof Error ? cause.message : fallback })
		return false
	}
	const read = (client: DesktopApiClient, signal: AbortSignal) => withDeadline(signal, requestSignal => getEnvironment(client, requestSignal))
	/** After a write the backend accepted: a failed read must not report the write as failed. */
	const readBack = async (client: DesktopApiClient, signal: AbortSignal) => {
		try {
			outcomes.onReplaced(await read(client, signal))
		} catch {
			if (!signal.aborted) outcomes.onUnread()
		}
	}

	const save = (password: string, entries: EnvironmentEntry[], revision: string) => run("save", false, async (client, signal) => {
		// Sent once; a conflict or failure keeps the edits for the user to retry.
		await withDeadline(signal, requestSignal => saveEnvironment(client, {
			revision,
			entries: entries.map(({ name, value, secret }) => ({ name, value, secret })),
			password: password || null,
		}, requestSignal))
		await readBack(client, signal)
		if (signal.aborted) return false
		if (setupRequired) {
			showNotificationToast({
				tone: "success", title: "API keys saved",
				message: restartRequired
					? "Robozium is ready. Restart the app to use your imports."
					: "Robozium is ready. Start your first run with New Project.",
			})
			return true
		}
		showNotificationToast({
			tone: "success", title: "Settings saved",
			// A pending restart comes from an import, a key file or a reset; those are not in use yet.
			message: restartRequired ? "Restart the app to apply all your changes." : "Your changes are in use.",
		})
		return true
	}, failure("Could not save settings", "Could not save settings"))

	const importPackage = (files: File[]) => run("import", false, async (client, signal) => {
		const result = await withDeadline(signal, requestSignal => importEnvironment(client, files, requestSignal), IMPORT_TIMEOUT_MS)
		if (signal.aborted) return false
		outcomes.onImported(result)
		const item = result.imported
		showNotificationToast({
			tone: "success", title: "Imported",
			message: `${item.capabilities.map(capability => `${capability.kind === "tool" ? "Tool" : "Skill"} ${capability.name}`).join(", ")} found and imported. Available after restart.`,
		})
		return true
	}, failure("Import failed", "Could not import package"))

	const removeImport = (name: string) => run("remove", false, async (client, signal) => {
		await withDeadline(signal, requestSignal => removeEnvironmentImport(client, name, requestSignal))
		if (signal.aborted) return false
		outcomes.onRemoved(name)
		showNotificationToast({ tone: "success", title: "Removed", message: `Removed ${name}. Takes effect after restart.` })
		return true
	}, failure("Remove failed", "Could not remove package"))

	const replaceFile = (file: File, password: string, revision: string) => run<string | null>("file", "", async (client, signal) => {
		// Sent once; a wrong password or a conflict keeps the chosen file for another try.
		const { loaded } = await withDeadline(signal, requestSignal =>
			replaceEnvironmentFile(client, file, revision, password, requestSignal))
		await readBack(client, signal)
		if (signal.aborted) return ""
		// First-start setup loads the keys at once; later replacements apply after a restart.
		showNotificationToast(loaded
			? { tone: "success", title: "Keys loaded", message: "Your key file is in use." }
			: { tone: "success", title: "Key file saved", message: "Use Restart app in Environment, then enter your password." })
		return null
	}, cause => cause instanceof ApiError && cause.detail ? cause.detail
		: cause instanceof Error ? cause.message : "Could not use the key file")

	const reset = () => run("reset", false, async (client, signal) => {
		await withDeadline(signal, requestSignal => resetEnvironment(client, requestSignal))
		if (signal.aborted) return false
		outcomes.onReset()
		showNotificationToast({
			tone: "success", title: "Environment reset",
			message: "Saved settings and secrets deleted. Enter them again and restart the app.",
		})
		return true
	}, failure("Could not reset settings", "Could not delete saved settings"))

	return {
		pending: operation !== null,
		isWriting: () => writing.current,
		version: () => version.current,
		saving: operation === "save",
		save, importPackage, removeImport, replaceFile, reset,
	}
}
