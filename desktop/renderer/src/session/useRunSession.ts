import { useCallback, useEffect, useReducer, useRef, useState } from "react"
import type { DesktopApiClient } from "../api/client"
import { watchRun } from "../run/run-updates"
import { announceRunUpdate } from "./run-notices"
import { reduceRunSession, type RunState } from "./session-reducer"
import { selectRunDisplay, type HudDisplay } from "../hud/hud-display"

export interface RunSession {
	run: RunState | null
	display: HudDisplay
	scope: AbortSignal | null
	open: (runId: string, project: string) => void
	close: () => void
	acknowledge: (promptId: string) => void
	select: (index: number) => void
	tick: (now: Date, model: string) => void
	retry: () => void
}

export function useRunSession(client: DesktopApiClient, announce: boolean): RunSession {
	const [state, dispatch] = useReducer(reduceRunSession, null)
	const dispose = useRef<(() => void) | null>(null)
	const lifetime = useRef<AbortController | null>(null)
	const [scope, setScope] = useState<AbortSignal | null>(null)
	const generation = useRef(0)
	const stop = useCallback(() => {
		generation.current++
		dispose.current?.()
		dispose.current = null
		lifetime.current?.abort()
		lifetime.current = null
		setScope(null)
	}, [])
	useEffect(() => stop, [client, stop])
	const subscribe = (runId: string, project: string) => {
		stop()
		const current = generation.current
		lifetime.current = new AbortController()
		setScope(lifetime.current.signal)
		dispose.current = watchRun(client, runId, project, action => {
			if (generation.current !== current) return
			dispatch(action)
			if (announce) announceRunUpdate(action, project)
		})
	}
	const open = (runId: string, project: string) => {
		dispatch({ type: "open", runId, project })
		subscribe(runId, project)
	}
	const close = () => {
		stop()
		dispatch({ type: "close" })
	}
	const tick = useCallback((now: Date, model: string) => dispatch({ type: "tick", now, model }), [])
	const run = state ? state.run : null
	return { run, display: selectRunDisplay(state), scope, open, close, tick,
		acknowledge: promptId => dispatch({ type: "replied", promptId }),
		select: (index: number) => dispatch({ type: "select", index }),
		retry: () => {
			if (!run) return
			dispatch({ type: "retry" })
			subscribe(run.runId, run.project)
		} }
}
