import { portAvailable } from "../src/backend-controller.ts"

export async function freeApiPort(): Promise<number> {
	for (let attempt = 0; attempt < 100; attempt += 1) {
		const port = 20_000 + Math.floor(Math.random() * 10_000)
		if (await portAvailable(port)) {
			return port
		}
	}
	throw new Error("No free API port between 20000 and 29999.")
}
