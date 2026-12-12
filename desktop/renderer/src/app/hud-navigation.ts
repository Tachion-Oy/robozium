import type { CapabilitySelection } from "../capabilities/capabilities-api"

export type HudScreen = "projects" | "run" | "dependencies" | "environment" | "onboarding"

export type HudScreenOption = {
	value: HudScreen
	label: string
	disabled?: boolean
}

export type LaunchDraft = {
	project: string | null
	name: string
	selection: CapabilitySelection | null
	archived: boolean
	runId: string | null
}

export type HudNavigation = {
	screen: HudScreen
	launch: LaunchDraft | null
	runDetails: boolean
}

export type HudNavigationEvent =
	| { type: "screen_selected"; screen: HudScreen }
	| { type: "launch_opened"; project: string | null; archived: boolean; runId: string | null }
	| { type: "launch_changed"; change: Partial<Pick<LaunchDraft, "name" | "selection">> }
	| { type: "launch_created"; name: string; project: string }
	| { type: "launch_renamed"; from: string; project: string }
	| { type: "run_details_opened" }
	| { type: "details_closed" }

export type HudLimits = {
	runLive: boolean
	setupRequired: boolean
	restartRequired: boolean
}

export const initialHudNavigation: HudNavigation = { screen: "projects", launch: null, runDetails: false }

export function reduceHudNavigation(
	state: HudNavigation,
	event: HudNavigationEvent,
): HudNavigation {
	switch (event.type) {
		case "screen_selected":
			return { screen: event.screen, launch: null, runDetails: false }
		case "launch_opened":
			return {
				screen: "projects",
				runDetails: false,
				launch: { project: event.project, name: event.project ?? "", selection: null, archived: event.archived, runId: event.runId },
			}
		case "launch_changed":
			return state.launch
				? { ...state, launch: { ...state.launch, ...event.change } }
				: state
		case "launch_renamed":
			return state.launch?.project === event.from
				? { ...state, launch: { ...state.launch, project: event.project, name: event.project } }
				: state
		case "run_details_opened":
			return { ...state, runDetails: true }
		case "details_closed":
			return { ...state, launch: null, runDetails: false }
		case "launch_created":
			return state.launch?.project === null && state.launch.name.trim() === event.name
				? { ...state, launch: { ...state.launch, project: event.project } }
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
