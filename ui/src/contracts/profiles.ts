export type SkewPlane = "xy" | "xz" | "yz";
export type CalibrationStlKey = "xy" | "xyz";
export type CalibrationStlPaths = Record<CalibrationStlKey, string>;
export type InputMode = "diagonal" | "angle" | "tangent";
export type CalibrationModelId =
  | "xy_frame"
  | "xz_yz_guides"
  | "full_3plane_block";

export interface DiagonalMeasurement {
  ac: number | null; // mm: origin A to opposite corner C
  bd: number | null; // mm: second axis corner B to first axis corner D
  ad: number | null; // mm: first axis side length (optional; defaults to equal legs)
}

export interface SkewFactors {
  s_xy: number; // dimensionless tangent s = tan(theta)
  s_xz: number;
  s_yz: number;
}

export interface SkewProfileData {
  input_mode: InputMode;
  measurements: Record<SkewPlane, DiagonalMeasurement>;
  angles_deg: Record<SkewPlane, number | null>;
  factors: SkewFactors; // tangent mode stores user inputs directly in factors
  updated_at: string;
}

export interface GlobalPostProcessorSettings {
  arc_tolerance_mm: number;
  arc_min_segment_mm: number;
  out_of_bounds_policy: "error" | "log";
  allow_firmware_skew_coexistence: boolean;
}

export interface ProfilesDocument {
  schema_version: 1;
  global_settings: GlobalPostProcessorSettings;
  profiles: Record<string, SkewProfileData>;
}

export interface CalibrationModelSpec {
  id: CalibrationModelId;
  label: string;
  planes: SkewPlane[];
  stlKeys: CalibrationStlKey[];
  guideSectionId: string;
  description: string;
}

export type PageToHostMessage =
  | { type: "ready" }
  | {
      type: "save_profile";
      name: string;
      previous_name: string | null;
      profile: SkewProfileData;
      allow_overwrite: boolean;
    }
  | { type: "delete_profile"; name: string }
  | {
      type: "save_global_settings";
      global_settings: GlobalPostProcessorSettings;
    }
  | { type: "export_calibration_stls" };

export type HostToPageMessage =
  | {
      type: "state_sync";
      global_settings: GlobalPostProcessorSettings;
      profiles: Record<string, SkewProfileData>;
      stl_paths: CalibrationStlPaths | null;
    }
  | { type: "calibration_stls_ready"; stl_paths: CalibrationStlPaths }
  | { type: "error"; code: string; message: string; field: string | null };

export const GLOBAL_SETTINGS_DEFAULTS: GlobalPostProcessorSettings = {
  arc_tolerance_mm: 0.01,
  arc_min_segment_mm: 0.05,
  out_of_bounds_policy: "error",
  allow_firmware_skew_coexistence: false,
};

export const GLOBAL_SETTINGS_BOUNDS = {
  arc_tolerance_mm: { min: 0.001, max: 0.5 },
  arc_min_segment_mm: { min: 0.01, max: 1.0 },
} as const;

export const CALIBRATION_MODELS: readonly CalibrationModelSpec[] = [
  {
    id: "xy_frame",
    label: "XY Frame (100 mm)",
    planes: ["xy"],
    stlKeys: ["xy"],
    guideSectionId: "calibrate-xy",
    description:
      "Flat 100 mm support-free frame with 45° caliper corner flats, bottom bevel, and molded A/B/C/D labels for XY squareness.",
  },
  {
    id: "xz_yz_guides",
    label: "XZ + YZ Triad (80 mm)",
    planes: ["xz", "yz"],
    stlKeys: ["xyz"],
    guideSectionId: "calibrate-xz-yz",
    description:
      "Support-free 80 mm 3-wall corner triad with 45° pointed-roof cutouts and caliper flats for XZ and YZ verticality.",
  },
  {
    id: "full_3plane_block",
    label: "Full 3-Plane (XY + XZ + YZ)",
    planes: ["xy", "xz", "yz"],
    stlKeys: ["xyz"],
    guideSectionId: "calibrate-3plane",
    description:
      "Single support-free 80 mm 3-wall corner triad measuring XY, XZ, and YZ in one print (or measure an external 3-plane model).",
  },
];

export const CALIBRATION_MODELS_BY_ID: Record<
  CalibrationModelId,
  CalibrationModelSpec
> = {
  xy_frame: CALIBRATION_MODELS[0],
  xz_yz_guides: CALIBRATION_MODELS[1],
  full_3plane_block: CALIBRATION_MODELS[2],
};
