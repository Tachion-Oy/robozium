import { useCallback, useEffect, useRef } from "react"

export function useClientLifetime(client: unknown): () => AbortSignal {
	const lifetime = useRef(new AbortController())
	useEffect(() => {
		lifetime.current = new AbortController()
		return () => lifetime.current.abort()
	}, [client])
	return useCallback(() => lifetime.current.signal, [])
}
