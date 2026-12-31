import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

export type NumericDraftInput = number | string | null | undefined;

export interface DiagonalDraftComparable {
  ac: NumericDraftInput;
  bd: NumericDraftInput;
  ad: NumericDraftInput;
}

export interface ProfileDraftComparable {
  name: string;
  input_mode: "diagonal" | "angle" | "tangent";
  measurements: {
    xy: DiagonalDraftComparable;
    xz: DiagonalDraftComparable;
    yz: DiagonalDraftComparable;
  };
  angles_deg: {
    xy: NumericDraftInput;
    xz: NumericDraftInput;
    yz: NumericDraftInput;
  };
  factors: {
    s_xy: NumericDraftInput;
    s_xz: NumericDraftInput;
    s_yz: NumericDraftInput;
  };
}

const PLANES = ["xy", "xz", "yz"] as const;

function normalizeNumeric(value: NumericDraftInput): number | null {
  if (value === null || value === undefined) {
    return null;
  }
  let num: number;
  if (typeof value === "string") {
    const trimmed = value.trim();
    if (trimmed === "") {
      return null;
    }
    num = Number(trimmed);
  } else {
    num = value;
  }
  if (!Number.isFinite(num)) {
    return null;
  }
  return num === 0 ? 0 : num;
}

export function areProfileDraftsEqual(
  a: ProfileDraftComparable,
  b: ProfileDraftComparable,
): boolean {
  if (a.name.trim() !== b.name.trim()) {
    return false;
  }
  if (a.input_mode !== b.input_mode) {
    return false;
  }
  for (const plane of PLANES) {
    const ma = a.measurements[plane];
    const mb = b.measurements[plane];
    if (
      normalizeNumeric(ma.ac) !== normalizeNumeric(mb.ac) ||
      normalizeNumeric(ma.bd) !== normalizeNumeric(mb.bd) ||
      normalizeNumeric(ma.ad) !== normalizeNumeric(mb.ad)
    ) {
      return false;
    }
    if (
      normalizeNumeric(a.angles_deg[plane]) !==
      normalizeNumeric(b.angles_deg[plane])
    ) {
      return false;
    }
  }
  return (
    normalizeNumeric(a.factors.s_xy) === normalizeNumeric(b.factors.s_xy) &&
    normalizeNumeric(a.factors.s_xz) === normalizeNumeric(b.factors.s_xz) &&
    normalizeNumeric(a.factors.s_yz) === normalizeNumeric(b.factors.s_yz)
  );
}
