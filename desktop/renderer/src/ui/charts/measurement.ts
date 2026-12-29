export function measurement(value: number | null | undefined): string {
	if (value === undefined) return "—"
	if (value === null) return "N/A"
	return String(value)
}
