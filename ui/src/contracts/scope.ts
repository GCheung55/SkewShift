import type { SkewFactors, SkewPlane } from "./profiles";

export type ConfigScope = "global" | "preset";

export interface PluginConfigPayload {
  profile: string; // "" = disabled / None (matches SkewShiftPipeline.get_default_config())
}

export interface ConfigInitialSnapshot {
  profiles: Record<string, { factors: SkewFactors; updated_at: string }>;
  allow_firmware_skew_coexistence: boolean;
  error: string | null;
}

export interface HostContext {
  scope: ConfigScope | null; // null when window.orca.getContext() is absent
  readOnly: boolean;
  hasPresetOverride: boolean;
}

export interface EffectivePresetBinding {
  selectionKind: "none" | "inherit_global" | "override_profile" | "missing";
  selectedName: string | null;
  effectiveProfileName: string | null;
  activePlanes: SkewPlane[]; // planes where |s_<plane>| > 0
  warningRequired: boolean; // true whenever a saved profile is active or inherited (effectiveProfileName !== null)
  missingProfileName: string | null;
}
