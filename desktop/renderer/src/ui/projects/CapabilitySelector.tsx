import { useEffect, useRef, useState, type ComponentProps } from "react"
import { DisplayArt } from "../branding/DisplayArt"
import type { CapabilitiesState } from "../../capabilities/useCapabilities"
import { CapabilityState, resolveCapabilitySelection } from "../../capabilities/capabilities"
import type { SelectorDraft } from "../../app/hud-navigation"
import type { CapabilitySelection, CapabilityView, SkillLoading } from "../../capabilities/capabilities-api"
import { CapabilityItem } from "../hud/CapabilityItem"
import { HudBadge } from "../hud/HudBadge"
import { HudButton } from "../hud/HudButton"
import { Toast } from "../feedback/Toast"

type CapabilitySelectorProps = {
	draft: SelectorDraft
	capabilities: CapabilitiesState
	disabled: boolean
	readOnly: boolean
	onOpen: (() => void) | null
	onChange: (change: Partial<Pick<SelectorDraft, "name" | "selection">>) => void
	onCancel: () => void
	onRename: (project: string, name: string) => Promise<boolean>
	onArchive: (project: string, archived: boolean) => Promise<void>
	onSubmit: (selection: CapabilitySelection) => void
}

const CAPABILITY_GROUPS = [
	{ label: "Defaults", selectable: false },
	{ label: "Selectable", selectable: true },
] as const

function chosen(selection: CapabilitySelection | null, name: string): boolean | SkillLoading {
	if (selection === null || !Object.hasOwn(selection, name)) return false
	return selection[name]
}

function capabilityState(capability: CapabilityView, selection: CapabilitySelection | null): CapabilityState {
	const choice = capability.selectable ? chosen(selection, capability.name) : capability.loading ?? true
	if (choice === false) return CapabilityState.Off
	if (choice === "on_demand") return CapabilityState.OnDemand
	return CapabilityState.On
}

export function CapabilitySelector({
	draft: { project, name, selection: draftSelection, archived },
	capabilities,
	disabled,
	readOnly,
	onOpen,
	onChange,
	onCancel,
	onRename,
	onArchive,
	onSubmit,
}: CapabilitySelectorProps) {
	const { catalog, initialSelection, error: loadError, retry } = capabilities
	const currentSelection = draftSelection ?? initialSelection
	let changed = false
	if (readOnly && draftSelection !== null && initialSelection !== null) {
		const names = Object.keys(draftSelection)
		changed = names.length !== Object.keys(initialSelection).length
			|| names.some((capabilityName) => draftSelection[capabilityName] !== initialSelection[capabilityName])
	}
	const discardChanges = () => onChange({ selection: null })
	const title = useRef<HTMLHeadingElement>(null)
	const [renaming, setRenaming] = useState(false)
	const nameField = useRef<HTMLInputElement>(null)

	useEffect(() => {
		if (project !== null) title.current?.focus()
	}, [project])

	const saveName = async (project: string) => {
		const input = nameField.current
		if (input === null || !renaming || input.readOnly || !input.value.trim()) return
		input.readOnly = true
		const renamed = await onRename(project, input.value.trim())
		input.readOnly = false
		if (renamed) setRenaming(false)
	}

	const handleSubmit: NonNullable<ComponentProps<"form">["onSubmit"]> = (event) => {
		event.preventDefault()
		if (disabled || renaming || archived || catalog === null || currentSelection === null || loadError || !name.trim()) return
		if (readOnly && !changed) return
		onSubmit(resolveCapabilitySelection(catalog, currentSelection))
	}

	const handleCapabilityToggle = ({ name, loading }: CapabilityView) => {
		const nextSelection = { ...currentSelection }
		const choice = chosen(currentSelection, name)
		if (readOnly) {
			const inRun = chosen(initialSelection, name)
			if (choice !== false) delete nextSelection[name]
			else if (inRun !== false) nextSelection[name] = inRun
			else if (loading !== null) nextSelection[name] = "on_demand"
			else nextSelection[name] = true
		} else if (choice === false) {
			nextSelection[name] = loading ?? true
		} else if (loading !== null && choice === loading) {
			nextSelection[name] = loading === "automatic" ? "on_demand" : "automatic"
		} else {
			delete nextSelection[name]
		}
		onChange({ selection: nextSelection })
	}

	return (
		<form
			aria-label="Capability selector"
			aria-busy={disabled}
			className="agent-hud__project-view agent-hud__capability-selector"
			onSubmit={handleSubmit}
			onKeyDown={(event) => {
				if (event.key !== "Escape") return
				event.preventDefault()
				event.stopPropagation()
				if (changed) discardChanges()
				else if (!disabled) onCancel()
			}}>
			{loadError && <Toast tone="error" title="Could not load capabilities" message={loadError} actions={[{ label: "Retry", onClick: retry }]} />}
			<h2 ref={title} tabIndex={-1} className="text-center outline-none">
				{project === null ? "New Project" : `Project: ${project}`}
			</h2>
			{readOnly && <p className="text-center">Run in progress: only the selectable tools and skills can be changed.</p>}
			<ul aria-label="Chip colours" className="agent-hud__capability-legend flex flex-wrap justify-center gap-x-6 gap-y-1">
				<li data-lamp={CapabilityState.Off}>Off</li>
				<li data-lamp={CapabilityState.OnDemand}>On demand</li>
				<li data-lamp={CapabilityState.On}>Always on</li>
			</ul>
			<div className="agent-hud__table-scroll min-h-0 flex-1 overflow-auto px-3 [scrollbar-gutter:stable]">
				<div className="agent-hud__sections pb-4">
					<section aria-label="Project" className="agent-hud__panel agent-hud__section">
						<h3 className="agent-hud__section-heading"><HudBadge>Project</HudBadge></h3>
						<div className="agent-hud__field-row">
							{project === null ? (
								<input
									type="text"
									autoFocus
									aria-label="Project name"
									value={name}
									onChange={(event) => onChange({ name: event.target.value })}
									onKeyDown={(event) => {
										if (event.key === "Enter") event.preventDefault()
									}}
									disabled={disabled}
									placeholder="Project name"
									className="agent-hud__project-input min-w-0 flex-[0_1_50%]"
								/>
							) : (
								<>
									<HudButton
										disabled={disabled || readOnly}
										onMouseDown={(event) => event.preventDefault()}
										onClick={() => {
											if (renaming) {
												void saveName(project)
												return
											}
											setRenaming(true)
											nameField.current?.focus()
											nameField.current?.select()
										}}>
										Rename
									</HudButton>
									<input
										ref={nameField}
										key={project}
										type="text"
										aria-label="Project name"
										defaultValue={project}
										readOnly={!renaming}
										onBlur={(event) => {
											if (!renaming) return
											event.currentTarget.value = project
											setRenaming(false)
										}}
										onKeyDown={(event) => {
											if (event.key === "Escape" && renaming) {
												event.preventDefault()
												event.stopPropagation()
												title.current?.focus()
											}
											if (event.key !== "Enter") return
											event.preventDefault()
											void saveName(project)
										}}
										disabled={disabled || readOnly}
										className="agent-hud__project-input min-w-0 flex-[0_1_50%]"
									/>
									<HudButton className="ml-auto" disabled={disabled || readOnly} onClick={() => void onArchive(project, !archived)}>
										{archived ? "Unarchive" : "Archive"}
									</HudButton>
								</>
							)}
						</div>
					</section>
					{loadError ? null : catalog === null ? (
						<p role="status">Loading capabilities…</p>
					) : (
						CAPABILITY_GROUPS.map((group) => {
							const capabilities = catalog.filter((capability) => capability.selectable === group.selectable)
							if (capabilities.length === 0) return null
							return (
								<section key={group.label} aria-label={group.label} className="agent-hud__panel agent-hud__section">
									<h3 className="agent-hud__section-heading"><HudBadge>{group.label}</HudBadge></h3>
									{group.selectable && changed && <span className="agent-hud__panel-label agent-hud__panel-label--queued">Changed</span>}
									<div className="flex flex-wrap gap-3">
										{capabilities.map((capability) => (
											<CapabilityItem
												key={capability.name}
												capability={capability}
												selection={{
													state: capabilityState(capability, currentSelection),
													disabled: disabled || !capability.selectable,
													onToggle: () => handleCapabilityToggle(capability),
												}}
											/>
										))}
									</div>
								</section>
							)
						})
					)}
				</div>
			</div>
			{readOnly && !changed ? <div className="agent-hud__capability-actions">
				<button type="button" className="agent-hud__start agent-hud__start--back" onClick={onCancel}>
					<DisplayArt name="back" />
				</button>
				{onOpen && <button type="button" className="agent-hud__start agent-hud__start--open" onClick={onOpen}>
					<DisplayArt name="open" />
				</button>}
			</div> : <div className="agent-hud__capability-actions">
				<button
					type="submit"
					className="agent-hud__start"
						disabled={disabled || renaming || archived || catalog === null || currentSelection === null || Boolean(loadError) || !name.trim()}>
					{readOnly ? <DisplayArt name="update" /> : <DisplayArt name="launch" label={disabled ? "Launching…" : "Launch"} />}
				</button>
				<button
					type="button"
					className="agent-hud__start"
					disabled={disabled}
					onClick={readOnly ? discardChanges : onCancel}>
					<DisplayArt name="cancel" />
				</button>
			</div>}
		</form>
	)
}
