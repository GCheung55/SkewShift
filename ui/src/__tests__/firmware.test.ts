import { describe, expect, it } from "vitest";
import type { SkewProfileData } from "../contracts/profiles";
import {
  FIRMWARE_TARGETS,
  generateAllFirmwareCommands,
  generateFirmwareCommands,
} from "../lib/firmware";

function makeProfile(
  overrides: Partial<SkewProfileData> = {},
): SkewProfileData {
  return {
    input_mode: "diagonal",
    measurements: {
      xy: { ac: null, bd: null, ad: null },
      xz: { ac: null, bd: null, ad: null },
      yz: { ac: null, bd: null, ad: null },
    },
    angles_deg: { xy: null, xz: null, yz: null },
    factors: { s_xy: 0, s_xz: 0, s_yz: 0 },
    updated_at: "2026-12-31T00:00:00Z",
    ...overrides,
  };
}

describe("generateFirmwareCommands - Klipper", () => {
  it("emits SET_SKEW CLEAR=1 for zero-skew identity profile", () => {
    const out = generateFirmwareCommands("klipper", makeProfile());
    expect(out.status).toBe("documented");
    expect(out.hasSynthesizedDiagonals).toBe(false);
    expect(out.commands).toEqual([
      "SET_SKEW CLEAR=1",
      "SKEW_PROFILE SAVE=my_skew_profile",
    ]);
    expect(out.docLinks[0]?.url).toBe(
      "https://www.klipper3d.org/Skew_Correction.html",
    );
  });

  it("uses raw diagonals in diagonal mode and computes AD midpoint when ad is null", () => {
    const profile = makeProfile({
      input_mode: "diagonal",
      measurements: {
        xy: { ac: 141.5, bd: 141.3, ad: null },
        xz: { ac: 141.6, bd: 141.2, ad: 100.0 },
        yz: { ac: 141.2, bd: 141.6, ad: 99.5 },
      },
      factors: {
        s_xy: 0.0014144278644289314,
        s_xz: 0.0028288601008081295,
        s_yz: -0.0028288601008081295,
      },
    });
    const out = generateFirmwareCommands("klipper", profile);
    const expectedAd = 0.5 * Math.sqrt(141.5 * 141.5 + 141.3 * 141.3);
    expect(out.hasSynthesizedDiagonals).toBe(false);
    expect(out.commands[0]).toBe(
      `SET_SKEW XY=141.500,141.300,${expectedAd.toFixed(3)} XZ=141.600,141.200,100.000 YZ=141.200,141.600,99.500`,
    );
    expect(out.commands[1]).toBe("SKEW_PROFILE SAVE=my_skew_profile");
  });

  it("ignores stale retained measurements in angle and tangent modes and synthesizes 100 mm diagonals", () => {
    const s = 0.01;
    const sinTheta = s / Math.sqrt(1 + s * s);
    const expectedAc = (100 * Math.sqrt(2 + 2 * sinTheta)).toFixed(3);
    const expectedBd = (100 * Math.sqrt(2 - 2 * sinTheta)).toFixed(3);

    for (const mode of ["angle", "tangent"] as const) {
      const profile = makeProfile({
        input_mode: mode,
        measurements: {
          // Stale values that MUST be completely ignored
          xy: { ac: 200.0, bd: 100.0, ad: 50.0 },
          xz: { ac: null, bd: null, ad: null },
          yz: { ac: null, bd: null, ad: null },
        },
        factors: { s_xy: s, s_xz: 0, s_yz: 0 },
      });
      const out = generateFirmwareCommands("klipper", profile);
      expect(out.hasSynthesizedDiagonals).toBe(true);
      expect(out.commands[0]).toBe(
        `SET_SKEW XY=${expectedAc},${expectedBd},100.000`,
      );
      expect(out.commands[0]).not.toContain("200.000");
      expect(out.caveats[0]).toMatch(/Virtual 100 mm diagonals/);
    }
  });

  it("synthesizes diagonals defensively when diagonal mode lacks raw measurements for an active factor", () => {
    const profile = makeProfile({
      input_mode: "diagonal",
      measurements: {
        xy: { ac: null, bd: null, ad: null },
        xz: { ac: null, bd: null, ad: null },
        yz: { ac: null, bd: null, ad: null },
      },
      factors: { s_xy: 0, s_xz: 0.005, s_yz: -0.004 },
    });
    const out = generateFirmwareCommands("klipper", profile);
    expect(out.hasSynthesizedDiagonals).toBe(true);
    expect(out.commands[0]).toMatch(/^SET_SKEW XZ=.*,100\.000 YZ=.*,100\.000$/);
  });
});

describe("generateFirmwareCommands - RepRapFirmware", () => {
  it("emits M556 S100 X0 Y0 Z0 on zero skew", () => {
    const out = generateFirmwareCommands("reprapfirmware", makeProfile());
    expect(out.status).toBe("documented");
    expect(out.commands).toEqual(["M556 S100 X0 Y0 Z0"]);
    expect(out.docLinks[0]?.url).toBe(
      "https://docs.duet3d.com/User_manual/Reference/Gcodes#m556-axis-compensation",
    );
  });

  it("maps X=xy, Y=yz, Z=xz with 3 decimals and avoids -0.000", () => {
    const profile = makeProfile({
      factors: { s_xy: 0.01234, s_xz: -0.000001, s_yz: -0.00456 },
    });
    const out = generateFirmwareCommands("reprapfirmware", profile);
    expect(out.commands).toEqual(["M556 S100 X1.234 Y-0.456 Z0.000"]);
    expect(out.commands[0]).not.toContain("-0.000");
  });
});

describe("generateFirmwareCommands - Marlin", () => {
  it("emits M852 I0 J0 K0 and M500 on zero skew", () => {
    const out = generateFirmwareCommands("marlin", makeProfile());
    expect(out.status).toBe("compile_gated");
    expect(out.commands).toEqual(["M852 I0 J0 K0", "M500"]);
    expect(out.docLinks[0]?.url).toBe(
      "https://marlinfw.org/docs/gcode/M852.html",
    );
  });

  it("maps I=xy, J=xz, K=yz with 6 decimals, avoids -0.000000, and adapts Z caveat", () => {
    const xyOnly = generateFirmwareCommands(
      "marlin",
      makeProfile({ factors: { s_xy: 0.001234, s_xz: 0, s_yz: 0 } }),
    );
    expect(xyOnly.commands).toEqual([
      "M852 I0.001234 J0.000000 K0.000000",
      "M500",
    ]);
    expect(xyOnly.caveats.some((c) => c.startsWith("If you later add"))).toBe(
      true,
    );

    const tinyNeg = generateFirmwareCommands(
      "marlin",
      makeProfile({ factors: { s_xy: 0.001234, s_xz: -1e-9, s_yz: 0 } }),
    );
    expect(tinyNeg.commands).toEqual([
      "M852 I0.001234 J0.000000 K0.000000",
      "M500",
    ]);
    expect(tinyNeg.commands[0]).not.toContain("-0.000000");

    const withZ = generateFirmwareCommands(
      "marlin",
      makeProfile({ factors: { s_xy: 0, s_xz: 0.002, s_yz: -0.003 } }),
    );
    expect(withZ.commands).toEqual([
      "M852 I0.000000 J0.002000 K-0.003000",
      "M500",
    ]);
    expect(
      withZ.caveats.some((c) => c.startsWith("XZ or YZ skew is active")),
    ).toBe(true);
  });
});

describe("generateFirmwareCommands - Bambu Lab", () => {
  it("returns manual_only status with M1005 caveats and empty commands", () => {
    const out = generateFirmwareCommands(
      "bambu_lab",
      makeProfile({ factors: { s_xy: 0.01, s_xz: 0, s_yz: 0 } }),
    );
    expect(out.status).toBe("manual_only");
    expect(out.commands).toEqual([]);
    expect(out.caveats.some((c) => c.includes("M1005"))).toBe(true);
    expect(out.docLinks[0]?.url).toBe(
      "https://wiki.bambulab.com/en/general/printer-calibration",
    );
  });
});

describe("generateAllFirmwareCommands", () => {
  it("returns outputs in FIRMWARE_TARGETS order", () => {
    const all = generateAllFirmwareCommands(makeProfile());
    expect(all.map((item) => item.target)).toEqual([...FIRMWARE_TARGETS]);
  });
});
