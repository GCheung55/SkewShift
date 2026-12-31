import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const uiDir = path.dirname(fileURLToPath(import.meta.url));
const distDir = path.resolve(uiDir, "..", "src", "skewshift", "ui");
const viteBin = path.join(uiDir, "node_modules", "vite", "bin", "vite.js");
const CONFIG_PLACEHOLDER = "__SKEWSHIFT_INITIAL_CONFIG__";
const TARGETS = ["page", "config"];

function normalizeLineEndings(content) {
  return content.replace(/\r\n?/g, "\n");
}

function buildTarget(target) {
  const tempDir = path.join(uiDir, `dist-${target}`);
  const tempHtmlPath = path.join(tempDir, `${target}.html`);
  const outputPath = path.join(distDir, `${target}.html`);

  try {
    const result = spawnSync(process.execPath, [viteBin, "build"], {
      cwd: uiDir,
      stdio: "inherit",
      env: {
        ...process.env,
        BUILD_TARGET: target,
      },
    });

    if (result.error) {
      throw result.error;
    }
    if (result.status !== 0) {
      throw new Error(
        `Vite build failed for target "${target}" with exit code ${result.status}.`,
      );
    }
    if (!fs.existsSync(tempHtmlPath)) {
      throw new Error(
        `Expected build artifact not found: ${path.relative(uiDir, tempHtmlPath)}`,
      );
    }

    const html = normalizeLineEndings(fs.readFileSync(tempHtmlPath, "utf8"));
    if (target === "config" && !html.includes(CONFIG_PLACEHOLDER)) {
      throw new Error(
        `Built config.html is missing required placeholder "${CONFIG_PLACEHOLDER}".`,
      );
    }

    fs.mkdirSync(distDir, { recursive: true });
    fs.writeFileSync(outputPath, html, "utf8");
  } finally {
    fs.rmSync(tempDir, { recursive: true, force: true });
  }
}

for (const target of TARGETS) {
  buildTarget(target);
}
