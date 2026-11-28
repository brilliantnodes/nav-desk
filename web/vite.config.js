import { defineConfig } from "vite";

// Static site, built into ../docs for GitHub Pages. ../docs also holds the notice pages
// and the custom-domain file, so the build must not empty it.
export default defineConfig({
  base: "./",
  build: { outDir: "../docs", emptyOutDir: false, target: "es2022", rollupOptions: { input: { main: "index.html" } } },
});
