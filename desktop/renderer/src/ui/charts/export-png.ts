function drawLabel(context: CanvasRenderingContext2D, text: Text) {
	const style = getComputedStyle(text.parentElement!)
	context.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`
	context.fillStyle = style.color
	context.textBaseline = "middle"
	context.textAlign = "left"
	context.direction = style.direction === "rtl" ? "rtl" : "ltr"
	const range = document.createRange()
	let start = 0
	function drawLine(end: number) {
		range.setStart(text, start)
		range.setEnd(text, end)
		const box = range.getBoundingClientRect()
		context.fillText(range.toString().trimEnd(), box.left, box.top + box.height / 2)
		start = end
	}

	range.selectNodeContents(text)
	if (range.getClientRects().length > 1) {
		let middle = Infinity
		for (const { index, segment } of new Intl.Segmenter().segment(text.data)) {
			range.setStart(text, index)
			range.setEnd(text, index + segment.length)
			const box = range.getBoundingClientRect()
			if (!box.height) continue
			if (box.top > middle) drawLine(index)
			middle = box.top + box.height / 2
		}
	}
	drawLine(text.length)
}

async function drawTrend(context: CanvasRenderingContext2D, svg: SVGSVGElement) {
	const box = svg.getBoundingClientRect()
	const copy = svg.cloneNode(true) as SVGSVGElement
	const nodes = svg.querySelectorAll("*")
	copy.querySelectorAll("*").forEach((node, i) => {
		const style = getComputedStyle(nodes[i])
		node.setAttribute("fill", style.fill)
		node.setAttribute("stroke", style.stroke)
	})
	copy.querySelectorAll("text").forEach(node => node.remove())
	const xml = new XMLSerializer().serializeToString(copy)
	const url = URL.createObjectURL(new Blob([xml], { type: "image/svg+xml" }))
	try {
		const image = new Image()
		image.src = url
		await image.decode()
		context.drawImage(image, box.left, box.top, box.width, box.height)
	} finally {
		URL.revokeObjectURL(url)
	}
}

export async function chartPng(figure: HTMLElement): Promise<Uint8Array> {
	await document.fonts.ready
	const box = figure.getBoundingClientRect()
	const scale = Math.min(2, 8192 / Math.max(box.width, box.height), Math.sqrt(16_000_000 / (box.width * box.height)))
	const canvas = document.createElement("canvas")
	canvas.width = Math.ceil(box.width * scale)
	canvas.height = Math.ceil(box.height * scale)
	const context = canvas.getContext("2d")!
	context.scale(scale, scale)
	context.translate(-box.left, -box.top)
	context.fillStyle = getComputedStyle(figure).backgroundColor
	context.fillRect(box.left, box.top, box.width, box.height)
	for (const element of figure.querySelectorAll(".chart-track, .chart-track span, .chart-key span:first-child")) {
		const rect = element.getBoundingClientRect()
		context.fillStyle = getComputedStyle(element).backgroundColor
		context.fillRect(rect.left, rect.top, rect.width, rect.height)
	}
	const walker = document.createTreeWalker(figure, NodeFilter.SHOW_TEXT)
	for (let node = walker.nextNode(); node; node = walker.nextNode()) {
		if (node instanceof Text && node.data.trim()) drawLabel(context, node)
	}
	const svg = figure.querySelector<SVGSVGElement>(".chart-trend svg")
	if (figure.querySelector(".chart-trend") && !svg) throw new Error("Wait for the chart to load.")
	if (svg) await drawTrend(context, svg)
	const png = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve))
	if (!png) throw new Error("Could not encode chart.")
	return new Uint8Array(await png.arrayBuffer())
}
