type BannerField = { label: string; value: string }

type TerminalBannerProps = {
	agentName: string
	details: Record<string, string>
	title?: string
	revealChars?: number
}

export function bannerRevealText(
	agentName: string,
	details: Record<string, string>,
): string {
	return [agentName, ...Object.values(details)].join("\n")
}

function applyReveal(fields: BannerField[], revealChars: number): BannerField[] {
	let remaining = revealChars
	return fields.map((f) => {
		const shown = Math.max(0, Math.min(remaining, f.value.length))
		remaining -= f.value.length + 1
		return { ...f, value: f.value.slice(0, shown) }
	})
}

export function TerminalBanner({
	agentName,
	details,
	title = "NEW PROCESS",
	revealChars,
}: TerminalBannerProps) {
	const allFields: BannerField[] = [
		{ label: "agent", value: agentName },
		...Object.entries(details).map(([label, value]) => ({
			label,
			value,
		})),
	]
	const fields =
		revealChars !== undefined ? applyReveal(allFields, revealChars) : allFields

	return (
		<div
			className="term-banner"
			aria-label={`${title} — agent ${agentName}`}>
			<div className="term-banner-card">
				<div className="term-banner-card-title">
					<span className="term-msg-badge">
						<span className="term-msg-badge-label">{title}</span>
					</span>
				</div>
				<dl className="term-banner-card-body">
					{fields.map((f) => (
						<div
							key={f.label}
							className="term-banner-row">
							<dt className="term-banner-label">{f.label}</dt>
							<span
								className="term-banner-arrow"
								aria-hidden="true">
								▸
							</span>
							<dd className="term-banner-val">{f.value}</dd>
						</div>
					))}
				</dl>
			</div>
		</div>
	)
}
