import { useLayoutEffect, useRef, useState } from "react"
import { ApiError, type DesktopApiClient } from "../api/client"
import { RequestTimeoutError, withDeadline } from "../api/request"
import { showErrorToast, showNotificationToast } from "../feedback/notices"
import { TRANSCRIPTION_TIMEOUT_MS, transcribeAudio } from "./transcription-api"

export interface UseDictationResult {
	isRecording: boolean
	audioLevel: number
	isTranscribing: boolean
	toggle: () => void
}

interface UseDictationOptions {
	client: DesktopApiClient
	runId: string | null
	editorVisible: boolean
	onTranscript: (text: string) => void
}

interface Recording {
	audio: Promise<Blob>
	stop: () => void
}

interface DictationSession {
	controller: AbortController
	recording: "pending" | Recording | null
}

type AudioLevelMonitor = {
	audioContext: AudioContext
	analyser: AnalyserNode
	source: MediaStreamAudioSourceNode
	frameId: number
}

const MAX_RECORDING_MINUTES = 5
const SETUP_STATUSES = new Set([409, 423])
const AUDIO_LEVEL_SEGMENTS = 6
const AUDIO_NOISE_FLOOR = 0.02
const AUDIO_LEVEL_CEILING = 0.2

async function ignoreAudioContextError(operation: () => Promise<void> | undefined) {
	try {
		await operation()
	} catch {}
}

function startAudioLevelMonitor(
	stream: MediaStream,
	onLevel: (level: number) => void,
): AudioLevelMonitor | null {
	let audioContext: AudioContext | null = null
	let analyser: AnalyserNode
	let source: MediaStreamAudioSourceNode
	try {
		audioContext = new AudioContext()
		analyser = audioContext.createAnalyser()
		source = audioContext.createMediaStreamSource(stream)
		source.connect(analyser)
	} catch {
		void ignoreAudioContextError(() => audioContext?.close())
		return null
	}
	if (!audioContext) return null

	analyser.fftSize = 256
	const samples = new Uint8Array(analyser.fftSize)
	let displayedLevel = 0
	let displayedSegments = 0

	const monitor: AudioLevelMonitor = {
		audioContext,
		analyser,
		source,
		frameId: 0,
	}

	const sample = () => {
		analyser.getByteTimeDomainData(samples)
		let sumSquares = 0
		for (const sample of samples) {
			const normalizedSample = (sample - 128) / 128
			sumSquares += normalizedSample * normalizedSample
		}

		const rms = Math.sqrt(sumSquares / samples.length)
		const normalizedLevel = Math.min(
			1,
			Math.max(
				0,
				(rms - AUDIO_NOISE_FLOOR) /
					(AUDIO_LEVEL_CEILING - AUDIO_NOISE_FLOOR),
			),
		)
		const smoothing = normalizedLevel > displayedLevel ? 0.55 : 0.2
		displayedLevel += (normalizedLevel - displayedLevel) * smoothing
		if (displayedLevel < 0.015) displayedLevel = 0

		const nextSegments =
			displayedLevel === 0
				? 0
				: Math.max(1, Math.ceil(displayedLevel * AUDIO_LEVEL_SEGMENTS))
		if (nextSegments !== displayedSegments) {
			displayedSegments = nextSegments
			onLevel(nextSegments / AUDIO_LEVEL_SEGMENTS)
		}
		monitor.frameId = requestAnimationFrame(sample)
	}

	void ignoreAudioContextError(() => audioContext.resume())
	monitor.frameId = requestAnimationFrame(sample)
	return monitor
}

function stopAudioLevelMonitor(monitor: AudioLevelMonitor | null) {
	if (!monitor) return

	cancelAnimationFrame(monitor.frameId)
	monitor.source.disconnect()
	monitor.analyser.disconnect()
	void ignoreAudioContextError(() => monitor.audioContext.close())
}

function stopTracks(stream: MediaStream) {
	stream.getTracks().forEach(track => track.stop())
}

function recordAudio(stream: MediaStream, onLevel: (level: number) => void): Recording {
	const recorder = new MediaRecorder(stream)
	const chunks: Blob[] = []
	const audio = new Promise<Blob>(resolve => {
		recorder.ondataavailable = event => {
			if (event.data.size > 0) chunks.push(event.data)
		}
		recorder.onstop = () => resolve(new Blob(chunks, { type: recorder.mimeType || "audio/webm" }))
	})
	recorder.start()
	const monitor = startAudioLevelMonitor(stream, onLevel)
	const timer = setTimeout(() => {
		stop()
		showNotificationToast({
			tone: "warning",
			title: "Maximum recording time reached",
			message: `Recording stopped after ${MAX_RECORDING_MINUTES} minutes.`,
		})
	}, MAX_RECORDING_MINUTES * 60_000)
	let stopped = false
	function stop() {
		if (stopped) return
		stopped = true
		clearTimeout(timer)
		if (recorder.state !== "inactive") recorder.stop()
		stopTracks(stream)
		stopAudioLevelMonitor(monitor)
	}
	return { audio, stop }
}

export function useDictation({
	client,
	runId,
	editorVisible,
	onTranscript,
}: UseDictationOptions): UseDictationResult {
	const [isRecording, setIsRecording] = useState(false)
	const [audioLevel, setAudioLevel] = useState(0)
	const [isTranscribing, setIsTranscribing] = useState(false)

	const sessionRef = useRef<DictationSession | null>(null)

	async function transcribe(audio: Blob, signal: AbortSignal) {
		setIsTranscribing(true)
		try {
			const text = await withDeadline(
				signal,
				requestSignal => transcribeAudio(client, audio, requestSignal),
				TRANSCRIPTION_TIMEOUT_MS,
			)
			if (!signal.aborted && text.trim()) onTranscript(text.trim())
		} catch (error) {
			if (signal.aborted) return
			if (error instanceof ApiError && error.detail && SETUP_STATUSES.has(error.status ?? 0)) {
				showNotificationToast({ tone: "info", title: "Dictation unavailable", message: error.detail })
			} else {
				showErrorToast({
					title: "Transcription failed",
					message: error instanceof ApiError && error.detail
						? error.detail
						: error instanceof ApiError || error instanceof RequestTimeoutError
							? error.message
							: "Could not transcribe audio. Try again.",
				})
			}
		}
	}

	function reset() {
		sessionRef.current = null
		setIsRecording(false)
		setIsTranscribing(false)
		setAudioLevel(0)
	}

	function cancel() {
		const session = sessionRef.current
		if (!session) return
		session.controller.abort()
		if (session.recording !== "pending") session.recording?.stop()
		reset()
	}

	function stopRecording() {
		const recording = sessionRef.current?.recording
		if (recording === "pending") cancel()
		else recording?.stop()
	}

	async function start() {
		if (!navigator.mediaDevices?.getUserMedia) {
			showErrorToast({ title: "Recording failed", message: "Microphone is not available." })
			return
		}
		const session: DictationSession = { controller: new AbortController(), recording: "pending" }
		const { signal } = session.controller
		sessionRef.current = session
		let stream: MediaStream | undefined
		try {
			stream = await navigator.mediaDevices.getUserMedia({ audio: true })
			if (signal.aborted) {
				stopTracks(stream)
				return
			}

			const recording = recordAudio(stream, setAudioLevel)
			session.recording = recording
			setIsRecording(true)
			const audio = await recording.audio
			recording.stop()
			if (signal.aborted) return
			session.recording = null
			setAudioLevel(0)
			setIsRecording(false)
			if (audio.size === 0) {
				showErrorToast({ title: "Recording failed", message: "No audio was recorded." })
				return
			}
			await transcribe(audio, signal)
		} catch {
			if (stream) stopTracks(stream)
			if (!signal.aborted) {
				showErrorToast({
					title: "Recording failed",
					message: stream ? "Audio recording is not available." : "Microphone permission was denied.",
				})
			}
		} finally {
			if (sessionRef.current === session) reset()
		}
	}

	useLayoutEffect(() => cancel, [client, runId])

	useLayoutEffect(() => {
		if (!editorVisible) {
			stopRecording()
			return
		}
		return window.robozium.onWindowHidden(stopRecording)
	}, [editorVisible])

	function toggle() {
		if (sessionRef.current) stopRecording()
		else if (runId && editorVisible && !document.hidden) void start()
	}

	return { isRecording, audioLevel, isTranscribing, toggle }
}
