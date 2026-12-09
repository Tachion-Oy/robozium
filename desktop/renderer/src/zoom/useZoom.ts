import { useCallback, useEffect, useState } from "react"
import type { ZoomState } from "../../../src/bridge"
import { showErrorToast } from "../feedback/notices"

export interface Zoom extends ZoomState {
	step: (direction: 1 | -1) => void
}

function failureDetail(cause: unknown): string {
	return cause instanceof Error ? cause.message : "Window operation failed"
}

export function useZoom(): Zoom {
	const [state, setState] = useState<ZoomState>({ factor: 1, canZoomIn: true, canZoomOut: true })

	useEffect(() => {
		let cancelled = false
		const read = async () => {
			try {
				const next = await window.robozium.getZoom()
				if (!cancelled) setState(next)
			} catch {}
		}
		const onResize = () => { void read() }
		void read()
		window.addEventListener("resize", onResize)
		return () => {
			cancelled = true
			window.removeEventListener("resize", onResize)
		}
	}, [])

	const step = useCallback((direction: 1 | -1) => {
		const change = async () => {
			try {
				setState(await window.robozium.zoom(direction))
			} catch (cause) {
				showErrorToast({ title: "Could not zoom", message: failureDetail(cause) })
			}
		}
		void change()
	}, [])

	return { ...state, step }
}
