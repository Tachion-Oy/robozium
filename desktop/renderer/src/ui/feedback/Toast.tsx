import { useEffect, useId } from "react"
import { holdToast, releaseToast, type PersistentToastOptions } from "../../feedback/notices"

export function Toast(props: PersistentToastOptions): null {
	const owner = useId()
	useEffect(() => holdToast(owner, props))
	useEffect(() => () => releaseToast(owner), [owner])
	return null
}
