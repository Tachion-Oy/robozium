import type { ModelsState } from "../../models/useModels"
import { ModelLabel } from "./ModelLabel"
import { SelectorDropdown } from "./SelectorDropdown"

export function ModelSelectorLoading() {
	return (
		<div className="agent-hud__model-selector agent-hud__model-selector--loading">
			<button
				type="button"
				className="agent-hud__selector-trigger agent-hud__model-trigger"
				disabled
				aria-busy="true">
				<span>Loading models</span>
			</button>
		</div>
	)
}

export function ModelSelector({ models, disabled = false }: {
	models: ModelsState
	disabled?: boolean
}) {
	const { selection, pending } = models
	if (!selection && pending) return <ModelSelectorLoading />
	const selected = selection?.models.find(
		(model) => model.model_id === selection.selected_model_id,
	)

	return (
		<SelectorDropdown
			value={selection?.selected_model_id ?? null}
			options={(selection?.models ?? []).map((model) => ({
				value: model.model_id,
				label: model.label,
				content: <ModelLabel model={model} />,
				disabled: pending,
			}))}
			triggerLabel={selected?.label ?? "Model"}
			triggerContent={selected ? <ModelLabel model={selected} /> : undefined}
			listboxLabel="Base model"
			disabled={disabled}
			onOpen={() => {
				if (!selection?.models.length || models.error) models.refresh()
			}}
			onSelect={(modelId) => {
				models.choose(modelId)
				return true
			}}
			emptyContent={
				<span className="agent-hud__model-empty">
					{pending ? "Loading models" : "Models unavailable"}
				</span>
			}
		/>
	)
}
