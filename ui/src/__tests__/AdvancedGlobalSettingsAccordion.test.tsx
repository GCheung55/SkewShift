import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { GLOBAL_SETTINGS_DEFAULTS } from "@/contracts/profiles";
import {
  AdvancedGlobalSettingsAccordion,
  areGlobalSettingsDraftsEqual,
  globalSettingsToDraft,
  isGlobalSettingsField,
  validateGlobalSettingsDraft,
} from "@/page/AdvancedGlobalSettingsAccordion";

const NOOP = () => {};

describe("validateGlobalSettingsDraft", () => {
  it("accepts exact lower and upper bounds and both policy values", () => {
    const low = validateGlobalSettingsDraft({
      arc_tolerance_mm: "0.001",
      arc_min_segment_mm: "0.01",
      out_of_bounds_policy: "error",
      allow_firmware_skew_coexistence: false,
    });
    expect(low).toEqual({
      ok: true,
      value: {
        arc_tolerance_mm: 0.001,
        arc_min_segment_mm: 0.01,
        out_of_bounds_policy: "error",
        allow_firmware_skew_coexistence: false,
      },
    });

    const high = validateGlobalSettingsDraft({
      arc_tolerance_mm: "0.5",
      arc_min_segment_mm: "1.0",
      out_of_bounds_policy: "log",
      allow_firmware_skew_coexistence: true,
    });
    expect(high).toEqual({
      ok: true,
      value: {
        arc_tolerance_mm: 0.5,
        arc_min_segment_mm: 1,
        out_of_bounds_policy: "log",
        allow_firmware_skew_coexistence: true,
      },
    });
  });

  it("rejects out-of-range, empty, non-numeric, and invalid policy values", () => {
    const base = globalSettingsToDraft(GLOBAL_SETTINGS_DEFAULTS);

    expect(
      validateGlobalSettingsDraft({ ...base, arc_tolerance_mm: "0.0009" }),
    ).toMatchObject({ ok: false, field: "arc_tolerance_mm" });
    expect(
      validateGlobalSettingsDraft({ ...base, arc_tolerance_mm: "0.51" }),
    ).toMatchObject({ ok: false, field: "arc_tolerance_mm" });
    expect(
      validateGlobalSettingsDraft({ ...base, arc_tolerance_mm: "   " }),
    ).toMatchObject({ ok: false, field: "arc_tolerance_mm" });
    expect(
      validateGlobalSettingsDraft({ ...base, arc_tolerance_mm: "NaN" }),
    ).toMatchObject({ ok: false, field: "arc_tolerance_mm" });

    expect(
      validateGlobalSettingsDraft({ ...base, arc_min_segment_mm: "0.009" }),
    ).toMatchObject({ ok: false, field: "arc_min_segment_mm" });
    expect(
      validateGlobalSettingsDraft({ ...base, arc_min_segment_mm: "1.01" }),
    ).toMatchObject({ ok: false, field: "arc_min_segment_mm" });
    expect(
      validateGlobalSettingsDraft({ ...base, arc_min_segment_mm: "" }),
    ).toMatchObject({ ok: false, field: "arc_min_segment_mm" });

    expect(
      validateGlobalSettingsDraft({ ...base, out_of_bounds_policy: "ignore" }),
    ).toMatchObject({ ok: false, field: "out_of_bounds_policy" });
  });

  it("compares drafts numerically and identifies global settings field names", () => {
    const a = globalSettingsToDraft(GLOBAL_SETTINGS_DEFAULTS);
    const b = { ...a, arc_tolerance_mm: "0.0100" };
    expect(areGlobalSettingsDraftsEqual(a, b)).toBe(true);
    expect(
      areGlobalSettingsDraftsEqual(a, {
        ...a,
        allow_firmware_skew_coexistence: true,
      }),
    ).toBe(false);
    expect(
      areGlobalSettingsDraftsEqual(a, { ...a, arc_tolerance_mm: "" }),
    ).toBe(false);

    expect(isGlobalSettingsField("arc_tolerance_mm")).toBe(true);
    expect(isGlobalSettingsField("arc_min_segment_mm")).toBe(true);
    expect(isGlobalSettingsField("out_of_bounds_policy")).toBe(true);
    expect(isGlobalSettingsField("allow_firmware_skew_coexistence")).toBe(true);
    expect(isGlobalSettingsField("name")).toBe(false);
    expect(isGlobalSettingsField(null)).toBe(false);
  });
});

describe("AdvancedGlobalSettingsAccordion", () => {
  it("renders collapsed by default with explicit global-scope labeling", () => {
    const html = renderToStaticMarkup(
      <AdvancedGlobalSettingsAccordion
        globalSettings={GLOBAL_SETTINGS_DEFAULTS}
        onSaveGlobalSettings={NOOP}
      />,
    );

    expect(html).toContain('data-testid="advanced-global-settings-accordion"');
    expect(html).toContain("Advanced Post-Processor Settings");
    expect(html).toContain("Applies globally across all profiles");
    expect(html).toContain("arc_tolerance_mm");
    expect(html).toContain("arc_min_segment_mm");
    expect(html).toContain("out_of_bounds_policy");
    expect(html).toContain("allow_firmware_skew_coexistence");
    expect(html).toContain('aria-expanded="false"');
    expect(html).toContain('data-state="closed"');
    expect(html).not.toContain('data-state="open"');
    expect(html).not.toContain("shadow-");
  });

  it("expands and wires aria-invalid, aria-describedby, and role=alert on allow_firmware_skew_coexistence hostError", () => {
    const html = renderToStaticMarkup(
      <AdvancedGlobalSettingsAccordion
        globalSettings={GLOBAL_SETTINGS_DEFAULTS}
        onSaveGlobalSettings={NOOP}
        hostError={{
          code: "validation_error",
          message: "allow_firmware_skew_coexistence must be a boolean.",
          field: "allow_firmware_skew_coexistence",
        }}
      />,
    );

    expect(html).toContain('aria-expanded="true"');
    expect(html).toContain('data-state="open"');
    expect(html).toContain('aria-invalid="true"');
    expect(html).toMatch(/aria-describedby="[^"]+-allow-coexistence-error"/);
    expect(html).toContain('role="alert"');
    expect(html).toContain(
      "allow_firmware_skew_coexistence must be a boolean.",
    );
  });
});
