type DisplayArtName =
	| "robozium"
	| "start"
	| "start-here"
	| "launch"
	| "new-project"
	| "create-project"
	| "cancel"
	| "back"
	| "open"
	| "update"
	| "check-now"
	| "checking"

const labels: Record<DisplayArtName, string> = {
	robozium: "ROBOZIUM",
	start: "START",
	"start-here": "Start Here",
	launch: "Launch",
	"new-project": "New Project",
	"create-project": "Create Project",
	cancel: "Cancel",
	back: "Back",
	open: "Open",
	update: "Update",
	"check-now": "Check Now",
	checking: "Checking…",
}

export function DisplayArt({
	name,
	label = labels[name],
	decorative = false,
}: {
	name: DisplayArtName
	label?: string
	decorative?: boolean
}) {
	return (
		<>
			<span className={`display-art display-art--${name}`} aria-hidden="true" />
			{!decorative && <span className="sr-only">{label}</span>}
		</>
	)
}
