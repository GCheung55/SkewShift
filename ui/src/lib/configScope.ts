import type { SkewFactors } from "../contracts/profiles";
import type {
  EffectivePresetBinding,
  HostContext,
  PluginConfigPayload,
} from "../contracts/scope";
import { getActivePlanes } from "./skewMath";

export interface OrcaContextProvider {
  getContext?: () => unknown;
}

const FALLBACK_CONTEXT: HostContext = {
  scope: null,
  readOnly: false,
  hasPresetOverride: false,
};

/**
 * Read and validate `orca.getContext?.()`.
 * Returns `{ scope: null, readOnly: false, hasPresetOverride: false }` when
 * absent, throwing, or invalid.
 */
export function readHostContext(
  orca?: OrcaContextProvider | null,
): HostContext {
  if (!orca || typeof orca.getContext !== "function") {
    return { ...FALLBACK_CONTEXT };
  }

  let raw: unknown;
  try {
    raw = orca.getContext();
  } catch {
    return { ...FALLBACK_CONTEXT };
  }

  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) {
    return { ...FALLBACK_CONTEXT };
  }

  const record = raw as Record<string, unknown>;
  if (record.scope !== "global" && record.scope !== "preset") {
    return { ...FALLBACK_CONTEXT };
  }

  return {
    scope: record.scope,
    readOnly: Boolean(record.readOnly),
    hasPresetOverride: Boolean(record.hasPresetOverride),
  };
}

/**
 * Return the exact key in `profiles` if present, else the first case-insensitive match.
 */
export function findProfileKeyCaseInsensitive<T>(
  profiles: Record<string, T> | null | undefined,
  name: string,
): string | null {
  if (!profiles || name.length === 0) {
    return null;
  }
  if (Object.hasOwn(profiles, name)) {
    return name;
  }
  const targetLower = name.toLowerCase();
  for (const key of Object.keys(profiles)) {
    if (key.toLowerCase() === targetLower) {
      return key;
    }
  }
  return null;
}

export interface EffectiveBindingInput {
  config: PluginConfigPayload;
  profiles: Record<string, { factors: SkewFactors; updated_at: string }>;
  context: HostContext;
}

/**
 * Resolve the effective binding state for `config.html` across global, preset,
 * read-only, missing-profile, and legacy (scope=null) host contexts.
 * Never fabricates a hidden global default name when `hasPresetOverride === true`.
 */
export function computeEffectiveBinding({
  config,
  profiles,
  context,
}: EffectiveBindingInput): EffectivePresetBinding {
  const trimmed = config.profile.trim();
  const isInheritingPreset =
    context.scope === "preset" && !context.hasPresetOverride;

  if (trimmed === "") {
    return {
      selectionKind: isInheritingPreset ? "inherit_global" : "none",
      selectedName: null,
      effectiveProfileName: null,
      activePlanes: [],
      warningRequired: false,
      missingProfileName: null,
    };
  }

  const resolvedKey = findProfileKeyCaseInsensitive(profiles, trimmed);
  if (resolvedKey === null) {
    return {
      selectionKind: "missing",
      selectedName: trimmed,
      effectiveProfileName: null,
      activePlanes: [],
      warningRequired: false,
      missingProfileName: trimmed,
    };
  }

  const entry = profiles[resolvedKey];
  const activePlanes = getActivePlanes(entry.factors);

  return {
    selectionKind: isInheritingPreset ? "inherit_global" : "override_profile",
    selectedName: resolvedKey,
    effectiveProfileName: resolvedKey,
    activePlanes,
    warningRequired: true,
    missingProfileName: null,
  };
}
