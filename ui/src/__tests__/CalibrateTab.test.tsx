import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  computeDraftPreview,
  createEmptyProfileDraft,
  DIAGONAL_HELPER_COPY,
  draftToProfileData,
  isDraftDirty,
  ProfileEditorFields,
  profileDataToDraft,
} from "@/components/ProfileEditorFields";
import type { SkewPlane, SkewProfileData } from "@/contracts/profiles";
import { CalibrateTab } from "@/page/CalibrateTab";

const NOOP = () => {};

const SAMPLE_STL_PATHS: Record<SkewPlane, string> = {
  xy: "/plugin_data/skewshift/calibration_stls/calibration_xy_100mm.stl",
  xz: "/plugin_data/skewshift/calibration_stls/calibration_xz_100mm.stl",
  yz: "/plugin_data/skewshift/calibration_stls/calibration_yz_100mm.stl",
};

const SAMPLE_PROFILE: SkewProfileData = {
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

describe("ProfileEditorFields draft helpers", () => {
  it("draftToProfileData outputs only enabledPlanes while preserving hidden plane values in draft", () => {
    const draft = createEmptyProfileDraft("diagonal");
    draft.name = "MultiPlane";
    draft.measurements.xy = { ac: "141.52", bd: "141.30", ad: "100.01" };
    draft.measurements.xz = { ac: "141.70", bd: "141.10", ad: "" };
    draft.measurements.yz = { ac: "141.40", bd: "141.45", ad: "" };

    const result = draftToProfileData(draft, ["xy"]);
    expect(result.ok).toBe(true);
    if (!result.ok) {
      return;
    }

    // Output only contains XY plane data
    expect(result.profile.measurements.xy).toEqual({
      ac: 141.52,
      bd: 141.3,
      ad: 100.01,
    });
    expect(result.profile.measurements.xz).toEqual({
      ac: null,
      bd: null,
      ad: null,
    });
    expect(result.profile.measurements.yz).toEqual({
      ac: null,
      bd: null,
      ad: null,
    });
    expect(result.profile.factors.s_xy).toBeGreaterThan(0);
    expect(result.profile.factors.s_xz).toBe(0);
    expect(result.profile.factors.s_yz).toBe(0);

    // Original draft retains hidden XZ and YZ values intact
    expect(draft.measurements.xz).toEqual({
      ac: "141.70",
      bd: "141.10",
      ad: "",
    });
    expect(draft.measurements.yz).toEqual({
      ac: "141.40",
      bd: "141.45",
      ad: "",
    });
  });

  it("supports diagonal mode with omitted ad (equal legs) and empty planes", () => {
    const draft = createEmptyProfileDraft("diagonal");
    draft.measurements.xy = { ac: "141.52", bd: "141.30", ad: "   " };

    const result = draftToProfileData(draft, ["xy", "xz", "yz"]);
    expect(result.ok).toBe(true);
    if (!result.ok) {
      return;
    }

    expect(result.profile.measurements.xy.ad).toBeNull();
    expect(result.profile.factors.s_xy).toBeGreaterThan(0);
    expect(result.profile.factors.s_xz).toBe(0);
    expect(result.profile.factors.s_yz).toBe(0);
  });

  it("validates diagonal missing counterpart, non-numeric input, and ±5.0 deg overflow", () => {
    const missingBd = createEmptyProfileDraft("diagonal");
    missingBd.measurements.xy = { ac: "141.52", bd: "", ad: "" };
    const missingBdResult = draftToProfileData(missingBd, ["xy"]);
    expect(missingBdResult.ok).toBe(false);
    if (!missingBdResult.ok) {
      expect(missingBdResult.field).toBe("measurements.xy.bd");
    }

    const badText = createEmptyProfileDraft("diagonal");
    badText.measurements.xy = { ac: "abc", bd: "141.3", ad: "" };
    const badTextResult = draftToProfileData(badText, ["xy"]);
    expect(badTextResult.ok).toBe(false);
    if (!badTextResult.ok) {
      expect(badTextResult.field).toBe("measurements.xy.ac");
    }

    const overflow = createEmptyProfileDraft("diagonal");
    overflow.measurements.xy = { ac: "160", bd: "120", ad: "" };
    const overflowResult = draftToProfileData(overflow, ["xy"]);
    expect(overflowResult.ok).toBe(false);
    if (!overflowResult.ok) {
      expect(overflowResult.field).toBe("measurements.xy.ac");
      expect(overflowResult.message).toMatch(/5\.0 deg/);
    }
  });

  it("supports angle and tangent modes and rejects out-of-range inputs", () => {
    const angleDraft = createEmptyProfileDraft("angle");
    angleDraft.angles_deg.xz = "0.25";
    const angleRes = draftToProfileData(angleDraft, ["xz"]);
    expect(angleRes.ok).toBe(true);
    if (angleRes.ok) {
      expect(angleRes.profile.input_mode).toBe("angle");
      expect(angleRes.profile.angles_deg.xz).toBe(0.25);
      expect(angleRes.profile.factors.s_xz).toBeCloseTo(
        Math.tan((0.25 * Math.PI) / 180),
        10,
      );
    }

    angleDraft.angles_deg.xz = "5.5";
    const badAngle = draftToProfileData(angleDraft, ["xz"]);
    expect(badAngle.ok).toBe(false);
    if (!badAngle.ok) {
      expect(badAngle.field).toBe("angles_deg.xz");
    }

    const tangentDraft = createEmptyProfileDraft("tangent");
    tangentDraft.factors.s_yz = "-0.002";
    const tanRes = draftToProfileData(tangentDraft, ["yz"]);
    expect(tanRes.ok).toBe(true);
    if (tanRes.ok) {
      expect(tanRes.profile.input_mode).toBe("tangent");
      expect(tanRes.profile.factors.s_yz).toBe(-0.002);
    }

    tangentDraft.factors.s_yz = "0.2";
    const badTan = draftToProfileData(tangentDraft, ["yz"]);
    expect(badTan.ok).toBe(false);
    if (!badTan.ok) {
      expect(badTan.field).toBe("factors.s_yz");
    }
  });

  it("round-trips profileDataToDraft and tracks dirty state via isDraftDirty", () => {
    const baseline = profileDataToDraft("Voron", SAMPLE_PROFILE);
    const same = profileDataToDraft("Voron", SAMPLE_PROFILE);
    expect(isDraftDirty(baseline, same)).toBe(false);

    const edited = { ...baseline, name: "Voron-Renamed" };
    expect(isDraftDirty(edited, baseline)).toBe(true);

    const empty = createEmptyProfileDraft("diagonal");
    const preview = computeDraftPreview(empty, ["xy"]);
    expect(preview[0]?.factor).toBe(0);
    expect(preview[0]?.isActive).toBe(false);
    expect(preview[0]?.error).toBeNull();
  });
});

describe("CalibrateTab", () => {
  it("renders all three calibration model cards, View guide button, and locked diagonal helper copy", () => {
    const html = renderToStaticMarkup(
      <CalibrateTab
        profiles={{}}
        stlPaths={null}
        onExportStls={NOOP}
        onSaveProfile={NOOP}
        onViewGuide={NOOP}
      />,
    );

    expect(html).toContain('data-model-id="xy_frame"');
    expect(html).toContain('data-model-id="xz_yz_guides"');
    expect(html).toContain('data-model-id="full_3plane_block"');
    expect(html).toContain("XY Frame (100 mm)");
    expect(html).toContain("XZ + YZ Guides (100 mm)");
    expect(html).toContain("Full 3-Plane (XY + XZ + YZ)");
    expect(html).toContain("View guide");
    expect(html).toContain("Prepare STL Paths");
    expect(html).toContain("File → Import");
    expect(html).toContain(DIAGONAL_HELPER_COPY);
    expect(html).not.toContain('data-testid="stl-path-row"');
    expect(html).toContain('data-testid="plane-inputs-xy"');
    expect(html).not.toContain('data-testid="plane-inputs-xz"');
    expect(html).not.toContain('data-testid="plane-inputs-yz"');
    expect(html).not.toMatch(/<a\b/i);
    expect(html).not.toContain("shadow-");
  });

  it("filters STL path rows strictly by the active model's stlKeys", () => {
    const html = renderToStaticMarkup(
      <CalibrateTab
        profiles={{}}
        stlPaths={SAMPLE_STL_PATHS}
        onExportStls={NOOP}
        onSaveProfile={NOOP}
        onViewGuide={NOOP}
      />,
    );

    const rowMatches = html.match(/data-testid="stl-path-row"/g) ?? [];
    expect(rowMatches).toHaveLength(1);
    expect(html).toContain(SAMPLE_STL_PATHS.xy);
    expect(html).not.toContain(SAMPLE_STL_PATHS.xz);
    expect(html).not.toContain(SAMPLE_STL_PATHS.yz);
    expect(html).toContain("Copy Path");
  });

  it("wires hostError to aria-invalid and role=alert in ProfileEditorFields", () => {
    const html = renderToStaticMarkup(
      <CalibrateTab
        profiles={{ Existing: SAMPLE_PROFILE }}
        stlPaths={null}
        onExportStls={NOOP}
        onSaveProfile={NOOP}
        onViewGuide={NOOP}
        hostError={{
          code: "validation_error",
          message: 'Profile "existing" already exists.',
          field: "name",
        }}
      />,
    );

    expect(html).toContain('aria-invalid="true"');
    expect(html).toContain('role="alert"');
    expect(html).toContain("already exists");
  });

  it("renders angle and tangent input modes cleanly", () => {
    const angleDraft = createEmptyProfileDraft("angle");
    angleDraft.angles_deg.xy = "0.2";
    const angleHtml = renderToStaticMarkup(
      <ProfileEditorFields
        idPrefix="test-angle"
        draft={angleDraft}
        onChange={NOOP}
        visiblePlanes={["xy"]}
      />,
    );
    expect(angleHtml).toContain("deg");
    expect(angleHtml).toContain("Within ±5.0° limit");
    expect(angleHtml).not.toContain(DIAGONAL_HELPER_COPY);

    const tanDraft = createEmptyProfileDraft("tangent");
    tanDraft.factors.s_xz = "0.001";
    const tanHtml = renderToStaticMarkup(
      <ProfileEditorFields
        idPrefix="test-tan"
        draft={tanDraft}
        onChange={NOOP}
        visiblePlanes={["xz"]}
      />,
    );
    expect(tanHtml).toContain("s_xz = tan(");
    expect(tanHtml).toContain("XZ Active");
    expect(tanHtml).toContain("+0.001000");
  });

  it("renders fallback alert when errorField targets an inactive input mode", () => {
    const diagDraft = createEmptyProfileDraft("diagonal");
    const html = renderToStaticMarkup(
      <ProfileEditorFields
        idPrefix="test-inactive-err"
        draft={diagDraft}
        onChange={NOOP}
        visiblePlanes={["xy"]}
        errorField="angles_deg.xy"
        errorMessage="Invalid angles_deg.xy value."
      />,
    );

    expect(html).toContain('data-slot="alert"');
    expect(html).toContain('role="alert"');
    expect(html).toContain("Invalid angles_deg.xy value.");
  });
});
