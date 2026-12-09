import path from "node:path"
import { defineConfig } from "vite"
import packageJson from "./package.json" with { type: "json" }

export default defineConfig({
	root: import.meta.dirname,
	build: {
		ssr: path.join(import.meta.dirname, "src/main.ts"),
		outDir: path.join(import.meta.dirname, path.dirname(packageJson.main)),
		emptyOutDir: false,
		minify: false,
		rollupOptions: { output: { entryFileNames: path.basename(packageJson.main), format: "es" } },
	},
	ssr: { noExternal: true, external: ["electron"] },
})
