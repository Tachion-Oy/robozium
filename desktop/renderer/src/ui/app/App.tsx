import { useEffect, useLayoutEffect, useMemo, useReducer, useState, type ReactNode } from "react"
import { RunHud } from "../run/RunHud"
import { HudCopyControls } from "../run/HudCopyControls"
import { HubFileUrlContext } from "../run/HudImage"
import { AgentHud } from "../hud/AgentHud"
import { MessageLog } from "../log/MessageLog"
import { HudHeader } from "../hud/HudHeader"
import { HudRunSelector } from "../hud/HudRunSelector"
import { ModelSelector } from "../hud/ModelSelector"
import type { LayoutMode } from "../hud/HudCornerControls"
import { ProjectOverview } from "../projects/ProjectOverview"
import { OnboardingHud } from "../onboarding/OnboardingHud"
import { CapabilitySelector } from "../projects/CapabilitySelector"
import { initialHudNavigation, reduceHudNavigation, screenOptions, visibleScreen, type HudLimits, type HudScreen } from "../../app/hud-navigation"
import type { DesktopApiClient } from "../../api/client"
import { useModels } from "../../models/useModels"
import { useProjectQuery } from "../../projects/useProjectQuery"
import { useProjectMutations } from "../../projects/useProjectMutations"
import { useCapabilities } from "../../capabilities/useCapabilities"
import { PasswordDialog } from "../hud/PasswordDialog"
import { useCredentials } from "../../credentials/useCredentials"
import { EnvironmentPanel } from "../environment/EnvironmentPanel"
import { useEnvironmentDraft } from "../../environment/useEnvironmentDraft"
import { useEnvironmentMutations } from "../../environment/useEnvironmentMutations"
import { useHubFolder } from "../../hub-folder/useHubFolder"
import { DependencyPanel } from "../dependencies/DependencyPanel"
import { useDependencies } from "../../dependencies/useDependencies"
import { useRunSession } from "../../session/useRunSession"
import type { RunState } from "../../session/session-reducer"
import { useRunMutations } from "../../session/useRunMutations"
import { useReplyAttachments } from "../../attachments/useReplyAttachments"
import { hubFileUrl } from "../../attachments/attachments-api"
import { useDictation } from "../../dictation/useDictation"
import { THINKING_LINE_INTERVAL_MS } from "../../hud/hud-display"
import { isTerminal, runLabels, RunStatus, type RunRecord } from "../../run/run-contracts"
import { useMessageLog } from "../../log/useMessageLog"
import type { BackendOperations } from "../backend/BackendStartup"
import { Toast } from "../feedback/Toast"

const noEvents: readonly RunRecord[] = []

interface AppProps {
	client: DesktopApiClient
	connected: boolean
	covered: boolean
	operating: boolean
	backend: BackendOperations
}

export function App({ client, connected, covered, operating, backend }: AppProps) {
	const [navigation, navigate] = useReducer(reduceHudNavigation, initialHudNavigation)
	const [focusRunEditor, setFocusRunEditor] = useState(false)
	const runSession = useRunSession(client, true)
	const logSession = useRunSession(client, false)
	const [logFollowsHud, setLogFollowsHud] = useState(true)
	const followInLog = () => {
		setLogFollowsHud(true)
		logSession.close()
	}
	const messageLog = useMessageLog()
	const polling = connected && !operating
	const credentials = useCredentials(client, connected, !covered)
	const showRun = () => { setFocusRunEditor(true); navigate({ type: "screen_selected", screen: "run" }) }
	const projectMutations = useProjectMutations(client, {
		onLaunched: (runId, project) => { runSession.open(runId, project); followInLog(); navigate({ type: "selector_closed" }); showRun() },
		onProjectCreated: (name, project) => navigate({ type: "selector_created", name, project }),
		secrets: credentials,
	})
	const runMutations = useRunMutations(client, runSession, credentials)
	const { run, display } = runSession
	const runEnded = Boolean(run?.synchronized && isTerminal(run.status))
	const replyAttachments = useReplyAttachments(client, run?.runId ?? null, runEnded)
	const fileUrl = useMemo(() => (path: string) => hubFileUrl(client, path), [client])
	const [draft, setDraft] = useState("")
	const [queued, setQueued] = useState(false)
	const draftRunId = runEnded ? null : run?.runId ?? null
	const [draftOwner, setDraftOwner] = useState(draftRunId)
	if (draftOwner !== draftRunId) {
		setDraftOwner(draftRunId)
		setDraft("")
		setQueued(false)
	}
	const sendDraft = async () => {
		if (await runMutations.reply(draft, replyAttachments) !== "acknowledged") return
		setDraft(current => current === draft ? "" : current)
	}
	const deliverable = queued && runMutations.canReply
	useLayoutEffect(() => {
		if (!deliverable) return
		setQueued(false)
		runSession.select(display.currentIndex)
		void sendDraft()
	}, [deliverable])
	const [layout, setLayout] = useState<LayoutMode>("top")
	const statusLabel = run?.unavailable ? "Run unavailable" : run ? runLabels[run.status] : "Awaiting input"
	const setupRequired = Boolean(credentials.status?.setupRequired)
	const restartRequired = Boolean(credentials.status?.restartRequired)
	const locked = setupRequired || restartRequired
	const runLive = run !== null && !runEnded && !run.unavailable
	let logRun = run
	if (!logFollowsHud) logRun = logSession.run
	const logLive = logRun !== null && !(logRun.synchronized && isTerminal(logRun.status)) && !logRun.unavailable
	const limits: HudLimits = { runLive, setupRequired, restartRequired }
	const screen = visibleScreen(navigation.screen, limits)
	const modelRunId = screen === "run" && run ? run.runId : null
	const models = useModels(client, connected, modelRunId)
	const modelLabel = models.selection?.models.find(model => model.model_id === models.selection?.selected_model_id)?.label
	const tick = runSession.tick
	useEffect(() => {
		if (modelRunId === null || !modelLabel) return
		const timer = setInterval(() => tick(new Date(), modelLabel), THINKING_LINE_INTERVAL_MS)
		return () => clearInterval(timer)
	}, [modelRunId, modelLabel, tick])
	const listing = screen === "projects" || screen === "run" || messageLog.open
	const projectQuery = useProjectQuery(client, listing && polling, projectMutations)
	const selectorOpen = (screen === "projects" || screen === "run") && navigation.selector !== null
	const dictation = useDictation({
		client,
		runId: runLive && !covered ? run.runId : null,
		editorVisible: screen === "run" && !selectorOpen,
		onTranscript: text => setDraft(current => current.trim() ? `${current.trimEnd()} ${text}` : text),
	})
	const capabilities = useCapabilities(client, navigation.selector?.project ?? null, selectorOpen)
	const environmentMutations = useEnvironmentMutations(client, setupRequired, restartRequired, {
		onReplaced: next => environmentDraft.replaced(next),
		onImported: result => environmentDraft.imported(result),
		onRemoved: name => environmentDraft.removed(name),
		onReset: () => environmentDraft.reset(),
		onUnread: () => environmentDraft.reload(),
		onSettled: credentials.refresh,
	})
	const environmentDraft = useEnvironmentDraft(client, screen === "environment" && polling, environmentMutations)
	const hubFolder = useHubFolder()
	const dependencies = useDependencies(client, screen === "dependencies")
	const navigationPending = projectMutations.launching || !connected || models.pending
	const selectScreen = (next: HudScreen) => { setFocusRunEditor(false); navigate({ type: "screen_selected", screen: next }) }
	const openRun = (runId: string, project: string) => {
		if (run?.runId !== runId) runSession.open(runId, project)
		followInLog()
		showRun()
	}
	const showInLog = (runId: string, project: string) => {
		if (runId === run?.runId) {
			followInLog()
			return
		}
		setLogFollowsHud(false)
		logSession.open(runId, project)
	}
	let logShown: RunState | null = null
	if (logLive) logShown = logRun
	const logRunSelector = <HudRunSelector variant="log" runId={logShown?.runId ?? null} project={logShown?.project ?? null}
		rows={projectQuery.rows} disabled={false} onOpenRun={showInLog} />
	const cancelling = run !== null && (projectMutations.pending.has(run.project) || run.status === RunStatus.Cancelling)
	const runError = screen === "run" ? run?.error : ""
	let copyControls: ReactNode = null
	if (screen === "run" && run && !selectorOpen) {
		copyControls = <HubFileUrlContext value={fileUrl}>
			<HudCopyControls key={run.runId} message={display} replyDraft={draft} hasAttachments={replyAttachments.items.length > 0}
				queued={queued} onClearReply={() => { setDraft(""); replyAttachments.onClear() }} />
		</HubFileUrlContext>
	} else if (screen === "onboarding") {
		copyControls = <HudCopyControls message={null} replyDraft="" hasAttachments={false} disabled onClearReply={() => {}} />
	}

	const openDetailsRun = () => {
		const draft = navigation.selector
		if (draft?.project && draft.runId) openRun(draft.runId, draft.project)
	}

	function renderContent() {
		if (selectorOpen && navigation.selector) {
			let onOpen: (() => void) | null = null
			if (screen === "projects") onOpen = openDetailsRun
			return <CapabilitySelector draft={navigation.selector} capabilities={capabilities}
				disabled={navigationPending} readOnly={navigation.selector.runId !== null} onOpen={onOpen}
				onChange={change => navigate({ type: "selector_changed", change })}
				onCancel={() => navigate({ type: "selector_closed" })}
				onRename={async (from, name) => {
					const project = await projectMutations.rename(from, name)
					if (project === null) return false
					navigate({ type: "selector_renamed", from, project })
					return true
				}}
				onArchive={async (project, archived) => {
					const changed = await projectMutations.archive(project, archived)
					if (changed) navigate({ type: "selector_closed" })
				}}
				onSubmit={async selection => {
					const draft = navigation.selector
					if (draft === null) return
					if (draft.project === null || draft.runId === null) {
						void projectMutations.launch({ ...draft, selection })
						return
					}
					if (!await projectMutations.updateRun(draft.project, draft.runId, selection)) return
					capabilities.saved(selection)
					navigate({ type: "selector_changed", change: { selection: null } })
				}} />
		}
		switch (screen) {
			case "run":
				return <div className="agent-hud__run-view">
					{run && <p className="sr-only" role="status" aria-label="Run status">{run.project} · {statusLabel}</p>}
					<HubFileUrlContext value={fileUrl}>
						<RunHud key={run?.runId} draft={draft} onDraftChange={setDraft} queued={queued} onSubmit={() => setQueued(!queued)} attachments={replyAttachments} dictation={dictation}
							layoutMode={layout} display={display} awaitingInput={Boolean(run?.prompt)}
							focusOnOpen={focusRunEditor} onSelect={runSession.select}
							mutations={runMutations}
							cancel={{ isPending: cancelling, available: Boolean(run && !isTerminal(run.status)),
								onTrigger: () => { if (run && !cancelling) void projectMutations.cancel(run.project) } }}
							interrupt={{ isPending: runMutations.interrupting, available: runMutations.canInterrupt,
								onTrigger: () => void runMutations.interrupt() }} />
					</HubFileUrlContext>
				</div>
			case "projects":
				return <ProjectOverview projects={projectQuery} mutations={projectMutations} navigationPending={navigationPending}
					locked={locked} onOpenRun={openRun}
					onSelectCapabilities={(project, archived, runId) => navigate({ type: "selector_opened", project, archived, runId })}
					onStartHere={() => selectScreen("onboarding")} />
			case "onboarding":
				return <div className="agent-hud__run-view">
					<OnboardingHud layoutMode={layout} onExit={() => selectScreen("projects")} />
				</div>
			case "dependencies":
				return <DependencyPanel dependencies={dependencies} />
			case "environment":
				return <EnvironmentPanel draft={environmentDraft} mutations={environmentMutations} hub={hubFolder} restartRequired={restartRequired} onRestart={backend.restartApp} />
		}
	}

	return (
		<>
			<AgentHud screen={screen} selectorOpen={selectorOpen} inactive={run !== null && !runLive}
				layoutMode={layout} onLayoutModeChange={setLayout} messageLog={messageLog}
				logPane={() => <MessageLog key={logRun?.runId} active={logLive} events={logRun?.events ?? noEvents}
					context={logRun?.context ?? null} runSelector={logRunSelector} />}
				header={<HudHeader screen={screen} screenOptions={screenOptions(screen, limits)}
					projectSlug={run?.project ?? null} onSelectScreen={selectScreen} detailsOpen={selectorOpen}
					onOpenDetails={() => { if (run) navigate({ type: "selector_opened", project: run.project, archived: false, runId: run.runId }) }}
					runSelector={<HudRunSelector variant="run" runId={run?.runId ?? null} project={run?.project ?? null} rows={projectQuery.rows}
						disabled={navigationPending || locked} onOpenRun={openRun} />}
					modelSelector={<ModelSelector models={models} disabled={locked || !connected || projectMutations.launching} />} />}
				copyControls={copyControls}>
				{renderContent()}
			</AgentHud>
			<PasswordDialog open={credentials.asking} title="Unlock secrets" label="Password" submitLabel="Unlock" pendingLabel="Unlocking…"
				onSubmit={async password => await credentials.unlock(password) ? null : "Could not unlock secrets. Check the password and try again."}
				onCancel={credentials.cancel}>
				<p>Enter the password your secrets are encrypted with.</p>
			</PasswordDialog>
			{models.error && <Toast tone="error" title="Model unavailable" message={models.error} />}
			{runError && <Toast tone="error" title="Run output unavailable" message={runError}
				actions={[{ label: "Retry output", disabled: !connected || projectMutations.launching, onClick: runSession.retry }]} />}
		</>
	)
}
