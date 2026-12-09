import { useCallback, useEffect, useRef, useState } from "react"

export type StartupScreenMode = "intro" | "loading"

export interface StartupScreenState {
	mode: StartupScreenMode | null
	ready: boolean
	busy: boolean
	closing: boolean
	dismiss: () => void
	cover: <T>(operation: () => Promise<T>) => Promise<T>
}

const untilExit = new Promise<never>(() => {})

export function useStartupScreen(backendReady: boolean, stopping: boolean): StartupScreenState {
	const [mode, setMode] = useState<StartupScreenMode | null>("intro")
	const [busy, setBusy] = useState(false)
	const [closing, setClosing] = useState(false)
	const closingNow = useRef(false)

	const close = useCallback(() => {
		closingNow.current = true
		setClosing(true)
		setMode("loading")
		setBusy(true)
	}, [])
	useEffect(() => window.robozium.onClosing(close), [close])
	useEffect(() => { if (stopping) close() }, [stopping, close])

	const dismiss = useCallback(() => setMode(null), [])
	const cover = async <T>(operation: () => Promise<T>): Promise<T> => {
		setMode("loading")
		setBusy(true)
		try {
			const result = await operation()
			if (closingNow.current) return await untilExit
			return result
		} catch (error) {
			if (closingNow.current) return await untilExit
			setMode(null)
			setBusy(false)
			throw error
		}
	}
	return { mode, ready: backendReady && !busy, busy, closing, dismiss, cover }
}
