import { useEffect, useRef, useState } from "react"
import type { DesktopApiClient } from "../api/client"
import { withDeadline } from "../api/request"
import { showErrorToast } from "../feedback/notices"
import { isSecretsLocked, promptAfterRefusal, showSecretsLocked, type SecretsGate } from "../credentials/locked"
import { interruptRun, submitReply } from "../run/run-api"
import { RunStatus } from "../run/run-contracts"
import type { RunSession } from "./useRunSession"

/** "ignored" means nothing was sent: no answerable prompt, an empty reply or one already in flight. */
export type ReplyResult = "acknowledged" | "failed" | "ignored"

/** The reply's staged attachments; their queue orders the send after its uploads and settles them. */
export interface ReplyAttachments {
	items: readonly unknown[]
	submit: (send: (hasAttachments: boolean) => Promise<boolean>) => Promise<boolean>
}

export interface RunMutations {
	canReply: boolean
	replying: boolean
	reply: (content: string, attachments?: ReplyAttachments) => Promise<ReplyResult>
	canInterrupt: boolean
	/** From the request until a snapshot shows a prompt or the run no longer running. */
	interrupting: boolean
	interrupt: () => Promise<void>
}

const LOCKED_REPLY = "Unlock secrets before replying. Your draft has been kept."

export function useRunMutations(client: DesktopApiClient, runSession: RunSession, secrets: SecretsGate): RunMutations {
	const active = useRef<AbortController | null>(null)
	const interruption = useRef<AbortController | null>(null)
	const [replying, setReplying] = useState(false)
	const [interrupting, setInterrupting] = useState(false)
	const { run, scope, acknowledge } = runSession
	useEffect(() => () => {
		active.current?.abort()
		active.current = null
		interruption.current?.abort()
		interruption.current = null
		setReplying(false)
		setInterrupting(false)
	}, [scope])

	const prompt = run?.prompt ?? null
	const synchronized = Boolean(run?.synchronized && !run.error)
	const running = run?.status === RunStatus.Running
	const canReply = Boolean(synchronized && run?.status === RunStatus.AwaitingUserInput && prompt)
	const canInterrupt = synchronized && running && !prompt && !interrupting
	useEffect(() => {
		if (synchronized && (prompt || !running)) setInterrupting(false)
	}, [synchronized, prompt, running])

	const reply = async (content: string, attachments?: ReplyAttachments): Promise<ReplyResult> => {
		const trimmed = content.trim()
		const hasContent = Boolean(trimmed || attachments?.items.length)
		if (!run || !prompt || !scope || scope.aborted || !canReply || !hasContent || active.current) return "ignored"
		const controller = new AbortController()
		active.current = controller
		setReplying(true)
		const signal = AbortSignal.any([scope, controller.signal])
		try {
			if (!await secrets.ensureUnlocked()) {
				if (signal.aborted) return "ignored"
				showSecretsLocked(LOCKED_REPLY)
				return "failed"
			}
			const send = async () => {
				await withDeadline(signal, requestSignal => submitReply(client, run.runId, prompt.id, trimmed, requestSignal))
				return true
			}
			if (!await (attachments ? attachments.submit(send) : send())) return "ignored"
			acknowledge(prompt.id)
			return "acknowledged"
		} catch (error) {
			if (signal.aborted) return "ignored"
			if (isSecretsLocked(error)) {
				void promptAfterRefusal(secrets, LOCKED_REPLY)
				return "failed"
			}
			showErrorToast({
				title: "Reply failed",
				message: "Could not send your reply. Your draft has been kept.",
				detail: error instanceof Error ? error.message : null,
			})
			return "failed"
		} finally {
			if (active.current === controller) {
				active.current = null
				setReplying(false)
			}
		}
	}

	const interrupt = async (): Promise<void> => {
		if (!run || !scope || scope.aborted || !canInterrupt || interruption.current) return
		const controller = new AbortController()
		interruption.current = controller
		setInterrupting(true)
		const signal = AbortSignal.any([scope, controller.signal])
		let accepted = false
		try {
			accepted = await withDeadline(signal, requestSignal => interruptRun(client, run.runId, requestSignal))
			if (!accepted) {
				showErrorToast({ title: "Interrupt failed", message: "Could not interrupt the agent's current work.", detail: "The backend refused the interruption." })
			}
		} catch (error) {
			if (!signal.aborted) {
				showErrorToast({
					title: "Interrupt failed",
					message: "Could not interrupt the agent's current work.",
					detail: error instanceof Error ? error.message : null,
				})
			}
		} finally {
			if (interruption.current === controller) {
				interruption.current = null
				if (!accepted) setInterrupting(false)
			}
		}
	}

	return { canReply, replying, reply, canInterrupt, interrupting, interrupt }
}
