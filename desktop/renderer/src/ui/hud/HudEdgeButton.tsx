import type { ComponentPropsWithRef } from "react"

const variants = {
	toggle: "agent-hud__corner-control agent-hud__edge-toggle",
	icon: "agent-hud__copy-text",
	arrow: "agent-hud__layout-direction",
} as const

type HudEdgeButtonProps = ComponentPropsWithRef<"button"> & {
	variant: keyof typeof variants
}

export function HudEdgeButton({ variant, type = "button", className = "", ...props }: HudEdgeButtonProps) {
	return (
		<button
			{...props}
			type={type}
			className={`${variants[variant]} ${className}`.trim()}
		/>
	)
}
