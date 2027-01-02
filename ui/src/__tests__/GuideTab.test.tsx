import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { GuideTab } from "@/page/GuideTab";

const ALL_SECTION_TITLES = [
  "XY Frame",
  "XZ / YZ Corner Triad",
  "Full 3-Plane Calibration",
  "Profiles, Naming &amp; Collision Rules",
  "Activating SkewShift in Global &amp; Preset Config",
  "Double-Compensation Warning &amp; Firmware Coexistence",
  "Official Firmware Documentation",
];

function assertNoForbiddenMarkup(html: string) {
  expect(html).not.toMatch(/<a\b/i);
  expect(html).not.toContain('target="_blank"');
  expect(html).not.toMatch(/\bshadow-/);
}

describe("GuideTab", () => {
  it("renders all seven accordion sections and expands calibrate-xy by default when uncontrolled", () => {
    const html = renderToStaticMarkup(<GuideTab />);

    for (const title of ALL_SECTION_TITLES) {
      expect(html).toContain(title);
    }
    expect(html).toContain("calibration_xy_100mm.stl");
    expect(html).toContain("AB = AD = 0.5 * sqrt(AC² + BD²)");
    expect(html).toContain('role="note"');
    expect(html).toContain('role="img"');
    expect(html).toContain('data-state="open"');
    expect(html).not.toContain("calibration_xyz_80mm.stl");
    assertNoForbiddenMarkup(html);
  });

  it("expands calibrate-xy with corrected A/D/B/C corner mapping and inline SVG diagram", () => {
    const html = renderToStaticMarkup(<GuideTab openSection="calibrate-xy" />);

    expect(html).toContain("calibration_xy_100mm.stl");
    expect(html).toContain("elephant&#x27;s foot");
    expect(html).toContain("(front-right along");
    expect(html).toContain("(back-left along");
    expect(html).toContain("AC");
    expect(html).toContain("BD");
    expect(html).toContain("equal legs");
    expect(html).toContain('role="img"');
    expect(html).toContain("var(--ss-brand-cyan)");
    expect(html).toContain("var(--ss-brand-emerald)");
    assertNoForbiddenMarkup(html);
  });

  it("expands calibrate-xz-yz with 80 mm support-free corner triad and inline SVG diagram", () => {
    const html = renderToStaticMarkup(
      <GuideTab openSection="calibrate-xz-yz" />,
    );

    expect(html).toContain("calibration_xyz_80mm.stl");
    expect(html).toContain("no supports required");
    expect(html).toContain("45° pointed-roof");
    expect(html).toContain('role="img"');
    expect(html).not.toContain("AB = AD = 0.5 * sqrt(AC² + BD²)");
    assertNoForbiddenMarkup(html);
  });

  it("expands calibrate-3plane with 80 mm triad, optional 100 mm XY pairing, and external tools note", () => {
    const html = renderToStaticMarkup(
      <GuideTab openSection="calibrate-3plane" />,
    );

    expect(html).toContain("calibration_xy_100mm.stl");
    expect(html).toContain("calibration_xyz_80mm.stl");
    expect(html).toContain("CaliLantern");
    expect(html).toContain("3-axis shear compensation");
    assertNoForbiddenMarkup(html);
  });

  it("expands profile-crud with collision, copy-suffix, dirty-state, and delete details", () => {
    const html = renderToStaticMarkup(<GuideTab openSection="profile-crud" />);

    expect(html).toContain("unique case-insensitively");
    expect(html).toContain("Save Changes (Overwrite)");
    expect(html).toContain("Save as New Copy");
    expect(html).toContain("(Copy)");
    expect(html).toContain("(Copy 2)");
    expect(html).toContain("dirty-state confirmation dialog");
    expect(html).toContain("permanent-removal confirmation");
    expect(html).toContain("RecoverableError");
    assertNoForbiddenMarkup(html);
  });

  it("expands preset-activation with slicing_pipeline_plugin and legacy post_process_plugin note", () => {
    const html = renderToStaticMarkup(
      <GuideTab openSection="preset-activation" />,
    );

    expect(html).toContain("slicing_pipeline_plugin");
    expect(html).toContain("initial-spec.md");
    expect(html).toContain("post_process_plugin");
    expect(html).toContain("Global default:");
    expect(html).toContain("Preset override:");
    expect(html).toContain("Reset Preset Override:");
    assertNoForbiddenMarkup(html);
  });

  it("expands double-compensation with command list, preamble blocking, and coexistence flag", () => {
    const html = renderToStaticMarkup(
      <GuideTab openSection="double-compensation" />,
    );

    expect(html).toContain("SET_SKEW");
    expect(html).toContain("M852");
    expect(html).toContain("M556");
    expect(html).toContain("M1005");
    expect(html).toContain("SKEW_PROFILE");
    expect(html).toContain("allow_firmware_skew_coexistence");
    expect(html).toContain("Advanced Post-Processor Settings");
    assertNoForbiddenMarkup(html);
  });

  it("expands official-docs with all four vendor URLs rendered via CopyableUrlRow and zero anchor tags", () => {
    const html = renderToStaticMarkup(<GuideTab openSection="official-docs" />);

    const rowMatches = html.match(/data-slot="copyable-url-row"/g) ?? [];
    expect(rowMatches).toHaveLength(4);
    expect(html).toContain("https://www.klipper3d.org/Skew_Correction.html");
    expect(html).toContain('id="guide-doc-klipper-0"');
    expect(html).toContain(
      "https://docs.duet3d.com/User_manual/Reference/Gcodes#m556-axis-compensation",
    );
    expect(html).toContain("https://marlinfw.org/docs/gcode/M852.html");
    expect(html).toContain(
      "https://wiki.bambulab.com/en/general/printer-calibration",
    );
    assertNoForbiddenMarkup(html);
  });

  it("collapses all sections when controlled openSection is empty", () => {
    const html = renderToStaticMarkup(<GuideTab openSection="" />);

    expect(html).not.toContain('data-state="open"');
    for (const title of ALL_SECTION_TITLES) {
      expect(html).toContain(title);
    }
    assertNoForbiddenMarkup(html);
  });
});
