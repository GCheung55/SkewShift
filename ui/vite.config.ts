import { fileURLToPath, URL } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import browserslist from "browserslist";
import { browserslistToTargets, Features } from "lightningcss";
import { viteSingleFile } from "vite-plugin-singlefile";
import { defineConfig } from "vitest/config";

const rawTarget = process.env.BUILD_TARGET ?? "page";
if (rawTarget !== "page" && rawTarget !== "config") {
  throw new Error(
    `Invalid BUILD_TARGET "${rawTarget}". Expected "page" or "config".`,
  );
}
const buildTarget = rawTarget;

const lightningTargets = browserslistToTargets(
  browserslist(["chrome >= 111", "safari >= 16.4"]),
);

export default defineConfig({
  plugins: [tailwindcss(), viteSingleFile()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  css: {
    transformer: "lightningcss",
    lightningcss: {
      targets: lightningTargets,
      exclude: Features.LightDark,
    },
  },
  build: {
    target: ["chrome111", "safari16.4"],
    cssTarget: ["chrome111", "safari16.4"],
    outDir: `dist-${buildTarget}`,
    emptyOutDir: true,
    cssCodeSplit: false,
    sourcemap: false,
    assetsInlineLimit: 100_000_000,
    cssMinify: "lightningcss",
    rollupOptions: {
      input: fileURLToPath(new URL(`./${buildTarget}.html`, import.meta.url)),
    },
  },
  test: {
    environment: "node",
    coverage: {
      provider: "v8",
      include: ["src/lib/**/*.ts"],
      reporter: ["text", "lcov"],
      thresholds: {
        branches: 90,
      },
    },
  },
});
