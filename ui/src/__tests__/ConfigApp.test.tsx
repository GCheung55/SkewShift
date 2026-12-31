import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ConfigApp, parseInitialSnapshot } from "@/config/ConfigApp";
import type { ConfigInitialSnapshot, HostContext } from "@/contracts/scope";

const SAMPLE_SNAPSHOT: ConfigInitialSnapshot = {
  profiles: {
    "Voron-2.4": {
      factors: { s_xy: -0.00084, s_xz: 0.000412, s_yz: 0 },
      updated_at: "2026-12-30T10:00:00Z",
    },
    "X1C-Workshop": {
      factors: { s_xy: 0.001556, s_xz: 0, s_yz: 0 },
      updated_at: "2026-12-30T12:00:00Z",
    },
    ZeroSkew: {
      factors: { s_xy: 0, s_xz: 0, s_yz: 0 },
      updated_at: "2026-12-30T14:00:00Z",
    },
  },
  allow_firmware_skew_coexistence: false,
  error: null,
};

function assertOfflineSafeHtml(html: string): void {
  expect(html).not.toMatch(/<a\b/i);
  expect(html).not.toContain('target="_blank"');
  expect(html).not.toContain("dangerouslySetInnerHTML");
}

describe("parseInitialSnapshot", () => {
  it("parses a valid snapshot payload", () => {
    const raw = JSON.stringify(SAMPLE_SNAPSHOT);
    const result = parseInitialSnapshot(raw);

    expect(result).toEqual(SAMPLE_SNAPSHOT);
  });

  it("preserves explicit error strings when snapshot shape is valid", () => {
    const raw = JSON.stringify({
      profiles: {},
      allow_firmware_skew_coexistence: true,
      error: "Failed to decode profiles.json",
    });
    expect(parseInitialSnapshot(raw)).toEqual({
      profiles: {},
      allow_firmware_skew_coexistence: true,
      error: "Failed to decode profiles.json",
    });
  });

  it("defaults omitted error field to null", () => {
    const raw = JSON.stringify({
      profiles: {},
      allow_firmware_skew_coexistence: false,
    });
    expect(parseInitialSnapshot(raw)).toEqual({
      profiles: {},
      allow_firmware_skew_coexistence: false,
      error: null,
    });
  });

  it("returns clean error fallback for null, blank, or malformed JSON", () => {
    expect(parseInitialSnapshot(null).error).toBe(
      "Initial profile snapshot is missing.",
    );
    expect(parseInitialSnapshot("   ").error).toBe(
      "Initial profile snapshot is missing.",
    );
    expect(parseInitialSnapshot("{bad json").error).toBe(
      "Failed to parse initial profile snapshot.",
    );
  });

  it("rejects non-object root, invalid error, missing boolean flag, and non-object profiles", () => {
    expect(parseInitialSnapshot("[]").error).toBe(
      "Initial profile snapshot must be a JSON object.",
    );
    expect(
      parseInitialSnapshot(
        JSON.stringify({
          profiles: {},
          allow_firmware_skew_coexistence: false,
          error: 123,
        }),
      ).error,
    ).toBe("Initial profile snapshot has an invalid error field.");
    expect(parseInitialSnapshot(JSON.stringify({ profiles: {} })).error).toBe(
      "Initial profile snapshot is missing a boolean allow_firmware_skew_coexistence flag.",
    );
    expect(
      parseInitialSnapshot(
        JSON.stringify({
          profiles: [],
          allow_firmware_skew_coexistence: false,
          error: null,
        }),
      ).error,
    ).toBe("Initial profile snapshot must contain a profiles object.");
  });

  it("rejects malformed profile entries, missing factors, non-finite factors, and non-string updated_at", () => {
    expect(
      parseInitialSnapshot(
        JSON.stringify({
          profiles: { Bad: null },
          allow_firmware_skew_coexistence: false,
          error: null,
        }),
      ).error,
    ).toContain('Invalid profile entry "Bad"');

    expect(
      parseInitialSnapshot(
        JSON.stringify({
          profiles: { Bad: { updated_at: "2026-01-01T00:00:00Z" } },
          allow_firmware_skew_coexistence: false,
          error: null,
        }),
      ).error,
    ).toContain('Missing skew factors for profile "Bad"');

    expect(
      parseInitialSnapshot(
        JSON.stringify({
          profiles: {
            Bad: {
              factors: { s_xy: "0.1", s_xz: 0, s_yz: 0 },
              updated_at: "2026-01-01T00:00:00Z",
            },
          },
          allow_firmware_skew_coexistence: false,
          error: null,
        }),
      ).error,
    ).toContain('Non-finite skew factors for profile "Bad"');

    expect(
      parseInitialSnapshot(
        JSON.stringify({
          profiles: {
            Bad: {
              factors: { s_xy: 0, s_xz: 0, s_yz: 0 },
              updated_at: 42,
            },
          },
          allow_firmware_skew_coexistence: false,
          error: null,
        }),
      ).error,
    ).toContain('Invalid updated_at timestamp for profile "Bad"');
  });
});

describe("ConfigApp SSR states", () => {
  it("renders Global scope with active profile, plane badges, readout, conflict warning, and no Reset button", () => {
    const context: HostContext = {
      scope: "global",
      readOnly: false,
      hasPresetOverride: false,
    };
    const html = renderToStaticMarkup(
      <ConfigApp
        initialSnapshot={SAMPLE_SNAPSHOT}
        initialConfig={{ profile: "X1C-Workshop" }}
        initialContext={context}
      />,
    );

    assertOfflineSafeHtml(html);
    expect(html).toContain("Global Configuration");
    expect(html).toContain("Global Default Profile");
    expect(html).toContain("Default Calibration Profile");
    expect(html).toContain("X1C-Workshop");
    expect(html).toContain("XY");
    expect(html).toContain("s_xy = +0.001556");
    expect(html).toContain('data-testid="conflict-warning-alert"');
    expect(html).toContain("How to Use");
    expect(html).toMatch(/data-state="closed"[^>]*data-slot="accordion-item"/);
    expect(html).toContain("Saved globally for all presets");
    expect(html).not.toContain('data-testid="reset-preset-override"');
    expect(html).not.toContain('data-testid="readonly-notice"');
    expect(html).not.toContain('data-testid="unsaved-badge"');
  });

  it("renders Global scope with None selected without conflict warning", () => {
    const html = renderToStaticMarkup(
      <ConfigApp
        initialSnapshot={SAMPLE_SNAPSHOT}
        initialConfig={{ profile: "" }}
        initialContext={{
          scope: "global",
          readOnly: false,
          hasPresetOverride: false,
        }}
      />,
    );

    assertOfflineSafeHtml(html);
    expect(html).toContain("None (Disabled)");
    expect(html).toContain("No active skew");
    expect(html).toContain("Compensation disabled");
    expect(html).not.toContain('data-testid="conflict-warning-alert"');
  });

  it("renders Preset scope inheriting global default with Reset Preset Override disabled", () => {
    const html = renderToStaticMarkup(
      <ConfigApp
        initialSnapshot={SAMPLE_SNAPSHOT}
        initialConfig={{ profile: "Voron-2.4" }}
        initialContext={{
          scope: "preset",
          readOnly: false,
          hasPresetOverride: false,
        }}
      />,
    );

    assertOfflineSafeHtml(html);
    expect(html).toContain("Preset Override");
    expect(html).toContain("Preset Skew Profile");
    expect(html).toContain("Global default: Voron-2.4");
    expect(html).toContain("XY");
    expect(html).toContain("XZ");
    expect(html).toContain("s_xy = -0.000840  s_xz = +0.000412");
    expect(html).toContain('data-testid="conflict-warning-alert"');
    expect(html).toContain("Inheriting global default");
    expect(html).toMatch(/data-testid="reset-preset-override"[^>]*disabled=""/);
  });

  it("renders Preset scope with explicit None override showing None (Disable for this preset)", () => {
    const html = renderToStaticMarkup(
      <ConfigApp
        initialSnapshot={SAMPLE_SNAPSHOT}
        initialConfig={{ profile: "" }}
        initialContext={{
          scope: "preset",
          readOnly: false,
          hasPresetOverride: true,
        }}
      />,
    );

    assertOfflineSafeHtml(html);
    expect(html).toContain("None (Disable for this preset)");
    expect(html).toContain("Compensation disabled for this preset");
    expect(html).toContain("Preset override saved");
    expect(html).not.toContain('data-testid="conflict-warning-alert"');
    expect(html).not.toMatch(
      /data-testid="reset-preset-override"[^>]*disabled=""/,
    );
  });

  it("renders Preset scope inheriting Global default: None without conflict warning", () => {
    const html = renderToStaticMarkup(
      <ConfigApp
        initialSnapshot={SAMPLE_SNAPSHOT}
        initialConfig={{ profile: "" }}
        initialContext={{
          scope: "preset",
          readOnly: false,
          hasPresetOverride: false,
        }}
      />,
    );

    assertOfflineSafeHtml(html);
    expect(html).toContain("Global default: None");
    expect(html).toContain("No active skew");
    expect(html).not.toContain('data-testid="conflict-warning-alert"');
  });

  it("renders Preset scope with active override and enabled Reset Preset Override button", () => {
    const html = renderToStaticMarkup(
      <ConfigApp
        initialSnapshot={SAMPLE_SNAPSHOT}
        initialConfig={{ profile: "X1C-Workshop" }}
        initialContext={{
          scope: "preset",
          readOnly: false,
          hasPresetOverride: true,
        }}
      />,
    );

    assertOfflineSafeHtml(html);
    expect(html).toContain("Preset Skew Profile Override");
    expect(html).toContain("Inherit global default (reset preset override)");
    expect(html).toContain("X1C-Workshop");
    expect(html).toContain("Preset override saved");
    expect(html).toContain('data-testid="conflict-warning-alert"');
    expect(html).toContain('data-testid="reset-preset-override"');
    expect(html).not.toMatch(
      /data-testid="reset-preset-override"[^>]*disabled=""/,
    );
    expect(html).not.toContain("Global default: Voron-2.4");
  });

  it("renders Preset Read-Only state disabling selector, Save, and Reset while keeping badges and warning visible", () => {
    const html = renderToStaticMarkup(
      <ConfigApp
        initialSnapshot={SAMPLE_SNAPSHOT}
        initialConfig={{ profile: "X1C-Workshop" }}
        initialContext={{
          scope: "preset",
          readOnly: true,
          hasPresetOverride: true,
        }}
      />,
    );

    assertOfflineSafeHtml(html);
    expect(html).toContain("Read-Only Preset");
    expect(html).toContain('data-testid="readonly-notice"');
    expect(html).toContain('role="status"');
    expect(html).toContain("XY");
    expect(html).toContain('data-testid="conflict-warning-alert"');
    expect(html).toMatch(
      /<button[^>]*disabled=""[^>]*id="skewshift-profile-select"[^>]*>/,
    );
    expect(html).toMatch(/data-testid="save-config-btn"[^>]*disabled=""/);
    expect(html).toMatch(/data-testid="reset-preset-override"[^>]*disabled=""/);
    expect(html).not.toContain('data-testid="unsaved-badge"');
  });

  it("renders Missing/deleted profile alert, normalizes toward None, and enables Save", () => {
    const html = renderToStaticMarkup(
      <ConfigApp
        initialSnapshot={SAMPLE_SNAPSHOT}
        initialConfig={{ profile: "Deleted-Printer" }}
        initialContext={{
          scope: "global",
          readOnly: false,
          hasPresetOverride: false,
        }}
      />,
    );

    assertOfflineSafeHtml(html);
    expect(html).toContain('data-testid="missing-profile-alert"');
    expect(html).toContain("Deleted-Printer");
    expect(html).toContain('data-testid="unsaved-badge"');
    expect(html).toContain(
      "Unsaved changes — click Save to clear missing reference",
    );
    expect(html).toContain("None (Disabled)");
    expect(html).toContain("No active skew");
    expect(html).not.toContain('data-testid="conflict-warning-alert"');
    expect(html).not.toMatch(/data-testid="save-config-btn"[^>]*disabled=""/);
  });

  it("normalizes Preset inheriting a missing global default profile to None (Disable for this preset)", () => {
    const html = renderToStaticMarkup(
      <ConfigApp
        initialSnapshot={SAMPLE_SNAPSHOT}
        initialConfig={{ profile: "Deleted-Global" }}
        initialContext={{
          scope: "preset",
          readOnly: false,
          hasPresetOverride: false,
        }}
      />,
    );

    assertOfflineSafeHtml(html);
    expect(html).toContain('data-testid="missing-profile-alert"');
    expect(html).toContain("Deleted-Global");
    expect(html).toContain("None (Disable for this preset)");
    expect(html).toContain("Compensation disabled for this preset");
    expect(html).toContain('data-testid="unsaved-badge"');
    expect(html).not.toContain('data-testid="conflict-warning-alert"');
    expect(html).not.toMatch(/data-testid="save-config-btn"[^>]*disabled=""/);
    expect(html).toMatch(/data-testid="reset-preset-override"[^>]*disabled=""/);
  });

  it("renders read-only action copy on missing-profile, malformed-config, and snapshot-error alerts", () => {
    const missingReadOnly = renderToStaticMarkup(
      <ConfigApp
        initialSnapshot={SAMPLE_SNAPSHOT}
        initialConfig={{ profile: "Deleted-System" }}
        initialContext={{
          scope: "preset",
          readOnly: true,
          hasPresetOverride: true,
        }}
      />,
    );

    assertOfflineSafeHtml(missingReadOnly);
    expect(missingReadOnly).toContain('data-testid="missing-profile-alert"');
    expect(missingReadOnly).toContain("Deleted-System");
    expect(missingReadOnly).toContain(
      "Save this preset as a user preset in OrcaSlicer first to update the SkewShift profile.",
    );
    expect(missingReadOnly).not.toContain(
      "Click <strong>Save</strong> to persist a clean configuration",
    );
    expect(missingReadOnly).toMatch(
      /data-testid="save-config-btn"[^>]*disabled=""/,
    );

    const malformedReadOnly = renderToStaticMarkup(
      <ConfigApp
        initialSnapshot={SAMPLE_SNAPSHOT}
        initialConfig={{ profile: "" }}
        initialContext={{
          scope: "preset",
          readOnly: true,
          hasPresetOverride: false,
        }}
        initialMalformed
      />,
    );

    assertOfflineSafeHtml(malformedReadOnly);
    expect(malformedReadOnly).toContain('data-testid="malformed-config-alert"');
    expect(malformedReadOnly).toContain(
      "Save this preset as a user preset in OrcaSlicer first to persist a clean setting.",
    );

    const corruptReadOnly = renderToStaticMarkup(
      <ConfigApp
        initialSnapshot={{
          profiles: {},
          allow_firmware_skew_coexistence: false,
          error: "Corrupt JSON",
        }}
        initialConfig={{ profile: "" }}
        initialContext={{
          scope: "preset",
          readOnly: true,
          hasPresetOverride: false,
        }}
      />,
    );

    assertOfflineSafeHtml(corruptReadOnly);
    expect(corruptReadOnly).toContain('data-testid="snapshot-error-alert"');
    expect(corruptReadOnly).toContain(
      "Save this preset as a user preset in OrcaSlicer first to disable SkewShift post-processing.",
    );
  });

  it("renders Corrupt profiles.json destructive alert while permitting Save of None", () => {
    const corruptSnapshot: ConfigInitialSnapshot = {
      profiles: {},
      allow_firmware_skew_coexistence: false,
      error: "Expecting value: line 1 column 1 (char 0)",
    };
    const html = renderToStaticMarkup(
      <ConfigApp
        initialSnapshot={corruptSnapshot}
        initialConfig={{ profile: "" }}
        initialContext={{
          scope: "global",
          readOnly: false,
          hasPresetOverride: false,
        }}
      />,
    );

    assertOfflineSafeHtml(html);
    expect(html).toContain('data-testid="snapshot-error-alert"');
    expect(html).toContain("Expecting value: line 1 column 1 (char 0)");
    expect(html).toContain("Unable to Load Calibration Profiles");
    expect(html).not.toContain('data-testid="missing-profile-alert"');
    expect(html).not.toMatch(/data-testid="save-config-btn"[^>]*disabled=""/);
  });

  it("renders malformed config recovery banner when initialMalformed is true", () => {
    const html = renderToStaticMarkup(
      <ConfigApp
        initialSnapshot={SAMPLE_SNAPSHOT}
        initialConfig={{ profile: "" }}
        initialContext={{
          scope: "global",
          readOnly: false,
          hasPresetOverride: false,
        }}
        initialMalformed
      />,
    );

    assertOfflineSafeHtml(html);
    expect(html).toContain('data-testid="malformed-config-alert"');
    expect(html).toContain("Malformed Configuration Recovered");
  });

  it("renders scope-neutral fallback (scope: null) without inheritance claims or Reset button", () => {
    const html = renderToStaticMarkup(
      <ConfigApp
        initialSnapshot={SAMPLE_SNAPSHOT}
        initialConfig={{ profile: "ZeroSkew" }}
        initialContext={{
          scope: null,
          readOnly: false,
          hasPresetOverride: false,
        }}
      />,
    );

    assertOfflineSafeHtml(html);
    expect(html).toContain("SkewShift Profile");
    expect(html).toContain("Calibration Profile");
    expect(html).toContain("ZeroSkew");
    expect(html).toContain("No active skew");
    expect(html).toContain("Zero skew (identity)");
    expect(html).toContain('data-testid="conflict-warning-alert"');
    expect(html).not.toContain('data-testid="reset-preset-override"');
    expect(html).not.toContain("Global default");
    expect(html).not.toContain("Inherit global default");
    expect(html).not.toContain("None (Disable for this preset)");
  });

  it("passes allow_firmware_skew_coexistence into ConflictWarningAlert", () => {
    const html = renderToStaticMarkup(
      <ConfigApp
        initialSnapshot={{
          ...SAMPLE_SNAPSHOT,
          allow_firmware_skew_coexistence: true,
        }}
        initialConfig={{ profile: "X1C-Workshop" }}
        initialContext={{
          scope: "global",
          readOnly: false,
          hasPresetOverride: false,
        }}
      />,
    );

    assertOfflineSafeHtml(html);
    expect(html).toContain("Firmware Skew Coexistence Enabled");
    expect(html).toContain("allow_firmware_skew_coexistence");
  });
});
