import { describe, expect, it } from "vitest";
import {
  computeSkewFromAngle,
  computeSkewFromDiagonals,
  getActivePlanes,
  isIdentityFactors,
  MAX_SKEW_DEG,
  MAX_SKEW_TANGENT,
  TANGENT_EPS,
  validateSkewFactors,
} from "../lib/skewMath";

const PARITY_TOL = 1e-12;

describe("skewMath constants", () => {
  it("matches math_skew.py constants within 1e-12", () => {
    expect(MAX_SKEW_DEG).toBe(5.0);
    expect(TANGENT_EPS).toBe(1e-12);
    expect(Math.abs(MAX_SKEW_TANGENT - 0.087488663525924)).toBeLessThan(
      PARITY_TOL,
    );
  });
});

describe("computeSkewFromDiagonals", () => {
  it("matches math_skew.py for equal-leg and explicit-AD inputs within 1e-12", () => {
    expect(
      Math.abs(computeSkewFromDiagonals(141.5, 141.3) - 0.0014144278644289314),
    ).toBeLessThan(PARITY_TOL);
    expect(
      Math.abs(
        computeSkewFromDiagonals(141.6, 141.2, 100.0) - 0.0028288601008081295,
      ),
    ).toBeLessThan(PARITY_TOL);
    expect(
      Math.abs(
        computeSkewFromDiagonals(112.0, 111.5, 100.0) - 0.005600905624442133,
      ),
    ).toBeLessThan(PARITY_TOL);
    expect(
      Math.abs(
        computeSkewFromDiagonals(141.2, 141.6, 100.0) - -0.0028288601008081295,
      ),
    ).toBeLessThan(PARITY_TOL);
  });

  it("returns 0 when diagonals are equal", () => {
    expect(computeSkewFromDiagonals(141.421356, 141.421356)).toBe(0);
    expect(computeSkewFromDiagonals(141.421356, 141.421356, 100)).toBe(0);
  });

  it("accepts skew right at MAX_SKEW_TANGENT boundary and rejects beyond TANGENT_EPS", () => {
    // Construct square with side 100 and angle 5.0 deg exactly
    const sin5 = Math.sin((5.0 * Math.PI) / 180);
    const ac = 100 * Math.sqrt(2 + 2 * sin5);
    const bd = 100 * Math.sqrt(2 - 2 * sin5);
    expect(
      Math.abs(computeSkewFromDiagonals(ac, bd) - MAX_SKEW_TANGENT),
    ).toBeLessThan(PARITY_TOL);

    const sinOver = Math.sin((5.01 * Math.PI) / 180);
    const acOver = 100 * Math.sqrt(2 + 2 * sinOver);
    const bdOver = 100 * Math.sqrt(2 - 2 * sinOver);
    expect(() => computeSkewFromDiagonals(acOver, bdOver)).toThrow(
      /exceeds maximum allowed 5\.0 deg/,
    );
  });

  it("rejects non-positive, non-finite, and non-number inputs", () => {
    expect(() => computeSkewFromDiagonals(0, 141)).toThrow(/ac must be/);
    expect(() => computeSkewFromDiagonals(-10, 141)).toThrow(/ac must be/);
    expect(() => computeSkewFromDiagonals(Number.NaN, 141)).toThrow(
      /ac must be/,
    );
    expect(() =>
      computeSkewFromDiagonals(141, Number.POSITIVE_INFINITY),
    ).toThrow(/bd must be/);
    expect(() => computeSkewFromDiagonals(141, 141, 0)).toThrow(/ad must be/);
    expect(() => computeSkewFromDiagonals(141, 141, -1)).toThrow(/ad must be/);
    expect(() =>
      computeSkewFromDiagonals("141" as unknown as number, 141),
    ).toThrow(/ac must be/);
    expect(() =>
      computeSkewFromDiagonals(true as unknown as number, 141),
    ).toThrow(/ac must be/);
    expect(() =>
      computeSkewFromDiagonals(141, false as unknown as number),
    ).toThrow(/bd must be/);
    expect(() =>
      computeSkewFromDiagonals(141, 141, true as unknown as number),
    ).toThrow(/ad must be/);
  });

  it("rejects invalid AD geometry where (AC^2 + BD^2)/2 - AD^2 <= 0", () => {
    expect(() => computeSkewFromDiagonals(100, 100, 100)).toThrow(
      /Invalid diagonal measurements/,
    );
    expect(() => computeSkewFromDiagonals(100, 100, 120)).toThrow(
      /Invalid diagonal measurements/,
    );
  });

  it("rejects impossible geometry where |cos(alpha)| >= 1", () => {
    // With ad close to sqrt((ac^2 + bd^2)/2), ab becomes tiny and cosAlpha > 1
    expect(() => computeSkewFromDiagonals(140, 100, 121.6)).toThrow(
      /Impossible calibration geometry/,
    );
  });
});

describe("computeSkewFromAngle", () => {
  it("matches math_skew.py within 1e-12", () => {
    expect(
      Math.abs(computeSkewFromAngle(0.5) - 0.00872686779075879),
    ).toBeLessThan(PARITY_TOL);
    expect(
      Math.abs(computeSkewFromAngle(-2.25) - -0.03929010700766964),
    ).toBeLessThan(PARITY_TOL);
    expect(
      Math.abs(computeSkewFromAngle(5.0) - 0.087488663525924),
    ).toBeLessThan(PARITY_TOL);
    expect(computeSkewFromAngle(0)).toBe(0);
  });

  it("rejects angles beyond +/-5.0 deg or non-finite values", () => {
    expect(() => computeSkewFromAngle(5.0001)).toThrow(
      /exceeds maximum allowed \+\/-5\.0 deg/,
    );
    expect(() => computeSkewFromAngle(-5.1)).toThrow(
      /exceeds maximum allowed \+\/-5\.0 deg/,
    );
    expect(() => computeSkewFromAngle(Number.NaN)).toThrow(/must be finite/);
    expect(() => computeSkewFromAngle(Number.POSITIVE_INFINITY)).toThrow(
      /must be finite/,
    );
    expect(() => computeSkewFromAngle("1" as unknown as number)).toThrow(
      /must be finite/,
    );
    expect(() => computeSkewFromAngle(true as unknown as number)).toThrow(
      /must be finite/,
    );
    expect(() => computeSkewFromAngle(false as unknown as number)).toThrow(
      /must be finite/,
    );
  });
});

describe("validateSkewFactors", () => {
  it("accepts zero, valid factors, and boundary + TANGENT_EPS", () => {
    expect(() =>
      validateSkewFactors({ s_xy: 0, s_xz: 0, s_yz: 0 }),
    ).not.toThrow();
    expect(() =>
      validateSkewFactors({
        s_xy: MAX_SKEW_TANGENT + TANGENT_EPS * 0.5,
        s_xz: -MAX_SKEW_TANGENT,
        s_yz: 0.01,
      }),
    ).not.toThrow();
  });

  it("rejects factors exceeding maxDeg + TANGENT_EPS", () => {
    expect(() =>
      validateSkewFactors({
        s_xy: MAX_SKEW_TANGENT + TANGENT_EPS * 2,
        s_xz: 0,
        s_yz: 0,
      }),
    ).toThrow(/s_xy=.*exceeds maximum allowed 5\.0 deg/);
    expect(() =>
      validateSkewFactors({ s_xy: 0, s_xz: 0.05, s_yz: 0 }, 2.0),
    ).toThrow(/s_xz=.*exceeds maximum allowed 2\.0 deg/);
  });

  it("rejects invalid maxDeg and non-finite factors", () => {
    expect(() => validateSkewFactors({ s_xy: 0, s_xz: 0, s_yz: 0 }, 0)).toThrow(
      /max_deg must be in \(0, 90\)/,
    );
    expect(() =>
      validateSkewFactors({ s_xy: 0, s_xz: 0, s_yz: 0 }, 90),
    ).toThrow(/max_deg must be in \(0, 90\)/);
    expect(() =>
      validateSkewFactors({ s_xy: 0, s_xz: 0, s_yz: 0 }, Number.NaN),
    ).toThrow(/max_deg must be in \(0, 90\)/);
    expect(() =>
      validateSkewFactors({
        s_xy: 0,
        s_xz: Number.POSITIVE_INFINITY,
        s_yz: 0,
      }),
    ).toThrow(/s_xz must be finite/);
    expect(() =>
      validateSkewFactors({
        s_xy: 0,
        s_xz: 0,
        s_yz: "0" as unknown as number,
      }),
    ).toThrow(/s_yz must be finite/);
    expect(() =>
      validateSkewFactors({
        s_xy: true as unknown as number,
        s_xz: 0,
        s_yz: 0,
      }),
    ).toThrow(/s_xy must be finite/);
    expect(() =>
      validateSkewFactors(
        { s_xy: 0, s_xz: 0, s_yz: 0 },
        false as unknown as number,
      ),
    ).toThrow(/max_deg must be in \(0, 90\)/);
  });
});

describe("getActivePlanes and isIdentityFactors", () => {
  it("reports identity factors accurately (including -0)", () => {
    expect(isIdentityFactors({ s_xy: 0, s_xz: -0, s_yz: 0 })).toBe(true);
    expect(isIdentityFactors({ s_xy: 1e-9, s_xz: 0, s_yz: 0 })).toBe(false);
  });

  it("returns active planes in canonical xy, xz, yz order", () => {
    expect(getActivePlanes({ s_xy: 0, s_xz: 0, s_yz: 0 })).toEqual([]);
    expect(getActivePlanes({ s_xy: 0.01, s_xz: 0, s_yz: 0 })).toEqual(["xy"]);
    expect(getActivePlanes({ s_xy: 0, s_xz: -0.002, s_yz: 0.003 })).toEqual([
      "xz",
      "yz",
    ]);
    expect(getActivePlanes({ s_xy: 0.001, s_xz: 0.002, s_yz: 0.003 })).toEqual([
      "xy",
      "xz",
      "yz",
    ]);
  });
});
