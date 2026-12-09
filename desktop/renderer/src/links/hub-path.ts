export const hasControlCharacter = (value: string): boolean =>
	Array.from(value).some(char => char < " " || char === "\u007f")

export function joinHubPath(segments: readonly string[]): string | null {
	const safe = segments.every(segment =>
		segment && segment !== "." && segment !== ".." && !/[/\\]/.test(segment) && !hasControlCharacter(segment))
	return safe ? segments.join("/") : null
}
