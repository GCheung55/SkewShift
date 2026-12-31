import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { FirmwareTargetId } from "@/contracts/firmware";
import type { SkewProfileData } from "@/contracts/profiles";
import { FIRMWARE_TARGETS } from "@/lib/firmware";
import { FirmwareTab } from "@/page/FirmwareTab";

const DIAGONAL_PROFILE: SkewProfileData = {
  input_mode: "diagonal",
  measurements: {
    xy: { ac: 141.52, bd: 141.3, ad: 100.01 },
    xz: { ac: null, bd: null, ad: null },
    yz: { ac: null, bd: null, ad: null },
  },
  angles_deg: { xy: null, xz: null, yz: null },
  factors: { s_xy: 0.001556, s_xz: 0, s_yz: 0 },
  updated_at: "2026-12-01T00:00:00Z",
};

const ANGLE_PROFILE: SkewProfileData = {
  input_mode: "angle",
  measurements: {
    xy: { ac: 141.52, bd: 141.3, ad: 100.01 },
    xz: { ac: null, bd: null, ad: null },
    yz: { ac: null, bd: null, ad: null },
  },
  angles_deg: { xy: 0.1, xz: -0.05, yz: 0.02 },
  factors: { s_xy: 0.001745, s_xz: -0.000873, s_yz: 0.000349 },
  updated_at: "2026-12-01T00:00:00Z",
};

const ZERO_PROFILE: SkewProfileData = {
  input_mode: "diagonal",
  measurements: {
    xy: { ac: null, bd: null, ad: null },
    xz: { ac: null, bd: null, ad: null },
    yz: { ac: null, bd: null, ad: null },
  },
  angles_deg: { xy: null, xz: null, yz: null },
  factors: { s_xy: 0, s_xz: 0, s_yz: 0 },
  updated_at: "2026-12-01T00:00:00Z",
};

function assertDisclaimerPresentAndNonDismissible(html: string) {
  expect(html).toContain('data-testid="firmware-risk-disclaimer"');
  const startIdx = html.indexOf('data-testid="firmware-risk-disclaimer"');
  expect(startIdx).toBeGreaterThan(-1);
  const tagStart = html.lastIndexOf("<div", startIdx);
  const disclaimerEnd = html.indexOf("</div></div>", startIdx);
  expect(tagStart).toBeGreaterThan(-1);
  expect(disclaimerEnd).toBeGreaterThan(startIdx);
  const disclaimerHtml = html.slice(tagStart, disclaimerEnd + 12);

  expect(disclaimerHtml).toContain('role="alert"');
  expect(disclaimerHtml).toContain("at your own risk");
  expect(disclaimerHtml).toContain(
    "assumes no responsibility or liability for printer behavior or damage",
  );
  expect(disclaimerHtml).toContain("official vendor documentation");
  expect(disclaimerHtml).not.toMatch(/<button\b/i);
  expect(disclaimerHtml).not.toMatch(/dismiss|close/i);
}

function assertNoForbiddenMarkup(html: string) {
  expect(html).not.toMatch(/<a\b/i);
  expect(html).not.toContain('target="_blank"');
  expect(html).not.toMatch(/\bshadow-/);
}

describe("FirmwareTab", () => {
  it.each(
    FIRMWARE_TARGETS,
  )("renders non-dismissible risk disclaimer and no forbidden links for %s with a saved profile", (target: FirmwareTargetId) => {
    const html = renderToStaticMarkup(
      <FirmwareTab
        profiles={{ "X1C-Workshop": DIAGONAL_PROFILE }}
        selectedProfileName="X1C-Workshop"
        initialTarget={target}
      />,
    );

    assertDisclaimerPresentAndNonDismissible(html);
    assertNoForbiddenMarkup(html);
    expect(html).toContain('data-slot="copyable-url-row"');
    expect(html).toContain(`aria-pressed="true"`);
  });

  it.each(
    FIRMWARE_TARGETS,
  )("renders non-dismissible risk disclaimer and zero-skew fallback for %s when profiles are empty", (target: FirmwareTargetId) => {
    const html = renderToStaticMarkup(
      <FirmwareTab profiles={{}} initialTarget={target} />,
    );

    assertDisclaimerPresentAndNonDismissible(html);
    assertNoForbiddenMarkup(html);
    expect(html).toContain('data-testid="firmware-empty-profiles"');
    expect(html).toContain("No active skew");
    expect(html).toContain('data-slot="copyable-url-row"');

    if (target === "klipper") {
      expect(html).toContain("SET_SKEW CLEAR=1");
      expect(html).toContain("Documented");
    } else if (target === "reprapfirmware") {
      expect(html).toContain("M556 S100 X0 Y0 Z0");
      expect(html).toContain("Documented");
    } else if (target === "marlin") {
      expect(html).toContain("M852 I0 J0 K0");
      expect(html).toContain("Compile-gated");
    } else {
      expect(html).toContain("Manual-only");
      expect(html).toContain('data-testid="firmware-manual-only-note"');
      expect(html).not.toContain('data-testid="firmware-command-block"');
      expect(html).not.toContain("Copy Commands");
    }
  });

  it("renders raw Klipper diagonal command without synthesized-diagonals note in diagonal mode", () => {
    const html = renderToStaticMarkup(
      <FirmwareTab
        profiles={{ "X1C-Workshop": DIAGONAL_PROFILE }}
        selectedProfileName="X1C-Workshop"
        initialTarget="klipper"
      />,
    );

    expect(html).toContain("SET_SKEW XY=141.520,141.300,100.010");
    expect(html).toContain("SKEW_PROFILE SAVE=my_skew_profile");
    expect(html).toContain("Documented");
    expect(html).toContain("Copy Commands");
    expect(html).toContain('role="status"');
    expect(html).toContain('aria-live="polite"');
    expect(html).toContain("https://www.klipper3d.org/Skew_Correction.html");
    expect(html).toContain('id="firmware-doc-klipper-0"');
    expect(html).toContain(
      '<h4 class="text-[13px] font-semibold leading-[18px] text-foreground">Official Documentation</h4>',
    );
    expect(html).not.toContain(
      'data-testid="firmware-synthesized-diagonals-note"',
    );
    expect(html).toContain('data-testid="firmware-active-planes"');
    expect(html).toContain(">xy<");
  });

  it("renders synthesized-diagonals notice in angle mode and shows all three active plane badges", () => {
    const html = renderToStaticMarkup(
      <FirmwareTab
        profiles={{ "Voron-2.4": ANGLE_PROFILE }}
        selectedProfileName="Voron-2.4"
        initialTarget="klipper"
      />,
    );

    expect(html).toContain('data-testid="firmware-synthesized-diagonals-note"');
    expect(html).toContain(
      "100 mm virtual diagonals were synthesized from skew factors because raw diagonal measurements were not used for one or more active planes.",
    );
    expect(html).toContain(">xy<");
    expect(html).toContain(">xz<");
    expect(html).toContain(">yz<");
  });

  it("renders RepRapFirmware M556 output with documented badge and official URL", () => {
    const html = renderToStaticMarkup(
      <FirmwareTab
        profiles={{ "Voron-2.4": ANGLE_PROFILE }}
        selectedProfileName="Voron-2.4"
        initialTarget="reprapfirmware"
      />,
    );

    expect(html).toContain("RepRapFirmware");
    expect(html).toContain("Documented");
    expect(html).toContain(
      `M556 S100 X${(ANGLE_PROFILE.factors.s_xy * 100).toFixed(3)} Y${(ANGLE_PROFILE.factors.s_yz * 100).toFixed(3)} Z${(ANGLE_PROFILE.factors.s_xz * 100).toFixed(3)}`,
    );
    expect(html).toContain(
      "https://docs.duet3d.com/User_manual/Reference/Gcodes#m556-axis-compensation",
    );
    expect(html).not.toContain(
      'data-testid="firmware-synthesized-diagonals-note"',
    );
  });

  it("renders Marlin M852 output with compile-gated badge and official URL", () => {
    const html = renderToStaticMarkup(
      <FirmwareTab
        profiles={{ "Voron-2.4": ANGLE_PROFILE }}
        selectedProfileName="Voron-2.4"
        initialTarget="marlin"
      />,
    );

    expect(html).toContain("Marlin");
    expect(html).toContain("Compile-gated");
    expect(html).toContain("M852 I0.001745 J-0.000873 K0.000349");
    expect(html).toContain("SKEW_CORRECTION_FOR_Z");
    expect(html).toContain("https://marlinfw.org/docs/gcode/M852.html");
  });

  it("renders Bambu Lab manual-only note without an empty command block", () => {
    const html = renderToStaticMarkup(
      <FirmwareTab
        profiles={{ "X1C-Workshop": DIAGONAL_PROFILE }}
        selectedProfileName="X1C-Workshop"
        initialTarget="bambu_lab"
      />,
    );

    expect(html).toContain("Bambu Lab");
    expect(html).toContain("Manual-only");
    expect(html).toContain('data-testid="firmware-manual-only-note"');
    expect(html).toContain("M1005");
    expect(html).toContain(
      "https://wiki.bambulab.com/en/general/printer-calibration",
    );
    expect(html).not.toContain('data-testid="firmware-command-block"');
    expect(html).not.toContain("Copy Commands");
  });

  it("renders synthesized-diagonals notice for partial diagonal profiles missing raw measurements on an active plane", () => {
    const partialDiagonalProfile: SkewProfileData = {
      ...DIAGONAL_PROFILE,
      factors: { s_xy: 0.001556, s_xz: 0.001, s_yz: 0 },
    };

    const html = renderToStaticMarkup(
      <FirmwareTab
        profiles={{ "Partial-Diag": partialDiagonalProfile }}
        selectedProfileName="Partial-Diag"
        initialTarget="klipper"
      />,
    );

    expect(html).toContain('data-testid="firmware-synthesized-diagonals-note"');
    expect(html).toContain(
      "raw diagonal measurements were not used for one or more active planes",
    );
    expect(html).not.toContain(
      "lucide-info mt-0.5 h-4 w-4 shrink-0 text-primary",
    );
    expect(html).toContain(
      "lucide-info mt-0.5 h-4 w-4 shrink-0 text-foreground",
    );
  });

  it("selects first sorted profile when selectedProfileName is missing and handles zero-skew badge", () => {
    const html = renderToStaticMarkup(
      <FirmwareTab
        profiles={{
          "Z-Profile": DIAGONAL_PROFILE,
          "A-Zero": ZERO_PROFILE,
        }}
        selectedProfileName="Deleted-Profile"
        initialTarget="klipper"
      />,
    );

    expect(html).toContain("A-Zero");
    expect(html).toContain("No active skew");
    expect(html).toContain("SET_SKEW CLEAR=1");
  });
});
