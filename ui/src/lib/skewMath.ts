import type { SkewFactors, SkewPlane } from "../contracts/profiles";

export const MAX_SKEW_DEG = 5.0;
export const MAX_SKEW_TANGENT = Math.tan((MAX_SKEW_DEG * Math.PI) / 180);
export const TANGENT_EPS = 1e-12;

function requirePositiveFinite(value: number, name: string): number {
  if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) {
    throw new Error(
      `${name} must be a finite positive number, got ${String(value)}`,
    );
  }
  return value;
}

/**
 * Compute skew factor s = tan(theta) from diagonal caliper measurements.
 * Mirrors `src/skewshift/math_skew.py:compute_skew_from_diagonals`.
 *
 * When `ad` is omitted or null, assumes AB === AD and uses the closed-form solution.
 */
export function computeSkewFromDiagonals(
  ac: number,
  bd: number,
  ad: number | null = null,
): number {
  const acVal = requirePositiveFinite(ac, "ac");
  const bdVal = requirePositiveFinite(bd, "bd");
  const acSq = acVal * acVal;
  const bdSq = bdVal * bdVal;

  let cosAlpha: number;
  if (ad === null) {
    cosAlpha = (acSq - bdSq) / (acSq + bdSq);
  } else {
    const adVal = requirePositiveFinite(ad, "ad");
    const abSq = 0.5 * (acSq + bdSq) - adVal * adVal;
    if (abSq <= 0) {
      throw new Error(
        "Invalid diagonal measurements: (AC^2 + BD^2)/2 - AD^2 must be > 0",
      );
    }
    const abVal = Math.sqrt(abSq);
    cosAlpha = (acSq - bdSq) / (4 * abVal * adVal);
  }

  if (Math.abs(cosAlpha) >= 1) {
    throw new Error(
      `Impossible calibration geometry: |cos(alpha)|=${Math.abs(cosAlpha).toFixed(6)} >= 1`,
    );
  }

  const skew = cosAlpha / Math.sqrt(1 - cosAlpha * cosAlpha);
  if (Math.abs(skew) > MAX_SKEW_TANGENT + TANGENT_EPS) {
    const angleDeg = (Math.atan(Math.abs(skew)) * 180) / Math.PI;
    throw new Error(
      `Computed skew angle ${angleDeg.toFixed(3)} deg exceeds maximum allowed ${MAX_SKEW_DEG.toFixed(1)} deg`,
    );
  }
  return skew;
}

/**
 * Convert a direct skew angle in degrees to tangent factor s = tan(theta).
 * Mirrors `src/skewshift/math_skew.py:compute_skew_from_angle`.
 */
export function computeSkewFromAngle(angleDeg: number): number {
  if (typeof angleDeg !== "number" || !Number.isFinite(angleDeg)) {
    throw new Error(`angle_deg must be finite, got ${String(angleDeg)}`);
  }
  if (Math.abs(angleDeg) > MAX_SKEW_DEG) {
    throw new Error(
      `Skew angle ${angleDeg.toFixed(3)} deg exceeds maximum allowed +/-${MAX_SKEW_DEG.toFixed(1)} deg`,
    );
  }
  return Math.tan((angleDeg * Math.PI) / 180);
}

/**
 * Validate that all skew factors are finite and within +-maxDeg.
 * Mirrors `src/skewshift/math_skew.py:validate_skew_factors`.
 */
export function validateSkewFactors(
  factors: SkewFactors,
  maxDeg: number = MAX_SKEW_DEG,
): void {
  if (
    typeof maxDeg !== "number" ||
    !Number.isFinite(maxDeg) ||
    maxDeg <= 0 ||
    maxDeg >= 90
  ) {
    throw new Error(`max_deg must be in (0, 90), got ${String(maxDeg)}`);
  }
  const limit = Math.tan((maxDeg * Math.PI) / 180);
  const entries: readonly [keyof SkewFactors, number][] = [
    ["s_xy", factors.s_xy],
    ["s_xz", factors.s_xz],
    ["s_yz", factors.s_yz],
  ];
  for (const [name, val] of entries) {
    if (typeof val !== "number" || !Number.isFinite(val)) {
      throw new Error(`${name} must be finite, got ${String(val)}`);
    }
    if (Math.abs(val) > limit + TANGENT_EPS) {
      const deg = (Math.atan(Math.abs(val)) * 180) / Math.PI;
      throw new Error(
        `${name}=${val.toFixed(6)} (${deg.toFixed(3)} deg) exceeds maximum allowed ${maxDeg.toFixed(1)} deg`,
      );
    }
  }
}

/**
 * Return active skew planes (where |s_<plane>| > 0) in canonical order.
 */
export function getActivePlanes(factors: SkewFactors): SkewPlane[] {
  const planes: SkewPlane[] = [];
  if (Math.abs(factors.s_xy) > 0) {
    planes.push("xy");
  }
  if (Math.abs(factors.s_xz) > 0) {
    planes.push("xz");
  }
  if (Math.abs(factors.s_yz) > 0) {
    planes.push("yz");
  }
  return planes;
}

/**
 * Return true when all three skew factors are identically zero.
 */
export function isIdentityFactors(factors: SkewFactors): boolean {
  return factors.s_xy === 0 && factors.s_xz === 0 && factors.s_yz === 0;
}
