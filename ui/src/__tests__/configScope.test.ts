import { describe, expect, it } from "vitest";
import {
  computeEffectiveBinding,
  findProfileKeyCaseInsensitive,
  readHostContext,
} from "../lib/configScope";

const SAMPLE_PROFILES = {
  "Voron-2.4": {
    factors: { s_xy: 0.002, s_xz: 0, s_yz: 0.001 },
    updated_at: "2026-12-31T00:00:00Z",
  },
  Flat: {
    factors: { s_xy: 0, s_xz: 0, s_yz: 0 },
    updated_at: "2026-12-31T00:00:00Z",
  },
};

describe("readHostContext", () => {
  it("returns fallback when orca or getContext is absent", () => {
    expect(readHostContext()).toEqual({
      scope: null,
      readOnly: false,
      hasPresetOverride: false,
    });
    expect(readHostContext(null)).toEqual({
      scope: null,
      readOnly: false,
      hasPresetOverride: false,
    });
    expect(readHostContext({})).toEqual({
      scope: null,
      readOnly: false,
      hasPresetOverride: false,
    });
  });

  it("returns fallback when getContext throws or returns invalid payloads", () => {
    expect(
      readHostContext({
        getContext: () => {
          throw new Error("boom");
        },
      }),
    ).toEqual({ scope: null, readOnly: false, hasPresetOverride: false });
    expect(readHostContext({ getContext: () => null })).toEqual({
      scope: null,
      readOnly: false,
      hasPresetOverride: false,
    });
    expect(readHostContext({ getContext: () => ["global"] })).toEqual({
      scope: null,
      readOnly: false,
      hasPresetOverride: false,
    });
    expect(readHostContext({ getContext: () => ({ scope: "other" }) })).toEqual(
      { scope: null, readOnly: false, hasPresetOverride: false },
    );
  });

  it("normalizes valid global and preset contexts", () => {
    expect(
      readHostContext({
        getContext: () => ({
          scope: "global",
          readOnly: 0,
          hasPresetOverride: false,
        }),
      }),
    ).toEqual({ scope: "global", readOnly: false, hasPresetOverride: false });
    expect(
      readHostContext({
        getContext: () => ({
          scope: "preset",
          readOnly: true,
          hasPresetOverride: true,
        }),
      }),
    ).toEqual({ scope: "preset", readOnly: true, hasPresetOverride: true });
  });
});

describe("findProfileKeyCaseInsensitive", () => {
  it("prefers exact key match and falls back to case-insensitive match", () => {
    expect(findProfileKeyCaseInsensitive(SAMPLE_PROFILES, "Voron-2.4")).toBe(
      "Voron-2.4",
    );
    expect(findProfileKeyCaseInsensitive(SAMPLE_PROFILES, "voron-2.4")).toBe(
      "Voron-2.4",
    );
    expect(findProfileKeyCaseInsensitive(SAMPLE_PROFILES, "missing")).toBe(
      null,
    );
    expect(findProfileKeyCaseInsensitive(SAMPLE_PROFILES, "")).toBe(null);
    expect(findProfileKeyCaseInsensitive(null, "Voron-2.4")).toBe(null);
  });
});

describe("computeEffectiveBinding", () => {
  it("handles global none and active profile", () => {
    const globalCtx = {
      scope: "global" as const,
      readOnly: false,
      hasPresetOverride: false,
    };
    expect(
      computeEffectiveBinding({
        config: { profile: "" },
        profiles: SAMPLE_PROFILES,
        context: globalCtx,
      }),
    ).toEqual({
      selectionKind: "none",
      selectedName: null,
      effectiveProfileName: null,
      activePlanes: [],
      warningRequired: false,
      missingProfileName: null,
    });

    expect(
      computeEffectiveBinding({
        config: { profile: "Voron-2.4" },
        profiles: SAMPLE_PROFILES,
        context: globalCtx,
      }),
    ).toEqual({
      selectionKind: "override_profile",
      selectedName: "Voron-2.4",
      effectiveProfileName: "Voron-2.4",
      activePlanes: ["xy", "yz"],
      warningRequired: true,
      missingProfileName: null,
    });
  });

  it("handles preset inheriting global default (none and active)", () => {
    const inheritingCtx = {
      scope: "preset" as const,
      readOnly: false,
      hasPresetOverride: false,
    };
    expect(
      computeEffectiveBinding({
        config: { profile: "" },
        profiles: SAMPLE_PROFILES,
        context: inheritingCtx,
      }),
    ).toEqual({
      selectionKind: "inherit_global",
      selectedName: null,
      effectiveProfileName: null,
      activePlanes: [],
      warningRequired: false,
      missingProfileName: null,
    });

    expect(
      computeEffectiveBinding({
        config: { profile: "voron-2.4" },
        profiles: SAMPLE_PROFILES,
        context: inheritingCtx,
      }),
    ).toEqual({
      selectionKind: "inherit_global",
      selectedName: "Voron-2.4",
      effectiveProfileName: "Voron-2.4",
      activePlanes: ["xy", "yz"],
      warningRequired: true,
      missingProfileName: null,
    });
  });

  it("handles preset override (disabled and active) without fabricating hidden global default", () => {
    const overrideCtx = {
      scope: "preset" as const,
      readOnly: false,
      hasPresetOverride: true,
    };
    expect(
      computeEffectiveBinding({
        config: { profile: "" },
        profiles: SAMPLE_PROFILES,
        context: overrideCtx,
      }),
    ).toEqual({
      selectionKind: "none",
      selectedName: null,
      effectiveProfileName: null,
      activePlanes: [],
      warningRequired: false,
      missingProfileName: null,
    });

    expect(
      computeEffectiveBinding({
        config: { profile: "Voron-2.4" },
        profiles: SAMPLE_PROFILES,
        context: overrideCtx,
      }),
    ).toEqual({
      selectionKind: "override_profile",
      selectedName: "Voron-2.4",
      effectiveProfileName: "Voron-2.4",
      activePlanes: ["xy", "yz"],
      warningRequired: true,
      missingProfileName: null,
    });
  });

  it("sets warningRequired=true even for a zero-skew saved profile while keeping activePlanes empty", () => {
    expect(
      computeEffectiveBinding({
        config: { profile: "Flat" },
        profiles: SAMPLE_PROFILES,
        context: { scope: null, readOnly: false, hasPresetOverride: false },
      }),
    ).toEqual({
      selectionKind: "override_profile",
      selectedName: "Flat",
      effectiveProfileName: "Flat",
      activePlanes: [],
      warningRequired: true,
      missingProfileName: null,
    });
  });

  it("handles missing profiles and empty/corrupt profile map", () => {
    expect(
      computeEffectiveBinding({
        config: { profile: "Deleted-Profile" },
        profiles: {},
        context: { scope: "preset", readOnly: true, hasPresetOverride: true },
      }),
    ).toEqual({
      selectionKind: "missing",
      selectedName: "Deleted-Profile",
      effectiveProfileName: null,
      activePlanes: [],
      warningRequired: false,
      missingProfileName: "Deleted-Profile",
    });
  });
});
