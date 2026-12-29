import { dialog, nativeImage, type BrowserWindow } from "electron"
import { constants } from "node:fs"
import { writeFile } from "node:fs/promises"

const pngHeader = Buffer.from("89504e470d0a1a0a0000000d49484452", "hex")

function validatedPng(bytes: unknown): Buffer {
	if (!(bytes instanceof Uint8Array) || bytes.byteLength < 24 || bytes.byteLength > 16 * 1024 * 1024 ||
		!pngHeader.equals(bytes.subarray(0, pngHeader.length))) {
		throw new TypeError("Invalid chart PNG.")
	}
	const data = Buffer.from(bytes.buffer, bytes.byteOffset, bytes.byteLength)
	const width = data.readUInt32BE(16)
	const height = data.readUInt32BE(20)
	if (!width || !height || width > 8192 || height > 8192 || width * height > 17_000_000) {
		throw new TypeError("Invalid chart dimensions.")
	}
	const image = nativeImage.createFromBuffer(data)
	if (image.isEmpty()) throw new TypeError("Invalid chart PNG.")
	return image.toPNG()
}

export async function saveChartPng(window: BrowserWindow, bytes: unknown): Promise<void> {
	const png = validatedPng(bytes)
	const { canceled, filePath } = await dialog.showSaveDialog(window, {
		title: "Export chart", defaultPath: "evaluation.png",
		filters: [{ name: "PNG image", extensions: ["png"] }],
		properties: ["showOverwriteConfirmation"],
	})
	if (canceled) return
	if (!filePath.toLowerCase().endsWith(".png")) throw new Error("Choose a filename ending in .png.")
	await writeFile(filePath, png, {
		mode: 0o600,
		flag: constants.O_CREAT | constants.O_WRONLY | constants.O_TRUNC | constants.O_NOFOLLOW,
	})
}
