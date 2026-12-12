import type { CapabilitySelection } from "../capabilities/capabilities-api"

export type HudScreen = "projects" | "run" | "dependencies" | "environment" | "onboarding"

export type HudScreenOption = {
	value: HudScreen
	label: string
	disabled?: boolean
}

export type SelectorDraft = {
	project: string | null
	name: string
	selection: CapabilitySelection | null
	archived: boolean
	runId: string | null
}

export type HudNavigation = {
	screen: HudScreen
	selector: SelectorDraft | null
}

export type HudNavigationEvent =
	| { type: "screen_selected"; screen: HudScreen }
	| { type: "selector_opened"; project: string | null; archived: boolean; runId: string | null }
	| { type: "selector_changed"; change: Partial<Pick<SelectorDraft, "name" | "selection">> }
	| { type: "selector_created"; name: string; project: string }
	| { type: "selector_renamed"; from: string; project: string }
	| { type: "selector_closed" }

export type HudLimits = {
	runLive: boolean
	setupRequired: boolean
	restartRequired: boolean
}

export const initialHudNavigation: HudNavigation = { screen: "projects", selector: null }

export function reduceHudNavigation(
	state: HudNavigation,
	event: HudNavigationEvent,
): HudNavigation {
	switch (event.type) {
		case "screen_selected":
			return { screen: event.screen, selector: null }
		case "selector_opened":
			return {
				...state,
				selector: { project: event.project, name: event.project ?? "", selection: null, archived: event.archived, runId: event.runId },
			}
		case "selector_changed":
			return state.selector
				? { ...state, selector: { ...state.selector, ...event.change } }
				: state
		case "selector_renamed":
			return state.selector?.project === event.from
				? { ...state, selector: { ...state.selector, project: event.project, name: event.project } }
				: state
		case "selector_closed":
			return {
				...state,
				selector: null,
			}
		case "selector_created":
			return state.selector?.project === null && state.selector.name.trim() === event.name
				? { ...state, selector: { ...state.selector, project: event.project } }
				: state
	}
}

export function visibleScreen(selected: HudScreen, limits: HudLimits): HudScreen {
	if (limits.restartRequired) return "environment"
	if (limits.setupRequired) {
		return selected === "onboarding" || selected === "environment" ? selected : "projects"
	}
	if (selected === "run" && !limits.runLive) return "projects"
	if (selected === "onboarding") return "projects"
	return selected
}

export function screenOptions(screen: HudScreen, limits: HudLimits): HudScreenOption[] {
	const locked = limits.setupRequired || limits.restartRequired
	const overviewClosed = limits.restartRequired || (limits.setupRequired && screen !== "environment")
	return [
		{ value: "run", label: "Current Runs", disabled: !limits.runLive || locked },
		{ value: "projects", label: "Runs Overview", disabled: overviewClosed },
		{ value: "dependencies", label: "Dependencies", disabled: locked },
		{ value: "environment", label: "Environment" },
	]
}

export function hasOverviewLayout(screen: HudScreen): boolean {
	return screen === "projects"
}
