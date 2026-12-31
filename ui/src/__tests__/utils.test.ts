import { describe, expect, it } from "vitest";
import {
  areProfileDraftsEqual,
  cn,
  type ProfileDraftComparable,
} from "../lib/utils";

function makeDraft(
  overrides: Partial<ProfileDraftComparable> = {},
): ProfileDraftComparable {
  return {
    name: "Voron-2.4",
    input_mode: "diagonal",
    measurements: {
      xy: { ac: 141.5, bd: 141.3, ad: 100 },
      xz: { ac: null, bd: null, ad: null },
      yz: { ac: null, bd: null, ad: null },
    },
    angles_deg: {
      xy: 0.08,
      xz: null,
      yz: null,
    },
    factors: {
      s_xy: 0.0014,
      s_xz: 0,
      s_yz: 0,
    },
    ...overrides,
  };
}

describe("cn", () => {
  it("returns empty string with no arguments", () => {
    expect(cn()).toBe("");
  });

  it("joins conditional classes and arrays", () => {
    expect(cn("px-2", false && "hidden", ["py-1", { "font-bold": true }])).toBe(
      "px-2 py-1 font-bold",
    );
  });

  it("merges conflicting Tailwind utility classes", () => {
    expect(cn("px-2 py-1", "px-4")).toBe("py-1 px-4");
  });
});

describe("areProfileDraftsEqual", () => {
  it("returns true for identical drafts", () => {
    expect(areProfileDraftsEqual(makeDraft(), makeDraft())).toBe(true);
  });

  it("trims profile names before comparing", () => {
    expect(
      areProfileDraftsEqual(
        makeDraft({ name: "  Voron-2.4  " }),
        makeDraft({ name: "Voron-2.4" }),
      ),
    ).toBe(true);
    expect(
      areProfileDraftsEqual(
        makeDraft({ name: "Voron-2.4" }),
        makeDraft({ name: "X1C-Demo" }),
      ),
    ).toBe(false);
  });

  it("returns false when input_mode differs", () => {
    expect(
      areProfileDraftsEqual(
        makeDraft({ input_mode: "diagonal" }),
        makeDraft({ input_mode: "angle" }),
      ),
    ).toBe(false);
  });

  it("normalizes empty strings, whitespace, undefined, NaN, Infinity, and null to null", () => {
    const draftA = makeDraft({
      measurements: {
        xy: { ac: "", bd: "   ", ad: undefined },
        xz: { ac: Number.NaN, bd: Number.POSITIVE_INFINITY, ad: "abc" },
        yz: { ac: "NaN", bd: "Infinity", ad: Number.NEGATIVE_INFINITY },
      },
      angles_deg: {
        xy: "",
        xz: undefined,
        yz: Number.NaN,
      },
      factors: {
        s_xy: "",
        s_xz: undefined,
        s_yz: Number.NaN,
      },
    });
    const draftB = makeDraft({
      measurements: {
        xy: { ac: null, bd: null, ad: null },
        xz: { ac: null, bd: null, ad: null },
        yz: { ac: null, bd: null, ad: null },
      },
      angles_deg: {
        xy: null,
        xz: null,
        yz: null,
      },
      factors: {
        s_xy: null,
        s_xz: null,
        s_yz: null,
      },
    });

    expect(areProfileDraftsEqual(draftA, draftB)).toBe(true);
  });

  it("parses trimmed numeric strings and treats -0 as equal to 0", () => {
    const draftA = makeDraft({
      measurements: {
        xy: { ac: " 141.50 ", bd: "141.3", ad: "100" },
        xz: { ac: null, bd: null, ad: null },
        yz: { ac: null, bd: null, ad: null },
      },
      angles_deg: {
        xy: " 0.080 ",
        xz: null,
        yz: null,
      },
      factors: {
        s_xy: "0.0014",
        s_xz: -0,
        s_yz: "0",
      },
    });

    expect(areProfileDraftsEqual(draftA, makeDraft())).toBe(true);
  });

  it("distinguishes null from explicit zero", () => {
    expect(
      areProfileDraftsEqual(
        makeDraft({ factors: { s_xy: null, s_xz: 0, s_yz: 0 } }),
        makeDraft({ factors: { s_xy: 0, s_xz: 0, s_yz: 0 } }),
      ),
    ).toBe(false);
  });

  it("detects differences in ac, bd, and ad plane measurements", () => {
    expect(
      areProfileDraftsEqual(
        makeDraft({
          measurements: {
            xy: { ac: 141.6, bd: 141.3, ad: 100 },
            xz: { ac: null, bd: null, ad: null },
            yz: { ac: null, bd: null, ad: null },
          },
        }),
        makeDraft(),
      ),
    ).toBe(false);
    expect(
      areProfileDraftsEqual(
        makeDraft({
          measurements: {
            xy: { ac: 141.5, bd: 141.2, ad: 100 },
            xz: { ac: null, bd: null, ad: null },
            yz: { ac: null, bd: null, ad: null },
          },
        }),
        makeDraft(),
      ),
    ).toBe(false);
    expect(
      areProfileDraftsEqual(
        makeDraft({
          measurements: {
            xy: { ac: 141.5, bd: 141.3, ad: 99.5 },
            xz: { ac: null, bd: null, ad: null },
            yz: { ac: null, bd: null, ad: null },
          },
        }),
        makeDraft(),
      ),
    ).toBe(false);
  });

  it("detects differences in angles_deg across planes", () => {
    expect(
      areProfileDraftsEqual(
        makeDraft({
          angles_deg: { xy: 0.09, xz: null, yz: null },
        }),
        makeDraft(),
      ),
    ).toBe(false);
    expect(
      areProfileDraftsEqual(
        makeDraft({
          angles_deg: { xy: 0.08, xz: 0.1, yz: null },
        }),
        makeDraft(),
      ),
    ).toBe(false);
  });

  it("detects differences in s_xy, s_xz, and s_yz factors", () => {
    expect(
      areProfileDraftsEqual(
        makeDraft({ factors: { s_xy: 0.002, s_xz: 0, s_yz: 0 } }),
        makeDraft(),
      ),
    ).toBe(false);
    expect(
      areProfileDraftsEqual(
        makeDraft({ factors: { s_xy: 0.0014, s_xz: 0.001, s_yz: 0 } }),
        makeDraft(),
      ),
    ).toBe(false);
    expect(
      areProfileDraftsEqual(
        makeDraft({ factors: { s_xy: 0.0014, s_xz: 0, s_yz: -0.001 } }),
        makeDraft(),
      ),
    ).toBe(false);
  });
});
