import { useContext, type MouseEvent, type ReactNode } from "react"
import { openExternalLink, openHubFile } from "../../links/open-link"
import ReactMarkdown from "react-markdown"
import rehypeRaw from "rehype-raw"
import rehypeSanitize, { defaultSchema } from "rehype-sanitize"
import remarkGfm from "remark-gfm"
import { joinHubPath } from "../../links/hub-path"
import { resolveHudImageSource } from "../../links/hud-images"
import { chartPath } from "../../charts/chart-api"
import { ChartGroup } from "../charts/ChartGroup"
import { HudImage, HudImageLinkContext, HubFileUrlContext } from "./HudImage"

type HudMarkdownProps = {
	children: string
	className?: string
}

type HudRendererProps = {
	node?: HudHastNode
	children?: ReactNode
	href?: string
	src?: string
	alt?: string
	className?: string
}

type HudHastNode = {
	properties?: { src?: string; alt?: string }
	type?: string
	tagName?: string
	value?: string
	position?: { start: { offset?: number }; end: { offset?: number } }
	children?: HudHastNode[]
}

const JSON_UNICODE_HEX = /^[0-9a-f]{4}$/i

const HUD_SANITIZE_SCHEMA = {
	...defaultSchema,
	tagNames: [...(defaultSchema.tagNames ?? []), "file"],
	attributes: {
		...defaultSchema.attributes,
		file: ["src"],
	},
}

function decodeLiteralJsonUnicodeEscapes(value: string): string {
	let decoded = ""
	let index = 0

	while (index < value.length) {
		if (value[index] !== "\\") {
			decoded += value[index]
			index += 1
			continue
		}

		let slashEnd = index + 1
		while (value[slashEnd] === "\\") slashEnd += 1

		if (slashEnd - index !== 1) {
			decoded += value.slice(index, slashEnd)
			index = slashEnd
			continue
		}

		const hex = value.slice(index + 2, index + 6)
		if (value[index + 1] !== "u" || !JSON_UNICODE_HEX.test(hex)) {
			decoded += "\\"
			index += 1
			continue
		}

		const codeUnit = Number.parseInt(hex, 16)
		if (codeUnit >= 0xd800 && codeUnit <= 0xdbff) {
			const lowIndex = index + 6
			const lowHex = value.slice(lowIndex + 2, lowIndex + 6)
			const lowCodeUnit = Number.parseInt(lowHex, 16)
			if (
				value[lowIndex] === "\\" &&
				value[lowIndex + 1] === "u" &&
				JSON_UNICODE_HEX.test(lowHex) &&
				lowCodeUnit >= 0xdc00 &&
				lowCodeUnit <= 0xdfff
			) {
				decoded += String.fromCodePoint(
					0x10000 +
						((codeUnit - 0xd800) << 10) +
						(lowCodeUnit - 0xdc00),
				)
				index = lowIndex + 6
				continue
			}
		}

		if (codeUnit >= 0xd800 && codeUnit <= 0xdfff) {
			decoded += value.slice(index, index + 6)
		} else {
			decoded += String.fromCharCode(codeUnit)
		}
		index += 6
	}

	return decoded.replace(/\p{Cc}/gu, character =>
		"\t\n\r".includes(character)
			? character
			: `\\u${character.charCodeAt(0).toString(16).padStart(4, "0")}`,
	)
}

function decodeHudProseText(node: HudHastNode, source: string): void {
	if (node.tagName === "code" || node.tagName === "pre") return

	if (node.type === "text" && typeof node.value === "string") {
		let text = node.value
		if (text.includes("\ufffd") && node.position) {
			const original = source.slice(node.position.start.offset, node.position.end.offset)
			if (original.replaceAll("\0", "\ufffd") === text) text = original
		}
		node.value = decodeLiteralJsonUnicodeEscapes(text)
		return
	}

	for (const child of node.children ?? []) {
		decodeHudProseText(child, source)
	}
}

function rehypeDecodeHudUnicodeEscapes() {
	return (tree: HudHastNode, file: { toString(): string }) => decodeHudProseText(tree, file.toString())
}

const HUD_ALLOWED_ELEMENTS = [
	"p",
	"h1",
	"h2",
	"h3",
	"h4",
	"h5",
	"h6",
	"ul",
	"ol",
	"li",
	"code",
	"pre",
	"strong",
	"em",
	"del",
	"a",
	"blockquote",
	"hr",
	"br",
	"table",
	"thead",
	"tbody",
	"tr",
	"th",
	"td",
	"file",
	"img",
]

function toHubFilePath(src: string): string | null {
	const trimmed = src.trim()
	return trimmed.startsWith("/") ? null : joinHubPath(trimmed.split("/"))
}

function isExternalHttpUrl(href: string): boolean {
	try {
		const url = new URL(href)
		return url.protocol === "http:" || url.protocol === "https:"
	} catch {
		return false
	}
}

function transformHudLinkUrl(url: string, key: string, node: HudHastNode): string | null {
	if (node.tagName === "img" && key === "src") return resolveHudImageSource(url) ? url : null
	const trimmed = url.trim()

	if (!trimmed) {
		return null
	}

	if (isExternalHttpUrl(trimmed)) {
		return trimmed
	}

	return null
}

function opening(open: () => void) {
	return (event: MouseEvent<HTMLAnchorElement>) => {
		event.preventDefault()
		open()
	}
}

function HudFileLink({
	src,
	children,
}: {
	src?: string
	children?: ReactNode
}) {
	const path = src ? toHubFilePath(src) : null
	if (!path) {
		return <>{children}</>
	}

	return (
		<a
			className="agent-hud__markdown-link"
			href={path}
			onClick={opening(() => openHubFile(path))}>
			<HudImageLinkContext value={true}>{children}</HudImageLinkContext>
		</a>
	)
}

function HudParagraph({ children, node }: HudRendererProps) {
	const fileUrl = useContext(HubFileUrlContext)
	const content = node?.children?.filter(child => child.type !== "text" || child.value?.trim()) ?? []
	const items = content.filter(child => child.tagName !== "br")
	if (fileUrl && items.length && items.every(item => item.tagName === "img")) {
		const sources = items.flatMap(({ properties }) => {
			const path = chartPath(properties?.src ?? "")
			return path ? [{ url: fileUrl(path), alt: properties?.alt || "Chart" }] : []
		})
		if (sources.length === items.length) return <ChartGroup key={JSON.stringify(sources)} sources={sources} />
	}
	if (content[0]?.tagName === "img" && !items.slice(1).some(item => item.tagName === "img")) {
		const needsBreak = content.length > 1 && content[1].tagName !== "br"
		return <p className="agent-hud__markdown-p agent-hud__image-block">
			<span data-needs-break={needsBreak}>{children}</span>
		</p>
	}
	return <p className="agent-hud__markdown-p">{children}</p>
}

const HUD_MARKDOWN_COMPONENTS: Record<
	string,
	(props: HudRendererProps) => ReactNode
> = {
	img: ({ src, alt }) => <HudImage key={src} src={src} alt={alt} />,
	file: ({ children, src }) => (
		<HudFileLink src={src}>{children}</HudFileLink>
	),
	a: ({ children, href }) => {
		if (!href) return <>{children}</>

		return (
			<a
				className="agent-hud__markdown-link"
				href={href}
				onClick={opening(() => openExternalLink(href))}>
				<HudImageLinkContext value={true}>{children}</HudImageLinkContext>
			</a>
		)
	},
	p: HudParagraph,
	h1: ({ children }) => <h1 className="agent-hud__markdown-h1">{children}</h1>,
	h2: ({ children }) => <h2 className="agent-hud__markdown-h2">{children}</h2>,
	h3: ({ children }) => <h3 className="agent-hud__markdown-h3">{children}</h3>,
	h4: ({ children }) => <h4 className="agent-hud__markdown-h4">{children}</h4>,
	h5: ({ children }) => <h5 className="agent-hud__markdown-h4">{children}</h5>,
	h6: ({ children }) => <h6 className="agent-hud__markdown-h4">{children}</h6>,
	ul: ({ children }) => <ul className="agent-hud__markdown-ul">{children}</ul>,
	ol: ({ children }) => <ol className="agent-hud__markdown-ol">{children}</ol>,
	li: ({ children }) => <li>{children}</li>,
	code: ({ children, className }) =>
		className ? (
			<code className={className}>{children}</code>
		) : (
			<code className="agent-hud__markdown-inline-code">{children}</code>
		),
	pre: ({ children }) => (
		<pre className="agent-hud__markdown-pre">{children}</pre>
	),
	blockquote: ({ children }) => (
		<blockquote className="agent-hud__markdown-blockquote">
			{children}
		</blockquote>
	),
	table: ({ children }) => (
		<div className="agent-hud__markdown-table-scroll">
			<table className="agent-hud__markdown-table">{children}</table>
		</div>
	),
}

export function HudMarkdown({ children, className }: HudMarkdownProps) {
	const rootClassName = ["agent-hud__agent", "agent-hud__markdown", className]
		.filter(Boolean)
		.join(" ")
	return (
		<div className={rootClassName}>
			<ReactMarkdown
				remarkPlugins={[remarkGfm]}
				rehypePlugins={[
					rehypeRaw,
					[rehypeSanitize, HUD_SANITIZE_SCHEMA],
					rehypeDecodeHudUnicodeEscapes,
				]}
				allowedElements={HUD_ALLOWED_ELEMENTS}
				urlTransform={transformHudLinkUrl}
				components={HUD_MARKDOWN_COMPONENTS as never}>
				{children}
			</ReactMarkdown>
		</div>
	)
}
