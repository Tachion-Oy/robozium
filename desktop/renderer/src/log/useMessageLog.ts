import { useCallback, useEffect, useRef, useState } from "react"
import { showErrorToast } from "../feedback/notices"

export interface MessageLogState {
	open: boolean
	resizingWidth: number | null
	toggle: (hudWidth: number) => void
}

function failureDetail(cause: unknown): string {
	return cause instanceof Error ? cause.message : "Window operation failed"
}

export function useMessageLog(): MessageLogState {
	const [open, setOpen] = useState(false)
	const [resizingWidth, setResizingWidth] = useState<number | null>(null)
	const revision = useRef(0)
	const busy = useRef(false)

	useEffect(() => {
		let cancelled = false
		const current = revision.current
		const read = async () => {
			try {
				const state = await window.robozium.getMessageLog()
				if (!cancelled && revision.current === current) setOpen(state.open)
			} catch (cause) {
				if (!cancelled) showErrorToast({ title: "Could not open message log", message: failureDetail(cause) })
			}
		}
		void read()
		return () => { cancelled = true }
	}, [])

	const toggle = useCallback((hudWidth: number) => {
		if (busy.current) return
		busy.current = true
		revision.current++
		setResizingWidth(hudWidth)
		const change = async () => {
			try {
				if (open) {
					setOpen(false)
					await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))
				}
				const state = await window.robozium.setMessageLog(!open)
				setOpen(state.open)
			} catch (cause) {
				setOpen(open)
				showErrorToast({ title: "Could not toggle message log", message: failureDetail(cause) })
			} finally {
				busy.current = false
				setResizingWidth(null)
			}
		}
		void change()
	}, [open])

	return { open, resizingWidth, toggle }
}
