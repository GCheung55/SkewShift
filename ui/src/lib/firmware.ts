import type {
  FirmwareCommandOutput,
  FirmwareDocLink,
  FirmwareTargetId,
} from "../contracts/firmware";
import type { SkewPlane, SkewProfileData } from "../contracts/profiles";
import { getActivePlanes, isIdentityFactors } from "./skewMath";

export const FIRMWARE_TARGETS: readonly FirmwareTargetId[] = [
  "klipper",
  "reprapfirmware",
  "marlin",
  "bambu_lab",
];

const KLIPPER_DOC: FirmwareDocLink = {
  label: "Klipper Skew Correction",
  url: "https://www.klipper3d.org/Skew_Correction.html",
};

const REPRAP_DOC: FirmwareDocLink = {
  label: "RepRapFirmware M556 Axis Compensation",
  url: "https://docs.duet3d.com/User_manual/Reference/Gcodes#m556-axis-compensation",
};

const MARLIN_DOC: FirmwareDocLink = {
  label: "Marlin M852 Bed Skew Compensation",
  url: "https://marlinfw.org/docs/gcode/M852.html",
};

const BAMBU_DOC: FirmwareDocLink = {
  label: "Bambu Lab Printer Calibration Wiki",
  url: "https://wiki.bambulab.com/en/general/printer-calibration",
};

const VIRTUAL_SIDE_MM = 100;

function formatFixedNoNegZero(value: number, decimals: number): string {
  const fixed = value.toFixed(decimals);
  return Number(fixed) === 0 ? (0).toFixed(decimals) : fixed;
}

function formatMm(value: number): string {
  return formatFixedNoNegZero(value, 3);
}

function formatTangent(value: number): string {
  return formatFixedNoNegZero(value, 6);
}

function synthesizeVirtualDiagonals(
  skewFactor: number,
  sideMm: number = VIRTUAL_SIDE_MM,
): { ac: number; bd: number; ad: number } {
  const sinTheta = skewFactor / Math.sqrt(1 + skewFactor * skewFactor);
  return {
    ac: sideMm * Math.sqrt(2 + 2 * sinTheta),
    bd: sideMm * Math.sqrt(2 - 2 * sinTheta),
    ad: sideMm,
  };
}

function planeFactor(profile: SkewProfileData, plane: SkewPlane): number {
  if (plane === "xy") {
    return profile.factors.s_xy;
  }
  if (plane === "xz") {
    return profile.factors.s_xz;
  }
  return profile.factors.s_yz;
}

function generateKlipperOutput(
  profile: SkewProfileData,
): FirmwareCommandOutput {
  if (isIdentityFactors(profile.factors)) {
    return {
      target: "klipper",
      displayName: "Klipper",
      status: "documented",
      commands: ["SET_SKEW CLEAR=1", "SKEW_PROFILE SAVE=my_skew_profile"],
      caveats: [
        "All skew factors are zero; SET_SKEW CLEAR=1 disables active firmware skew compensation.",
        "Requires [skew_correction] in printer.cfg. Load with SKEW_PROFILE LOAD=my_skew_profile in PRINT_START.",
      ],
      docLinks: [KLIPPER_DOC],
      hasSynthesizedDiagonals: false,
    };
  }

  const activePlanes = getActivePlanes(profile.factors);
  const args: string[] = [];
  let hasSynthesizedDiagonals = false;

  for (const plane of activePlanes) {
    const label = plane.toUpperCase();
    if (profile.input_mode === "diagonal") {
      const m = profile.measurements[plane];
      if (
        m.ac !== null &&
        m.bd !== null &&
        Number.isFinite(m.ac) &&
        Number.isFinite(m.bd) &&
        m.ac > 0 &&
        m.bd > 0
      ) {
        const ad =
          m.ad !== null && Number.isFinite(m.ad) && m.ad > 0
            ? m.ad
            : 0.5 * Math.sqrt(m.ac * m.ac + m.bd * m.bd);
        args.push(
          `${label}=${formatMm(m.ac)},${formatMm(m.bd)},${formatMm(ad)}`,
        );
        continue;
      }
    }

    // Angle/tangent modes NEVER read profile.measurements (may contain stale retained values).
    const virtual = synthesizeVirtualDiagonals(
      planeFactor(profile, plane),
      VIRTUAL_SIDE_MM,
    );
    hasSynthesizedDiagonals = true;
    args.push(
      `${label}=${formatMm(virtual.ac)},${formatMm(virtual.bd)},${formatMm(virtual.ad)}`,
    );
  }

  const caveats = [
    "Requires [skew_correction] in printer.cfg. Save and load with SKEW_PROFILE SAVE/LOAD=my_skew_profile.",
    "Do not run firmware skew compensation alongside SkewShift unless coexistence is intentionally configured.",
  ];
  if (hasSynthesizedDiagonals) {
    caveats.unshift(
      `Virtual ${VIRTUAL_SIDE_MM} mm diagonals were synthesized from skew factors because raw diagonal measurements were not used.`,
    );
  }

  return {
    target: "klipper",
    displayName: "Klipper",
    status: "documented",
    commands: [
      `SET_SKEW ${args.join(" ")}`,
      "SKEW_PROFILE SAVE=my_skew_profile",
    ],
    caveats,
    docLinks: [KLIPPER_DOC],
    hasSynthesizedDiagonals,
  };
}

function generateRepRapOutput(profile: SkewProfileData): FirmwareCommandOutput {
  if (isIdentityFactors(profile.factors)) {
    return {
      target: "reprapfirmware",
      displayName: "RepRapFirmware",
      status: "documented",
      commands: ["M556 S100 X0 Y0 Z0"],
      caveats: [
        "All skew factors are zero; M556 S100 X0 Y0 Z0 clears axis compensation.",
        "Add the command to config.g to persist across reboots.",
      ],
      docLinks: [REPRAP_DOC],
      hasSynthesizedDiagonals: false,
    };
  }

  // Exact RepRapFirmware M556 axis mapping: X = XY, Y = YZ, Z = XZ.
  const xOffset = formatMm(profile.factors.s_xy * VIRTUAL_SIDE_MM);
  const yOffset = formatMm(profile.factors.s_yz * VIRTUAL_SIDE_MM);
  const zOffset = formatMm(profile.factors.s_xz * VIRTUAL_SIDE_MM);

  return {
    target: "reprapfirmware",
    displayName: "RepRapFirmware",
    status: "documented",
    commands: [`M556 S100 X${xOffset} Y${yOffset} Z${zOffset}`],
    caveats: [
      "M556 axis mapping is X = XY, Y = YZ, and Z = XZ scaled over S100 (100 mm reference).",
      "Add the command to config.g to persist across reboots.",
    ],
    docLinks: [REPRAP_DOC],
    hasSynthesizedDiagonals: false,
  };
}

function generateMarlinOutput(profile: SkewProfileData): FirmwareCommandOutput {
  if (isIdentityFactors(profile.factors)) {
    return {
      target: "marlin",
      displayName: "Marlin",
      status: "compile_gated",
      commands: ["M852 I0 J0 K0", "M500"],
      caveats: [
        "All skew factors are zero; M852 I0 J0 K0 clears skew compensation.",
        "Firmware must be compiled with #define SKEW_CORRECTION (and #define SKEW_CORRECTION_FOR_Z for XZ/YZ).",
        "Run M500 to persist to EEPROM if EEPROM_SETTINGS is enabled.",
      ],
      docLinks: [MARLIN_DOC],
      hasSynthesizedDiagonals: false,
    };
  }

  const iVal = formatTangent(profile.factors.s_xy);
  const jVal = formatTangent(profile.factors.s_xz);
  const kVal = formatTangent(profile.factors.s_yz);
  const usesZ =
    Math.abs(profile.factors.s_xz) > 0 || Math.abs(profile.factors.s_yz) > 0;

  const caveats = [
    "Firmware must be compiled with #define SKEW_CORRECTION.",
    usesZ
      ? "XZ or YZ skew is active: firmware must also be compiled with #define SKEW_CORRECTION_FOR_Z."
      : "If you later add XZ or YZ skew, firmware must also be compiled with #define SKEW_CORRECTION_FOR_Z.",
    "Run M500 to persist to EEPROM if EEPROM_SETTINGS is enabled.",
  ];

  return {
    target: "marlin",
    displayName: "Marlin",
    status: "compile_gated",
    commands: [`M852 I${iVal} J${jVal} K${kVal}`, "M500"],
    caveats,
    docLinks: [MARLIN_DOC],
    hasSynthesizedDiagonals: false,
  };
}

function generateBambuOutput(): FirmwareCommandOutput {
  return {
    target: "bambu_lab",
    displayName: "Bambu Lab",
    status: "manual_only",
    commands: [],
    caveats: [
      "Bambu Lab firmware does not expose a documented, stable skew-correction command across firmware versions.",
      "Community M1005 usage is manual-only, unverified, and may change or be ignored by firmware updates.",
      "Prefer SkewShift G-code post-processing instead of manual M1005 edits.",
    ],
    docLinks: [BAMBU_DOC],
    hasSynthesizedDiagonals: false,
  };
}

/**
 * Generate offline firmware skew commands and caveats for a target firmware.
 */
export function generateFirmwareCommands(
  target: FirmwareTargetId,
  profile: SkewProfileData,
): FirmwareCommandOutput {
  switch (target) {
    case "klipper":
      return generateKlipperOutput(profile);
    case "reprapfirmware":
      return generateRepRapOutput(profile);
    case "marlin":
      return generateMarlinOutput(profile);
    case "bambu_lab":
      return generateBambuOutput();
  }
}

/**
 * Generate outputs for all supported firmware targets in display order.
 */
export function generateAllFirmwareCommands(
  profile: SkewProfileData,
): FirmwareCommandOutput[] {
  return FIRMWARE_TARGETS.map((target) =>
    generateFirmwareCommands(target, profile),
  );
}
