import { bindings, defineConfig } from "cf/config";

export default defineConfig({
	worker: {
		name: "prismhz-web",
		compatibilityDate: "2026-12-15",
		entrypoint: "worker.js",
		observability: {
			enabled: true,
			traces: {
				enabled: true,
			},
		},
		assets: {
			htmlHandling: "auto-trailing-slash",
			runWorkerFirst: true,
		},
		domains: [
			"prismhz.dev",
			"www.prismhz.dev",
			"prismhz.com",
			"www.prismhz.com",
		],
		env: {
			ASSETS: bindings.assets(),
		},
	},
});
