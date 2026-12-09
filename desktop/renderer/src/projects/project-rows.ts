export enum ProjectStatus {
	Running = "running",
	AwaitingUserInput = "awaiting_user_input",
	Opening = "opening",
	Cancelling = "cancelling",
	Syncing = "syncing",
	Deleting = "deleting",
	Dormant = "dormant",
	Archived = "archived",
}

export type ProjectRow = {
	slug: string
	status: ProjectStatus
	runId: string | null
	createdAt: number | null
}

export function isActiveRunStatus(status: ProjectStatus): boolean {
	return (
		status === ProjectStatus.Running ||
		status === ProjectStatus.AwaitingUserInput
	)
}

export function markProjectsCancelling(
	rows: ProjectRow[],
	slugs: Iterable<string>,
): ProjectRow[] {
	const targets = new Set(slugs)
	if (targets.size === 0) return rows
	return rows.map((row) =>
		targets.has(row.slug) ? { ...row, status: ProjectStatus.Cancelling } : row,
	)
}

export function markProjectOpening(
	rows: ProjectRow[],
	slug: string | null,
): ProjectRow[] {
	if (!slug) return rows
	return rows.map((row) =>
		row.slug === slug ? { ...row, status: ProjectStatus.Opening } : row,
	)
}

export function markProjectsDeleting(
	rows: ProjectRow[],
	slugs: Iterable<string>,
): ProjectRow[] {
	const targets = new Set(slugs)
	if (targets.size === 0) return rows
	return rows.map((row) =>
		targets.has(row.slug) ? { ...row, status: ProjectStatus.Deleting } : row,
	)
}
