import { useCallback, useEffect, useState } from "react"
import type { DesktopApiClient } from "../api/client"
import { getModelSelection, selectModel, type ModelSelection } from "./models-api"
import { useRequest } from "../api/useRequest"

export interface ModelsState {
	selection: ModelSelection | undefined
	pending: boolean
	error: string
	choose: (model: string) => void
	refresh: () => void
}

export function useModels(client: DesktopApiClient, connected: boolean, runId: string | null): ModelsState {
	const [selection, setSelection] = useState<ModelSelection>()
	const [retryModel, setRetryModel] = useState<string | null>(null)
	const request = useRequest()
	const { run, cancel } = request
	const confirm = useCallback((value: ModelSelection) => {
		setSelection(value)
		setRetryModel(null)
	}, [])
	const refresh = useCallback(() => {
		if (connected) void run(signal => getModelSelection(client, runId, signal), confirm)
	}, [client, connected, runId, run, confirm])
	useEffect(() => {
		refresh()
		return cancel
	}, [refresh, cancel])
	const choose = (model: string) => {
		if (!connected || request.pending) return
		if (model === selection?.selected_model_id && retryModel === null && !request.error) return
		void run(signal => {
			setRetryModel(model)
			return selectModel(client, model, runId, signal)
		}, confirm)
	}
	return { selection, pending: request.pending, error: request.error, choose, refresh }
}
