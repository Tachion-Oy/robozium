import type { ReactNode } from "react"
import { openHubFolder, openProjectFolder, showOnboardingFile } from "../../links/open-link"
import { HudEdgeButton } from "./HudEdgeButton"
import { HudBadge } from "./HudBadge"
import { HudScreenSelector } from "./HudScreenSelector"
import { hasOverviewLayout, type HudScreen, type HudScreenOption } from "../../app/hud-navigation"

type HudHeaderProps = {
	screen: HudScreen
	screenOptions: readonly HudScreenOption[]
	projectSlug: string | null
	runSelector: ReactNode
	modelSelector: ReactNode
	detailsOpen: boolean
	onOpenDetails: () => void
	onSelectScreen: (screen: HudScreen) => void
}

export function HudHeader({
	screen,
	screenOptions,
	projectSlug,
	runSelector,
	modelSelector,
	detailsOpen,
	onOpenDetails,
	onSelectScreen,
}: HudHeaderProps) {
	const onboarding = screen === "onboarding"
	const showSubject = screen === "run" || onboarding
	let subject = runSelector
	let folder = { available: true, label: "Open hub folder", open: openHubFolder }
	if (screen === "run") {
		folder = {
			available: projectSlug !== null,
			label: "Open project folder",
			open: () => { if (projectSlug) openProjectFolder(projectSlug) },
		}
	}
	if (onboarding) {
		subject = <div className="agent-hud__event-edge"><HudBadge>onboarding</HudBadge></div>
		folder = { available: true, label: "Show onboarding file", open: showOnboardingFile }
	}
	return (
		<div
			className={[
				"agent-hud__header",
				hasOverviewLayout(screen) || detailsOpen
					? "agent-hud__header--overview"
					: "agent-hud__header--row",
				showSubject ? "agent-hud__header--project" : "",
			]
					.filter(Boolean)
					.join(" ")}>
			<HudEdgeButton
				variant="icon"
				className="agent-hud__project-folder"
				disabled={!folder.available}
				onClick={folder.open}
				aria-label={folder.label}
				title={folder.label}>
				<svg className="agent-hud__copy-text-icon" viewBox="0 0 24 24" aria-hidden="true">
					<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5h4.25l2 2.5h8.75A1.5 1.5 0 0 1 21 9v9.5a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18.5Z" />
					<path d="M3 11h18" />
				</svg>
			</HudEdgeButton>
			{screen === "run" && (
				<button type="button" className="agent-hud__selector-trigger agent-hud__model-trigger agent-hud__details"
					disabled={detailsOpen} onClick={onOpenDetails}>
					<span>Details</span>
				</button>
			)}
			{showSubject ? subject : null}
			<div className="agent-hud__header-actions">
				{modelSelector}
				<HudScreenSelector
					screen={screen}
					options={screenOptions}
					onSelectScreen={onSelectScreen}
				/>
			</div>
		</div>
	)
}
