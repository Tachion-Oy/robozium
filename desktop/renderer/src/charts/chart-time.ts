interface UtcTick {
	seconds: string
	microseconds: string
}

function splitTimestamp(timestamp: string): UtcTick {
	const [seconds, fraction = ""] = timestamp.slice(0, -1).split(".")
	return { seconds, microseconds: fraction.padEnd(6, "0") }
}

export function utcSortKey(timestamp: string): string {
	const { seconds, microseconds } = splitTimestamp(timestamp)
	return seconds + microseconds
}

export function relativeMilliseconds(dates: string[]): number[] {
	const ticks = dates.map(splitTimestamp)
	const start = Date.parse(ticks[0].seconds + "Z")
	return ticks.map(({ seconds, microseconds }) => {
		const elapsed = Date.parse(seconds + "Z") - start
		return elapsed + Number(microseconds) / 1000
	})
}
