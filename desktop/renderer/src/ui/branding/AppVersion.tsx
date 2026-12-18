import { useEffect, useState, type ReactNode } from "react"
import { versionGlyphs } from "./version-glyphs"

const LETTER_GAP = 190
const CAP_HEIGHT = 704

export function AppVersion(): ReactNode {
	const [version, setVersion] = useState<string | null>(null)

	useEffect(() => {
		const readVersion = async () => setVersion(await window.robozium.getVersion())
		void readVersion()
	}, [])

	if (version === null) return <span className="app-version" />

	const label = `V${version}`
	const letters: ReactNode[] = []
	let width = 0
	for (const [index, character] of Array.from(label).entries()) {
		const glyph = versionGlyphs[character]
		if (index > 0) width += LETTER_GAP
		letters.push(<path key={index} transform={`translate(${width} ${CAP_HEIGHT})`} d={glyph.path} />)
		width += glyph.width
	}

	return (
		<span className="app-version">
			<svg viewBox={`0 0 ${width} ${CAP_HEIGHT}`} aria-hidden="true">{letters}</svg>
			<span className="sr-only">{label}</span>
		</span>
	)
}
