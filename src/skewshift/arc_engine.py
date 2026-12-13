"""Chord-error-bounded G17 G2/G3 arc linearization for SkewShift."""

from __future__ import annotations

import math

_ZERO_RADIUS_EPS = 1e-7
_FULL_CIRCLE_EPS = 1e-5
_ROUNDING_CHORD_TOL = 1e-4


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
) -> tuple[float, float, float, float, float]:
    i_off, j_off = center_ij
    if not (math.isfinite(i_off) and math.isfinite(j_off)):
        raise ValueError(f"Arc I/J offsets must be finite, got {center_ij!r}")
    radius = math.hypot(i_off, j_off)
    if radius <= _ZERO_RADIUS_EPS:
        raise ValueError(f"Degenerate arc radius R={radius} from I/J={center_ij!r}")

    cx = x0 + i_off
    cy = y0 + j_off
    theta_start = math.atan2(y0 - cy, x0 - cx)

    chord = math.hypot(x1 - x0, y1 - y0)
    if radius > _FULL_CIRCLE_EPS and chord <= _FULL_CIRCLE_EPS:
        delta_phi = -2.0 * math.pi if clockwise else 2.0 * math.pi
    else:
        theta_end = math.atan2(y1 - cy, x1 - cx)
        delta_phi = _wrap_sweep(theta_start, theta_end, clockwise)

    return cx, cy, radius, theta_start, delta_phi


def _resolve_center_r(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    radius_r: float,
    clockwise: bool,
) -> tuple[float, float, float, float, float]:
    if not math.isfinite(radius_r) or radius_r == 0.0:
        raise ValueError(f"Arc R parameter must be finite and non-zero, got {radius_r!r}")

    dx = x1 - x0
    dy = y1 - y0
    chord = math.hypot(dx, dy)
    if chord <= _ZERO_RADIUS_EPS:
        raise ValueError(
            "Degenerate R-format arc: start and end points coincide (full circles require I/J)"
        )

    r_abs = abs(radius_r)
    half_chord = 0.5 * chord
    if r_abs < half_chord - _ROUNDING_CHORD_TOL:
        raise ValueError(
            f"Impossible R-format arc: |R|={r_abs:.6f} < chord/2={half_chord:.6f}"
        )

    h = 0.0 if r_abs <= half_chord else math.sqrt(r_abs * r_abs - half_chord * half_chord)
    mx = 0.5 * (x0 + x1)
    my = 0.5 * (y0 + y1)
    nx = -dy / chord
    ny = dx / chord

    # In XY (G17): minor arcs (R > 0) center to the left for CCW (G3) and right for CW (G2);
    # major arcs (R < 0) select the opposite center.
    sigma = 1.0 if ((not clockwise and radius_r > 0.0) or (clockwise and radius_r < 0.0)) else -1.0
    cx = mx + sigma * h * nx
    cy = my + sigma * h * ny

    radius = math.hypot(x0 - cx, y0 - cy)
    theta_start = math.atan2(y0 - cy, x0 - cx)
    theta_end = math.atan2(y1 - cy, x1 - cx)
    delta_phi = _wrap_sweep(theta_start, theta_end, clockwise)
    return cx, cy, radius, theta_start, delta_phi


def linearize_arc(
    start_xyz: tuple[float, float, float],
    end_xyz: tuple[float, float, float],
    center_ij: tuple[float, float] | None,
    radius_r: float | None,
    clockwise: bool,
    e_delta: float,
    tolerance_mm: float,
    min_segment_mm: float,
) -> list[tuple[float, float, float, float]]:
    """Linearize a G17 G2/G3 circular/helical arc into G1 chord vertices.

    Returns a non-empty list of `(x, y, z, cum_e_delta)` endpoints where the final
    element exactly equals `(end_x, end_y, end_z, e_delta)`.
    """
    if (center_ij is None) == (radius_r is None):
        raise ValueError("Specify exactly one of center_ij or radius_r")
    if not (math.isfinite(tolerance_mm) and tolerance_mm > 0.0):
        raise ValueError(f"tolerance_mm must be > 0, got {tolerance_mm!r}")
    if not (math.isfinite(min_segment_mm) and min_segment_mm > 0.0):
        raise ValueError(f"min_segment_mm must be > 0, got {min_segment_mm!r}")
    if not math.isfinite(e_delta):
        raise ValueError(f"e_delta must be finite, got {e_delta!r}")

    x0, y0, z0 = start_xyz
    x1, y1, z1 = end_xyz
    for coord in (x0, y0, z0, x1, y1, z1):
        if not math.isfinite(coord):
            raise ValueError("Arc start/end coordinates must be finite")

    if center_ij is not None:
        cx, cy, radius, theta_start, delta_phi = _resolve_center_ij(
            x0, y0, x1, y1, center_ij, clockwise
        )
    else:
        assert radius_r is not None
        cx, cy, radius, theta_start, delta_phi = _resolve_center_r(
            x0, y0, x1, y1, radius_r, clockwise
        )

    cos_arg = max(-1.0, min(1.0, 1.0 - tolerance_mm / radius))
    dtheta_max = 2.0 * math.acos(cos_arg)
    abs_sweep = abs(delta_phi)
    n_tol = math.ceil(abs_sweep / dtheta_max) if dtheta_max > 0.0 else 1
    n_len = math.floor((radius * abs_sweep) / min_segment_mm)
    n_segments = max(1, min(n_tol, n_len))

    vertices: list[tuple[float, float, float, float]] = []
    dz = z1 - z0
    for idx in range(1, n_segments):
        frac = idx / n_segments
        theta = theta_start + frac * delta_phi
        vx = cx + radius * math.cos(theta)
        vy = cy + radius * math.sin(theta)
        vz = z0 + frac * dz
        ve = frac * e_delta
        vertices.append((vx, vy, vz, ve))

    vertices.append((x1, y1, z1, e_delta))
    return vertices
