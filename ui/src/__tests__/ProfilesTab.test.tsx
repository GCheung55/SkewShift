import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  GLOBAL_SETTINGS_DEFAULTS,
  type SkewProfileData,
} from "@/contracts/profiles";
import {
  getNextProfileCopyName,
  ProfilesTab,
  sortProfileNames,
} from "@/page/ProfilesTab";

const NOOP = () => {};

const ACTIVE_XY_XZ_PROFILE: SkewProfileData = {
  input_mode: "diagonal",
  measurements: {
    xy: { ac: 141.52, bd: 141.3, ad: 100.01 },
    xz: { ac: 141.6, bd: 141.2, ad: null },
    yz: { ac: null, bd: null, ad: null },
  },
  angles_deg: { xy: null, xz: null, yz: null },
  factors: { s_xy: 0.001556, s_xz: 0.002828, s_yz: 0 },
  updated_at: "2026-12-30T00:00:00Z",
};

const ZERO_SKEW_PROFILE: SkewProfileData = {
  input_mode: "diagonal",
  measurements: {
    xy: { ac: null, bd: null, ad: null },
    xz: { ac: null, bd: null, ad: null },
    yz: { ac: null, bd: null, ad: null },
  },
  angles_deg: { xy: null, xz: null, yz: null },
  factors: { s_xy: 0, s_xz: 0, s_yz: 0 },
  updated_at: "2026-12-30T00:00:00Z",
};

describe("ProfilesTab helpers", () => {
  it("sortProfileNames returns names sorted deterministically", () => {
    const sorted = sortProfileNames({
      "Voron-2.4": ACTIVE_XY_XZ_PROFILE,
      "Prusa-MK4": ZERO_SKEW_PROFILE,
      "X1C-Workshop": ACTIVE_XY_XZ_PROFILE,
    });
    expect(sorted).toEqual(["Prusa-MK4", "Voron-2.4", "X1C-Workshop"]);
  });

  it("getNextProfileCopyName resolves deterministic case-insensitive copy suffixes", () => {
    const existing = ["Voron-2.4", "voron-2.4 (copy)"];
    expect(getNextProfileCopyName("Voron-2.4", "Voron-2.4", existing)).toBe(
      "Voron-2.4 (Copy 2)",
    );
    expect(getNextProfileCopyName("   ", "Voron-2.4", ["Voron-2.4"])).toBe(
      "Voron-2.4 (Copy)",
    );
    expect(getNextProfileCopyName("   ", null, [])).toBe("Profile (Copy)");
  });
});

describe("ProfilesTab rendering", () => {
  it("renders empty state and collapsed AdvancedGlobalSettingsAccordion when no profiles exist", () => {
    const html = renderToStaticMarkup(
      <ProfilesTab
        profiles={{}}
        globalSettings={GLOBAL_SETTINGS_DEFAULTS}
        onSaveProfile={NOOP}
        onDeleteProfile={NOOP}
        onSaveGlobalSettings={NOOP}
      />,
    );

    expect(html).toContain("Saved Profiles");
    expect(html).toContain("No saved profiles yet");
    expect(html).toContain("+ New Profile");
    expect(html).toContain('data-testid="advanced-global-settings-accordion"');
    expect(html).toContain("Advanced Post-Processor Settings");
    expect(html).not.toContain('role="listbox"');
    expect(html).not.toMatch(/<a\b/i);
    expect(html).not.toContain("shadow-");
  });

  it("renders populated master-detail layout with active plane badges and No active skew", () => {
    const html = renderToStaticMarkup(
      <ProfilesTab
        profiles={{
          "Voron-2.4": ACTIVE_XY_XZ_PROFILE,
          "Prusa-MK4": ZERO_SKEW_PROFILE,
        }}
        globalSettings={GLOBAL_SETTINGS_DEFAULTS}
        onSaveProfile={NOOP}
        onDeleteProfile={NOOP}
        onSaveGlobalSettings={NOOP}
      />,
    );

    expect(html).toContain('role="listbox"');
    expect(html).toContain('role="option"');
    expect(html).toContain('data-profile-name="Prusa-MK4"');
    expect(html).toContain('data-profile-name="Voron-2.4"');
    expect(html).toContain("No active skew");
    expect(html).toContain(">XY<");
    expect(html).toContain(">XZ<");
    expect(html).toContain('data-testid="plane-inputs-xy"');
    expect(html).toContain('data-testid="plane-inputs-xz"');
    expect(html).toContain('data-testid="plane-inputs-yz"');
    expect(html).toContain("Delete");
    expect(html).toContain("Cancel (Reset)");
    expect(html).toContain("Save as New Copy");
    expect(html).toContain("Save Changes (Overwrite)");
    expect(html).toContain('data-testid="advanced-global-settings-accordion"');
    expect(html).toContain('role="status"');
    expect(html).toContain('aria-live="polite"');
  });

  it("displays profile hostError on the editor and status message when provided", () => {
    const html = renderToStaticMarkup(
      <ProfilesTab
        profiles={{ "Voron-2.4": ACTIVE_XY_XZ_PROFILE }}
        globalSettings={GLOBAL_SETTINGS_DEFAULTS}
        onSaveProfile={NOOP}
        onDeleteProfile={NOOP}
        onSaveGlobalSettings={NOOP}
        saveStatusMessage="Saved Voron-2.4."
        hostError={{
          code: "validation_error",
          message:
            "Profile name collides case-insensitively with existing key.",
          field: "name",
        }}
      />,
    );

    expect(html).toContain('role="status"');
    expect(html).toContain('aria-live="polite"');
    expect(html).toContain("Saved Voron-2.4.");
    expect(html).toContain('aria-invalid="true"');
    expect(html).toContain('role="alert"');
    expect(html).toContain("collides case-insensitively");
  });

  it("does not display global settings hostError as a profile field error", () => {
    const html = renderToStaticMarkup(
      <ProfilesTab
        profiles={{ "Voron-2.4": ACTIVE_XY_XZ_PROFILE }}
        globalSettings={GLOBAL_SETTINGS_DEFAULTS}
        onSaveProfile={NOOP}
        onDeleteProfile={NOOP}
        onSaveGlobalSettings={NOOP}
        hostError={{
          code: "validation_error",
          message: "arc_tolerance_mm out of bounds",
          field: "arc_tolerance_mm",
        }}
      />,
    );

    expect(html).not.toContain('id="profiles-name-error"');
  });
});
