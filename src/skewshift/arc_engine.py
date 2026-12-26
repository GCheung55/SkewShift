"""Chord-error-bounded G17 G2/G3 arc linearization for SkewShift."""

from __future__ import annotations

import math
from collections.abc import Iterator

_ZERO_RADIUS_EPS = 1e-7
_FULL_CIRCLE_EPS = 1e-5
_ROUNDING_CHORD_TOL = 1e-4
_IJ_RADIUS_ABS_TOL = 5e-3
_IJ_RADIUS_REL_TOL = 1e-4
_IJ_RADIUS_MAX_TOL = 5e-2

MAX_ARC_RADIUS_MM = 1_000_000.0
MAX_ARC_SEGMENTS = 10_000


def _wrap_sweep(theta_start: float, theta_end: float, clockwise: bool) -> float:
    """Wrap angular sweep into [-2*pi, 0) for CW or (0, 2*pi] for CCW."""
    delta = theta_end - theta_start
    two_pi = 2.0 * math.pi
    if clockwise:
        while delta >= 0.0:
            delta -= two_pi
        while delta < -two_pi:
            delta += two_pi
    else:
        while delta <= 0.0:
            delta += two_pi
        while delta > two_pi:
            delta -= two_pi
    return delta


def _resolve_center_ij(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    center_ij: tuple[float, float],
    clockwise: bool,
    max_radius_mm: float = MAX_ARC_RADIUS_MM,
) -> tuple[float, float, float, float, float]:
    i_off, j_off = center_ij
    if not (math.isfinite(i_off) and math.isfinite(j_off)):
        raise ValueError(f"Arc I/J offsets must be finite, got {center_ij!r}")
    radius = math.hypot(i_off, j_off)
    if not math.isfinite(radius):
        raise ValueError(f"Arc radius overflow from I/J={center_ij!r}")
    if radius <= _ZERO_RADIUS_EPS:
        raise ValueError(f"Degenerate arc radius R={radius} from I/J={center_ij!r}")
    if radius > max_radius_mm:
        raise ValueError(f"Arc radius {radius:g} mm exceeds maximum allowed {max_radius_mm:g} mm")

    cx = x0 + i_off
    cy = y0 + j_off
    dx = x1 - x0
    dy = y1 - y0
    if not (math.isfinite(cx) and math.isfinite(cy) and math.isfinite(dx) and math.isfinite(dy)):
        raise ValueError("Arc center or endpoint displacement overflowed")

    dx0 = x0 - cx
    dy0 = y0 - cy
    dx1 = x1 - cx
    dy1 = y1 - cy
    if not (
        math.isfinite(dx0) and math.isfinite(dy0) and math.isfinite(dx1) and math.isfinite(dy1)
    ):
        raise ValueError("Arc relative endpoint coordinates overflowed")

    theta_start = math.atan2(dy0, dx0)
    r_end = math.hypot(dx1, dy1)
    if not math.isfinite(r_end):
        raise ValueError("Arc end radius overflowed")
    radius_tol = max(_IJ_RADIUS_ABS_TOL, min(_IJ_RADIUS_MAX_TOL, _IJ_RADIUS_REL_TOL * radius))
    radius_diff = abs(r_end - radius)
    if radius_diff > radius_tol:
        raise ValueError(
            f"Inconsistent I/J arc radii: start R={radius:.6f} mm, end R={r_end:.6f} mm "
            f"(diff={radius_diff:.6f} mm > {radius_tol:.6f} mm)"
        )

    chord = math.hypot(dx, dy)
    if not math.isfinite(chord):
        raise ValueError("Arc chord length overflowed")
    if chord <= _FULL_CIRCLE_EPS:
        if radius > _FULL_CIRCLE_EPS:
            delta_phi = -2.0 * math.pi if clockwise else 2.0 * math.pi
        else:
            delta_phi = 0.0
    else:
        theta_end = math.atan2(dy1, dx1)
        if abs(theta_end - theta_start) <= 1e-12:
            delta_phi = 0.0
        else:
            delta_phi = _wrap_sweep(theta_start, theta_end, clockwise)

    return cx, cy, radius, theta_start, delta_phi


def _resolve_center_r(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    radius_r: float,
    clockwise: bool,
    max_radius_mm: float = MAX_ARC_RADIUS_MM,
) -> tuple[float, float, float, float, float]:
    if not math.isfinite(radius_r) or radius_r == 0.0:
        raise ValueError(f"Arc R parameter must be finite and non-zero, got {radius_r!r}")

    r_abs = abs(radius_r)
    if r_abs > max_radius_mm:
        raise ValueError(f"Arc radius {r_abs:g} mm exceeds maximum allowed {max_radius_mm:g} mm")

    dx = x1 - x0
    dy = y1 - y0
    if not (math.isfinite(dx) and math.isfinite(dy)):
        raise ValueError("Arc endpoint displacement overflowed")
    chord = math.hypot(dx, dy)
    if not math.isfinite(chord):
        raise ValueError("Arc chord length overflowed")
    if chord <= _ZERO_RADIUS_EPS:
        raise ValueError(
            "Degenerate R-format arc: start and end points coincide (full circles require I/J)"
        )

    half_chord = 0.5 * chord
    if r_abs < half_chord - _ROUNDING_CHORD_TOL:
        raise ValueError(f"Impossible R-format arc: |R|={r_abs:.6f} < chord/2={half_chord:.6f}")

    if r_abs <= half_chord:
        h = 0.0
    else:
        # Factor sqrt(r^2 - (d/2)^2) = r * sqrt(((r - d/2) / r) * (1 + (d/2) / r))
        # to avoid intermediate r*r overflow while preserving precision near r == d/2.
        h = r_abs * math.sqrt(((r_abs - half_chord) / r_abs) * (1.0 + half_chord / r_abs))
    mx = 0.5 * x0 + 0.5 * x1
    my = 0.5 * y0 + 0.5 * y1
    nx = -dy / chord
    ny = dx / chord

    # In XY (G17): minor arcs (R > 0) center to the left for CCW (G3) and right for CW (G2);
    # major arcs (R < 0) select the opposite center.
    sigma = 1.0 if ((not clockwise and radius_r > 0.0) or (clockwise and radius_r < 0.0)) else -1.0
    cx = mx + sigma * h * nx
    cy = my + sigma * h * ny
    if not (math.isfinite(cx) and math.isfinite(cy)):
        raise ValueError("Arc center coordinates overflowed")

    dx0 = x0 - cx
    dy0 = y0 - cy
    dx1 = x1 - cx
    dy1 = y1 - cy
    if not (
        math.isfinite(dx0) and math.isfinite(dy0) and math.isfinite(dx1) and math.isfinite(dy1)
    ):
        raise ValueError("Arc relative endpoint coordinates overflowed")

    radius = math.hypot(dx0, dy0)
    if not math.isfinite(radius) or radius <= _ZERO_RADIUS_EPS:
        raise ValueError(f"Invalid resolved arc radius R={radius}")
    if radius > max_radius_mm * (1.0 + 1e-9):
        raise ValueError(f"Arc radius {radius:g} mm exceeds maximum allowed {max_radius_mm:g} mm")

    theta_start = math.atan2(dy0, dx0)
    if h == 0.0:
        delta_phi = -math.pi if clockwise else math.pi
    else:
        theta_end = math.atan2(dy1, dx1)
        delta_phi = _wrap_sweep(theta_start, theta_end, clockwise)
    return cx, cy, radius, theta_start, delta_phi


def _plan_arc_linearization(
    start_xyz: tuple[float, float, float],
    end_xyz: tuple[float, float, float],
    center_ij: tuple[float, float] | None,
    radius_r: float | None,
    clockwise: bool,
    e_delta: float,
    tolerance_mm: float,
    min_segment_mm: float,
    max_radius_mm: float = MAX_ARC_RADIUS_MM,
    max_segments: int = MAX_ARC_SEGMENTS,
) -> tuple[
    float,
    float,
    float,
    float,
    float,
    int,
    tuple[float, float, float],
    tuple[float, float, float],
]:
    if (center_ij is None) == (radius_r is None):
        raise ValueError("Specify exactly one of center_ij or radius_r")
    if not (math.isfinite(tolerance_mm) and tolerance_mm > 0.0):
        raise ValueError(f"tolerance_mm must be > 0, got {tolerance_mm!r}")
    if not (math.isfinite(min_segment_mm) and min_segment_mm > 0.0):
        raise ValueError(f"min_segment_mm must be > 0, got {min_segment_mm!r}")
    if not math.isfinite(e_delta):
        raise ValueError(f"e_delta must be finite, got {e_delta!r}")
    if not (math.isfinite(max_radius_mm) and max_radius_mm > 0.0):
        raise ValueError(f"max_radius_mm must be finite and > 0, got {max_radius_mm!r}")
    if isinstance(max_segments, bool) or not isinstance(max_segments, int) or max_segments < 1:
        raise ValueError(f"max_segments must be an integer >= 1, got {max_segments!r}")

    x0, y0, z0 = start_xyz
    x1, y1, z1 = end_xyz
    for coord in (x0, y0, z0, x1, y1, z1):
        if not math.isfinite(coord):
            raise ValueError("Arc start/end coordinates must be finite")
    if not math.isfinite(z1 - z0):
        raise ValueError("Arc Z displacement overflowed")

    if center_ij is not None:
        cx, cy, radius, theta_start, delta_phi = _resolve_center_ij(
            x0, y0, x1, y1, center_ij, clockwise, max_radius_mm=max_radius_mm
        )
    else:
        assert radius_r is not None
        cx, cy, radius, theta_start, delta_phi = _resolve_center_r(
            x0, y0, x1, y1, radius_r, clockwise, max_radius_mm=max_radius_mm
        )

    cos_arg = max(-1.0, min(1.0, 1.0 - tolerance_mm / radius))
    dtheta_max = 2.0 * math.acos(cos_arg)
    abs_sweep = abs(delta_phi)

    arc_len = radius * abs_sweep
    if not math.isfinite(arc_len):
        raise ValueError(f"Arc length overflow for radius={radius:g}, sweep={abs_sweep:g}")
    n_len_float = arc_len / min_segment_mm
    if not math.isfinite(n_len_float):
        raise ValueError(
            f"Arc segment count overflow for radius={radius:g}, min_segment_mm={min_segment_mm:g}"
        )

    if dtheta_max > 0.0:
        n_tol_float = abs_sweep / dtheta_max
        if not math.isfinite(n_tol_float):
            raise ValueError(
                f"Arc tolerance segment count overflow for sweep={abs_sweep:g}, "
                f"dtheta_max={dtheta_max:g}"
            )
        n_tol = math.ceil(n_tol_float)
    else:
        n_tol = 1

    n_len = math.floor(n_len_float)
    n_segments = max(1, min(n_tol, n_len))
    if n_segments > max_segments:
        raise ValueError(
            f"Arc requires {n_segments} segments, exceeding maximum allowed {max_segments}"
        )

    return cx, cy, radius, theta_start, delta_phi, n_segments, start_xyz, end_xyz


def _generate_arc_vertices(
    cx: float,
    cy: float,
    radius: float,
    theta_start: float,
    delta_phi: float,
    n_segments: int,
    start_xyz: tuple[float, float, float],
    end_xyz: tuple[float, float, float],
    e_delta: float,
) -> Iterator[tuple[float, float, float, float]]:
    _, _, z0 = start_xyz
    x1, y1, z1 = end_xyz
    dz = z1 - z0
    for idx in range(1, n_segments):
        frac = idx / n_segments
        theta = theta_start + frac * delta_phi
        vx = cx + radius * math.cos(theta)
        vy = cy + radius * math.sin(theta)
        vz = z0 + frac * dz
        ve = frac * e_delta
        if not (
            math.isfinite(vx) and math.isfinite(vy) and math.isfinite(vz) and math.isfinite(ve)
        ):
            raise ValueError("Non-finite vertex generated during arc linearization")
        yield (vx, vy, vz, ve)

    yield (x1, y1, z1, e_delta)


def iter_linearized_arc(
    start_xyz: tuple[float, float, float],
    end_xyz: tuple[float, float, float],
    center_ij: tuple[float, float] | None,
    radius_r: float | None,
    clockwise: bool,
    e_delta: float,
    tolerance_mm: float,
    min_segment_mm: float,
    *,
    max_radius_mm: float = MAX_ARC_RADIUS_MM,
    max_segments: int = MAX_ARC_SEGMENTS,
) -> Iterator[tuple[float, float, float, float]]:
    """Lazily linearize a G17 G2/G3 circular/helical arc into G1 chord vertices.

    Validates geometry, finiteness, and radius/segment bounds eagerly before returning
    a non-empty iterator of `(x, y, z, cum_e_delta)` endpoints whose final element
    exactly equals `(end_x, end_y, end_z, e_delta)`.
    """
    cx, cy, radius, theta_start, delta_phi, n_segments, start_xyz, end_xyz = (
        _plan_arc_linearization(
            start_xyz=start_xyz,
            end_xyz=end_xyz,
            center_ij=center_ij,
            radius_r=radius_r,
            clockwise=clockwise,
            e_delta=e_delta,
            tolerance_mm=tolerance_mm,
            min_segment_mm=min_segment_mm,
            max_radius_mm=max_radius_mm,
            max_segments=max_segments,
        )
    )
    return _generate_arc_vertices(
        cx, cy, radius, theta_start, delta_phi, n_segments, start_xyz, end_xyz, e_delta
    )


def linearize_arc(
    start_xyz: tuple[float, float, float],
    end_xyz: tuple[float, float, float],
    center_ij: tuple[float, float] | None,
    radius_r: float | None,
    clockwise: bool,
    e_delta: float,
    tolerance_mm: float,
    min_segment_mm: float,
    *,
    max_radius_mm: float = MAX_ARC_RADIUS_MM,
    max_segments: int = MAX_ARC_SEGMENTS,
) -> list[tuple[float, float, float, float]]:
    """Linearize a G17 G2/G3 circular/helical arc into G1 chord vertices.

    Returns a non-empty list of `(x, y, z, cum_e_delta)` endpoints where the final
    element exactly equals `(end_x, end_y, end_z, e_delta)`.
    """
    return list(
        iter_linearized_arc(
            start_xyz=start_xyz,
            end_xyz=end_xyz,
            center_ij=center_ij,
            radius_r=radius_r,
            clockwise=clockwise,
            e_delta=e_delta,
            tolerance_mm=tolerance_mm,
            min_segment_mm=min_segment_mm,
            max_radius_mm=max_radius_mm,
            max_segments=max_segments,
        )
    )
