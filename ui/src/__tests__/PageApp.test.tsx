import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  GLOBAL_SETTINGS_DEFAULTS,
  type SkewPlane,
  type SkewProfileData,
} from "@/contracts/profiles";
import {
  deriveSyncStatusMessage,
  isTabDirty,
  PageApp,
  shouldShowTopLevelHostError,
} from "@/page/PageApp";

const SAMPLE_PROFILES: Record<string, SkewProfileData> = {
  "Voron-2.4": {
    input_mode: "diagonal",
    measurements: {
      xy: { ac: 141.3, bd: 141.5, ad: null },
      xz: { ac: 141.45, bd: 141.39, ad: 100 },
      yz: { ac: null, bd: null, ad: null },
    },
    angles_deg: { xy: -0.081, xz: 0.024, yz: null },
    factors: { s_xy: -0.001414, s_xz: 0.000424, s_yz: 0 },
    updated_at: "2026-12-30T10:00:00Z",
  },
  "X1C-Workshop": {
    input_mode: "angle",
    measurements: {
      xy: { ac: null, bd: null, ad: null },
      xz: { ac: null, bd: null, ad: null },
      yz: { ac: null, bd: null, ad: null },
    },
    angles_deg: { xy: 0.12, xz: null, yz: null },
    factors: { s_xy: 0.002094, s_xz: 0, s_yz: 0 },
    updated_at: "2026-12-30T12:00:00Z",
  },
};

const SAMPLE_STL_PATHS: Record<SkewPlane, string> = {
  xy: "calibration_stls/calibration_xy_100mm.stl",
  xz: "calibration_stls/calibration_xz_100mm.stl",
  yz: "calibration_stls/calibration_yz_100mm.stl",
};

function assertSafePageHtml(html: string): void {
  expect(html).not.toMatch(/<a\b/i);
  expect(html).not.toContain('target="_blank"');
  expect(html).not.toContain("dangerouslySetInnerHTML");
  expect(html).not.toMatch(/\bshadow-/);
}

describe("isTabDirty", () => {
  it("reports dirty state only for editable tabs", () => {
    expect(isTabDirty("calibrate", { calibrate: false, profiles: false })).toBe(
      false,
    );
    expect(isTabDirty("calibrate", { calibrate: true, profiles: false })).toBe(
      true,
    );
    expect(isTabDirty("calibrate", { calibrate: false, profiles: true })).toBe(
      false,
    );
    expect(isTabDirty("profiles", { calibrate: false, profiles: false })).toBe(
      false,
    );
    expect(isTabDirty("profiles", { calibrate: false, profiles: true })).toBe(
      true,
    );
    expect(isTabDirty("profiles", { calibrate: true, profiles: false })).toBe(
      false,
    );
    expect(isTabDirty("firmware", { calibrate: true, profiles: true })).toBe(
      false,
    );
    expect(isTabDirty("guide", { calibrate: true, profiles: true })).toBe(
      false,
    );
  });
});

describe("shouldShowTopLevelHostError", () => {
  it("returns false when there is no host error", () => {
    expect(
      shouldShowTopLevelHostError({
        activeTab: "calibrate",
        hostError: null,
        hasSavedProfiles: true,
      }),
    ).toBe(false);
  });

  it("returns true for unmapped errors without a field on every tab", () => {
    const error = { code: "io_error", message: "Disk full", field: null };
    for (const activeTab of [
      "calibrate",
      "profiles",
      "firmware",
      "guide",
    ] as const) {
      expect(
        shouldShowTopLevelHostError({
          activeTab,
          hostError: error,
          hasSavedProfiles: true,
        }),
      ).toBe(true);
    }
  });

  it("returns true for field errors on firmware and guide tabs", () => {
    const error = {
      code: "invalid_profile_name",
      message: "Bad name",
      field: "name",
    };
    expect(
      shouldShowTopLevelHostError({
        activeTab: "firmware",
        hostError: error,
        hasSavedProfiles: true,
      }),
    ).toBe(true);
    expect(
      shouldShowTopLevelHostError({
        activeTab: "guide",
        hostError: error,
        hasSavedProfiles: true,
      }),
    ).toBe(true);
  });

  it("hides calibration field errors delegated to CalibrateTab and shows global-settings errors at top level", () => {
    expect(
      shouldShowTopLevelHostError({
        activeTab: "calibrate",
        hostError: {
          code: "invalid_measurement",
          message: "AC must be positive",
          field: "xy.ac",
        },
        hasSavedProfiles: false,
      }),
    ).toBe(false);
    expect(
      shouldShowTopLevelHostError({
        activeTab: "calibrate",
        hostError: {
          code: "invalid_setting",
          message: "arc_tolerance_mm out of range",
          field: "arc_tolerance_mm",
        },
        hasSavedProfiles: false,
      }),
    ).toBe(true);
  });

  it("routes profile field errors on ProfilesTab based on whether profiles exist", () => {
    const profileFieldError = {
      code: "profile_exists",
      message: "Already exists",
      field: "name",
    };
    expect(
      shouldShowTopLevelHostError({
        activeTab: "profiles",
        hostError: profileFieldError,
        hasSavedProfiles: true,
      }),
    ).toBe(false);
    expect(
      shouldShowTopLevelHostError({
        activeTab: "profiles",
        hostError: profileFieldError,
        hasSavedProfiles: false,
      }),
    ).toBe(true);
  });

  it("never duplicates global-settings field errors on ProfilesTab even when profiles is empty", () => {
    expect(
      shouldShowTopLevelHostError({
        activeTab: "profiles",
        hostError: {
          code: "invalid_setting",
          message: "arc_tolerance_mm out of range",
          field: "arc_tolerance_mm",
        },
        hasSavedProfiles: false,
      }),
    ).toBe(false);
    expect(
      shouldShowTopLevelHostError({
        activeTab: "profiles",
        hostError: {
          code: "invalid_setting",
          message: "arc_min_segment_mm out of range",
          field: "arc_min_segment_mm",
        },
        hasSavedProfiles: true,
      }),
    ).toBe(false);
  });
});

describe("deriveSyncStatusMessage", () => {
  it("returns empty resolution when no action is pending", () => {
    expect(deriveSyncStatusMessage(null)).toEqual({
      topLevelStatusMessage: null,
      profilesSaveStatusMessage: null,
      incrementCalibrateSaveCounter: false,
      incrementProfilesSaveCounter: false,
    });
  });

  it("routes calibrate_save to top-level status and calibrateSaveCounter", () => {
    expect(
      deriveSyncStatusMessage({ kind: "calibrate_save", name: "Voron-2.4" }),
    ).toEqual({
      topLevelStatusMessage: 'Saved profile "Voron-2.4".',
      profilesSaveStatusMessage: null,
      incrementCalibrateSaveCounter: true,
      incrementProfilesSaveCounter: false,
    });
  });

  it("routes profiles_save exclusively to ProfilesTab status and profilesSaveCounter", () => {
    expect(
      deriveSyncStatusMessage({ kind: "profiles_save", name: "X1C-Workshop" }),
    ).toEqual({
      topLevelStatusMessage: null,
      profilesSaveStatusMessage: 'Saved profile "X1C-Workshop".',
      incrementCalibrateSaveCounter: false,
      incrementProfilesSaveCounter: true,
    });
  });

  it("routes delete_profile and save_global_settings to top-level status without save counters", () => {
    expect(
      deriveSyncStatusMessage({ kind: "delete_profile", name: "Old-Profile" }),
    ).toEqual({
      topLevelStatusMessage: 'Deleted profile "Old-Profile".',
      profilesSaveStatusMessage: null,
      incrementCalibrateSaveCounter: false,
      incrementProfilesSaveCounter: false,
    });
    expect(deriveSyncStatusMessage({ kind: "save_global_settings" })).toEqual({
      topLevelStatusMessage: "Saved advanced post-processor settings.",
      profilesSaveStatusMessage: null,
      incrementCalibrateSaveCounter: false,
      incrementProfilesSaveCounter: false,
    });
  });
});

describe("PageApp SSR shell", () => {
  it("renders header, theme-adaptive SVG logo, 4 tabs, and no sidebar on calibrate view", () => {
    const html = renderToStaticMarkup(
      <PageApp
        initialTab="calibrate"
        initialProfiles={SAMPLE_PROFILES}
        initialGlobalSettings={GLOBAL_SETTINGS_DEFAULTS}
        initialStlPaths={SAMPLE_STL_PATHS}
      />,
    );

    assertSafePageHtml(html);
    expect(html).toContain("SkewShift");
    expect(html).toContain("orca.pages");
    expect(html).toContain(
      "In-slicer XY, XZ, and YZ axis skew calibration and arc-safe G-code compensation.",
    );
    expect(html).toContain("var(--ss-brand-cyan)");
    expect(html).toContain("var(--ss-brand-emerald)");
    expect(html).not.toContain("#007ea7");
    expect(html).not.toContain("#008767");
    expect(html).not.toContain("<aside");

    const tabMatches = html.match(/role="tab"/g) ?? [];
    expect(tabMatches).toHaveLength(4);
    expect(html).toContain("Calibrate &amp; Models");
    expect(html).toContain("Profiles");
    expect(html).toContain("Firmware Commands");
    expect(html).toContain("Guide / How-To");

    expect(html).toContain("Calibration Model Selection");
    expect(html).toContain(SAMPLE_STL_PATHS.xy);
    expect(html).toContain('role="status"');
    expect(html).toContain('aria-live="polite"');
    expect(html).not.toContain("Standalone preview");
  });

  it("renders profiles tab with populated profiles and global settings accordion", () => {
    const html = renderToStaticMarkup(
      <PageApp
        initialTab="profiles"
        initialProfiles={SAMPLE_PROFILES}
        initialGlobalSettings={{
          ...GLOBAL_SETTINGS_DEFAULTS,
          arc_tolerance_mm: 0.02,
        }}
      />,
    );

    assertSafePageHtml(html);
    expect(html).toContain("Saved Profiles");
    expect(html).toContain("Voron-2.4");
    expect(html).toContain("X1C-Workshop");
    expect(html).toContain("Advanced Post-Processor Settings");
  });

  it("renders firmware tab with populated profiles and disclaimer alert", () => {
    const html = renderToStaticMarkup(
      <PageApp initialTab="firmware" initialProfiles={SAMPLE_PROFILES} />,
    );

    assertSafePageHtml(html);
    expect(html).not.toContain("<aside");
    expect(html).toContain("Use Firmware Commands at Your Own Risk");
    expect(html).toContain("Voron-2.4");
    expect(html).toContain("SET_SKEW");
  });

  it("renders guide tab with initialGuideSection opened", () => {
    const html = renderToStaticMarkup(
      <PageApp initialTab="guide" initialGuideSection="double-compensation" />,
    );

    assertSafePageHtml(html);
    expect(html).not.toContain("<aside");
    expect(html).toContain("Double-Compensation Warning");
    expect(html).toContain("allow_firmware_skew_coexistence");
  });

  it("renders top-level polite status message when initialStatusMessage is provided", () => {
    const html = renderToStaticMarkup(
      <PageApp
        initialTab="calibrate"
        initialStatusMessage='Saved profile "Voron-2.4".'
      />,
    );

    assertSafePageHtml(html);
    expect(html).toContain('role="status"');
    expect(html).toContain('aria-live="polite"');
    expect(html).toContain("Saved profile &quot;Voron-2.4&quot;.");
  });

  it("renders exactly one destructive alert for unmapped host errors on calibrate and profiles", () => {
    for (const activeTab of ["calibrate", "profiles"] as const) {
      const html = renderToStaticMarkup(
        <PageApp
          initialTab={activeTab}
          initialProfiles={SAMPLE_PROFILES}
          initialHostError={{
            code: "storage_error",
            message: "Failed to write profiles.json.",
            field: null,
          }}
        />,
      );

      assertSafePageHtml(html);
      expect(html).toContain('data-testid="page-host-error"');
      expect(html.match(/Failed to write profiles\.json\./g)).toHaveLength(1);
      expect(html.match(/role="alert"/g)).toHaveLength(1);
    }
  });

  it("hides top-level alert when field error is handled inline and shows global errors on calibrate", () => {
    const calibrateHtml = renderToStaticMarkup(
      <PageApp
        initialTab="calibrate"
        initialHostError={{
          code: "invalid_measurement",
          message: "Inline calibrate field error",
          field: "xy.ac",
        }}
      />,
    );
    assertSafePageHtml(calibrateHtml);
    expect(calibrateHtml).not.toContain('data-testid="page-host-error"');
    expect(calibrateHtml).toContain("Inline calibrate field error");

    const calibrateGlobalHtml = renderToStaticMarkup(
      <PageApp
        initialTab="calibrate"
        initialHostError={{
          code: "invalid_setting",
          message: "Global setting error while on calibrate",
          field: "arc_tolerance_mm",
        }}
      />,
    );
    assertSafePageHtml(calibrateGlobalHtml);
    expect(calibrateGlobalHtml).toContain('data-testid="page-host-error"');
    expect(
      calibrateGlobalHtml.match(/Global setting error while on calibrate/g),
    ).toHaveLength(1);

    const profilesEmptyGlobalHtml = renderToStaticMarkup(
      <PageApp
        initialTab="profiles"
        initialProfiles={{}}
        initialHostError={{
          code: "invalid_setting",
          message: "Inline global setting error",
          field: "arc_tolerance_mm",
        }}
      />,
    );
    assertSafePageHtml(profilesEmptyGlobalHtml);
    expect(profilesEmptyGlobalHtml).not.toContain(
      'data-testid="page-host-error"',
    );
    expect(profilesEmptyGlobalHtml).toContain("Inline global setting error");
  });

  it("shows top-level alert once for profile field error when profiles tab has no saved profiles", () => {
    const html = renderToStaticMarkup(
      <PageApp
        initialTab="profiles"
        initialProfiles={{}}
        initialHostError={{
          code: "profile_exists",
          message: "Unmounted profile editor error",
          field: "name",
        }}
      />,
    );

    assertSafePageHtml(html);
    expect(html).toContain('data-testid="page-host-error"');
    expect(html.match(/Unmounted profile editor error/g)).toHaveLength(1);
    expect(html.match(/role="alert"/g)).toHaveLength(1);
  });
});
