import { useLayoutEffect, useRef, type ReactNode } from "react"

type TerminalLogProps = {
	children: ReactNode
	clamp?: boolean
	enter?: boolean
	scrollable?: boolean
	startAtTop?: boolean
}

const SLIDE_MS = 220

export function TerminalLog({
	children,
	clamp = false,
	enter = false,
	scrollable = false,
	startAtTop = false,
}: TerminalLogProps) {
	const boxRef = useRef<HTMLDivElement>(null)
	const lastHidden = useRef<number | null>(null)

	useLayoutEffect(() => {
		const box = boxRef.current
		if (!box) return
		const content = (box.firstElementChild ?? box) as HTMLElement
		const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)")
		let anchor: { row: Element; offset: number } | null = null
		let correctedScrollTop: number | null = null
		let slide: Animation | null = null

		const rememberAnchor = () => {
			anchor = null
			if (!scrollable || box.scrollTop >= 0) return
			slide?.finish()
			const top = box.getBoundingClientRect().top
			for (const row of content.children) {
				const rect = row.getBoundingClientRect()
				if (rect.bottom > top) {
					anchor = { row, offset: rect.top - top }
					return
				}
			}
		}

		const handleScroll = () => {
			if (box.scrollTop === correctedScrollTop) return
			rememberAnchor()
		}

		const preserveScrollPosition = () => {
			const hidden = content.offsetHeight - box.clientHeight
			const previousHidden = lastHidden.current
			lastHidden.current = hidden
			if (!scrollable) box.scrollTop = 0
			if (anchor?.row.isConnected) {
				const offset = anchor.row.getBoundingClientRect().top - box.getBoundingClientRect().top
				box.scrollTop += offset - anchor.offset
				correctedScrollTop = box.scrollTop
				return
			}
			if (previousHidden === null || reducedMotion.matches) return
			const pushed = hidden - previousHidden
			if (pushed <= 0) return
			const offset = slide?.playState === "running"
				? new DOMMatrixReadOnly(getComputedStyle(content).transform).m42
				: 0
			slide?.cancel()
			slide = content.animate(
				[{ transform: `translateY(${offset + pushed}px)` }, { transform: "none" }],
				{ duration: SLIDE_MS, easing: "cubic-bezier(0.22, 1, 0.36, 1)" },
			)
		}

		preserveScrollPosition()
		if (scrollable && startAtTop) box.scrollTop = box.clientHeight - box.scrollHeight
		box.addEventListener("scroll", handleScroll, { passive: true })
		const observer = new ResizeObserver(preserveScrollPosition)
		observer.observe(content)
		return () => {
			observer.disconnect()
			box.removeEventListener("scroll", handleScroll)
			slide?.cancel()
		}
	}, [scrollable, startAtTop])

	const logClasses = [
		"term-log",
		clamp && "term-log--clamp",
		enter && "term-log--enter",
		scrollable && "term-log--scrollable",
		scrollable ? "overflow-y-auto" : "overflow-hidden",
		"mx-auto flex w-full max-w-360 max-h-full flex-col-reverse px-12",
	]
		.filter(Boolean)
		.join(" ")

	return (
		<div className="flex flex-1 min-h-0 w-full items-start pb-[3vh]">
			<div ref={boxRef} className={logClasses}>
				<div className="mx-auto flex w-full max-w-336 flex-col pb-6">
					{children}
				</div>
			</div>
		</div>
	)
}
