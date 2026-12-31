import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { CopyableUrlRow } from "@/components/CopyableUrlRow";

describe("CopyableUrlRow", () => {
  it("renders a read-only input, associated label, Copy URL button, live status, and zero anchor tags", () => {
    const url = "https://www.klipper3d.org/Skew_Correction.html";
    const html = renderToStaticMarkup(
      <CopyableUrlRow
        id="klipper-docs"
        label="Klipper Skew Correction Documentation"
        url={url}
      />,
    );

    expect(html).toContain('data-slot="copyable-url-row"');
    expect(html).toContain('for="klipper-docs"');
    expect(html).toContain('id="klipper-docs"');
    expect(html).toContain('type="text"');
    expect(html).toMatch(/\breadonly\b/i);
    expect(html).toContain(`value="${url}"`);
    expect(html).toContain('aria-describedby="klipper-docs-status"');
    expect(html).toContain('id="klipper-docs-status"');
    expect(html).toContain('role="status"');
    expect(html).toContain('aria-live="polite"');
    expect(html).toContain("Copy URL");
    expect(html).not.toMatch(/<a\b/i);
    expect(html).not.toContain('target="_blank"');
  });

  it("generates a unique linked id when id prop is omitted", () => {
    const html = renderToStaticMarkup(
      <CopyableUrlRow
        label="Marlin M852 Docs"
        url="https://marlinfw.org/docs/gcode/M852.html"
      />,
    );

    const forMatch = html.match(/for="([^"]+)"/);
    expect(forMatch).not.toBeNull();
    const generatedId = forMatch?.[1] ?? "";
    expect(html).toContain(`id="${generatedId}"`);
    expect(html).toContain(`aria-describedby="${generatedId}-status"`);
    expect(html).not.toMatch(/<a\b/i);
  });
});
