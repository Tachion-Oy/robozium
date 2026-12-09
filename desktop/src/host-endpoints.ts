import { lstatSync, unlinkSync } from "node:fs"
import net from "node:net"

export type EndpointDeclaration = { type: string } & Readonly<Record<string, unknown>>

export interface EndpointContext {
	hostPath(containerPath: string): string
	containerEnvironment: Readonly<Record<string, string>>
}

export interface EndpointType {
	resolve(declaration: EndpointDeclaration, context: EndpointContext): string
	answers(address: string): Promise<boolean>
	clear(address: string): Promise<boolean>
}

function socketAnswers(address: string): Promise<boolean> {
	return new Promise(resolve => {
		const connection = net.createConnection(address)
		connection.setTimeout(1000)
		connection.once("connect", () => { resolve(true); connection.resume().end() })
		connection.once("timeout", () => { connection.destroy(); resolve(false) })
		connection.once("error", () => resolve(false))
	})
}

const unixSocket: EndpointType = {
	resolve(declaration, context) {
		const variable = declaration.variable
		const containerPath = typeof variable === "string" ? context.containerEnvironment[variable] : undefined
		if (!containerPath) throw new Error("A unix-socket endpoint names the API environment variable holding its path.")
		return context.hostPath(containerPath)
	},
	answers: socketAnswers,
	async clear(address) {
		let entry
		try {
			entry = lstatSync(address)
		} catch {
			return true
		}
		if (!entry.isSocket()) throw new Error(`${address} is not a socket. Remove it, then retry.`)
		if (await socketAnswers(address)) return false
		unlinkSync(address)
		return true
	},
}

const endpointTypes: Readonly<Record<string, EndpointType>> = { "unix-socket": unixSocket }

export function endpointType(type: string): EndpointType {
	const endpoint = endpointTypes[type]
	if (!endpoint) throw new Error(`Unknown host service endpoint type ${type}.`)
	return endpoint
}
