async function writeZoom(): Promise<void> {
	try {
		const zoom = await window.robozium.getZoom()
		document.documentElement.style.setProperty("--zoom", String(zoom.factor))
	} catch {}
}

/** Set --zoom now and keep it current: a zoom change resizes the page. */
export function trackZoom(): void {
	void writeZoom()
	window.addEventListener("resize", () => {
		void writeZoom()
	})
}
