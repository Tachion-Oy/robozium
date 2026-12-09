import { z } from "zod"
import { ApiError } from "./client"

z.config({ jitless: true })

export const nonBlank = z.string().refine(text => text.trim() !== "")

export const orNull = <T>(schema: z.ZodType<T>): z.ZodType<T | null> => schema.nullish().transform(value => value ?? null)

export function parsePayload<T>(schema: z.ZodType<T>, value: unknown, message: string): T {
	const result = schema.safeParse(value)
	if (!result.success) throw new ApiError("malformed", message)
	return result.data
}
