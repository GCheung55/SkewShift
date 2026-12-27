"""Skew calibration math and 3D inverse shear transforms for SkewShift."""

from __future__ import annotations

import math
from dataclasses import dataclass

MAX_SKEW_DEG: float = 5.0
MAX_SKEW_TANGENT: float = math.tan(math.radians(MAX_SKEW_DEG))
_TANGENT_EPS: float = 1e-12


@dataclass(frozen=True)
class SkewFactors:
    """Tangent skew factors (tan(theta)) for XY, XZ, and YZ planes."""

    s_xy: float = 0.0
    s_xz: float = 0.0
    s_yz: float = 0.0

    def is_identity(self) -> bool:
        """Return True when all skew factors are identically zero."""
        return self.s_xy == 0.0 and self.s_xz == 0.0 and self.s_yz == 0.0


def _require_positive_finite(value: float, name: str) -> float:
    if isinstance(value, bool) or not math.isfinite(value) or value <= 0.0:
        raise ValueError(f"{name} must be a finite positive number, got {value!r}")
    return float(value)


def compute_skew_from_diagonals(
    ac: float,
    bd: float,
    ad: float | None = None,
) -> float:
    """Compute skew factor s = tan(theta) from diagonal caliper measurements.

    Corner mapping per plane:
      - XY (flat): A=origin, D=+X, B=+Y, C=(+X,+Y)
      - XZ (upright): A=origin, D=+X, B=+Z, C=(+X,+Z)
      - YZ (upright): A=origin, D=+Y, B=+Z, C=(+Y,+Z)

    When `ad` is omitted, assumes AB == AD and uses the closed-form solution.
    """
    ac_val = _require_positive_finite(ac, "ac")
    bd_val = _require_positive_finite(bd, "bd")
    ac_sq = ac_val * ac_val
    bd_sq = bd_val * bd_val

    if ad is None:
        cos_alpha = (ac_sq - bd_sq) / (ac_sq + bd_sq)
    else:
        ad_val = _require_positive_finite(ad, "ad")
        ab_sq = 0.5 * (ac_sq + bd_sq) - ad_val * ad_val
        if ab_sq <= 0.0:
            raise ValueError("Invalid diagonal measurements: (AC^2 + BD^2)/2 - AD^2 must be > 0")
        ab_val = math.sqrt(ab_sq)
        cos_alpha = (ac_sq - bd_sq) / (4.0 * ab_val * ad_val)

    if abs(cos_alpha) >= 1.0:
        raise ValueError(f"Impossible calibration geometry: |cos(alpha)|={abs(cos_alpha):.6f} >= 1")

    skew = cos_alpha / math.sqrt(1.0 - cos_alpha * cos_alpha)
    if abs(skew) > MAX_SKEW_TANGENT + _TANGENT_EPS:
        angle_deg = math.degrees(math.atan(abs(skew)))
        raise ValueError(
            f"Computed skew angle {angle_deg:.3f} deg exceeds maximum allowed "
            f"{MAX_SKEW_DEG:.1f} deg"
        )
    return skew


def compute_skew_from_angle(angle_deg: float) -> float:
    """Convert a direct skew angle in degrees to tangent factor s = tan(theta)."""
    if isinstance(angle_deg, bool) or not math.isfinite(angle_deg):
        raise ValueError(f"angle_deg must be finite, got {angle_deg!r}")
    if abs(angle_deg) > MAX_SKEW_DEG:
        raise ValueError(
            f"Skew angle {angle_deg:.3f} deg exceeds maximum allowed +/-{MAX_SKEW_DEG:.1f} deg"
        )
    return math.tan(math.radians(angle_deg))


def validate_skew_factors(factors: SkewFactors, max_deg: float = MAX_SKEW_DEG) -> None:
    """Validate that all skew factors are finite and within +-max_deg."""
    if isinstance(max_deg, bool) or not math.isfinite(max_deg) or max_deg <= 0.0 or max_deg >= 90.0:
        raise ValueError(f"max_deg must be in (0, 90), got {max_deg!r}")
    limit = math.tan(math.radians(max_deg))
    for name, val in (
        ("s_xy", factors.s_xy),
        ("s_xz", factors.s_xz),
        ("s_yz", factors.s_yz),
    ):
        if isinstance(val, bool) or not math.isfinite(val):
            raise ValueError(f"{name} must be finite, got {val!r}")
        if abs(val) > limit + _TANGENT_EPS:
            deg = math.degrees(math.atan(abs(val)))
            raise ValueError(
                f"{name}={val:.6f} ({deg:.3f} deg) exceeds maximum allowed {max_deg:.1f} deg"
            )


def compensate_point(
    x: float,
    y: float,
    z: float,
    pivot_xy: tuple[float, float],
    factors: SkewFactors,
) -> tuple[float, float, float]:
    """Apply exact 3D inverse shear compensation around XY bed-center pivot (z_c = 0)."""
    _, y_c = pivot_xy
    y_comp = y - z * factors.s_yz
    x_comp = x - (y_comp - y_c) * factors.s_xy - z * factors.s_xz
    return (x_comp, y_comp, z)
