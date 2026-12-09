const ROW_ZOOM = 1.4

function writeScreenRow(): void {
	const ratio = window.devicePixelRatio
	const pixels = Math.max(1, Math.round(ratio / ROW_ZOOM))
	document.documentElement.style.setProperty("--screen-row", `${pixels / ratio}px`)
}

export function trackScreenRow(): void {
	writeScreenRow()
	window.addEventListener("resize", writeScreenRow)
}
