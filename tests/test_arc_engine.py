"""Unit and property-based tests for skewshift.arc_engine."""

from __future__ import annotations

import math
import random

import pytest

from skewshift.arc_engine import (
    MAX_ARC_RADIUS_MM,
    MAX_ARC_SEGMENTS,
    iter_linearized_arc,
    linearize_arc,
)


def _max_chord_radial_error(
    cx: float,
    cy: float,
    radius: float,
    x0: float,
    y0: float,
    vertices: list[tuple[float, float, float, float]],
) -> float:
    max_err = 0.0
    px, py = x0, y0
    for vx, vy, _, _ in vertices:
        mx, my = 0.5 * (px + vx), 0.5 * (py + vy)
        err = abs(radius - math.hypot(mx - cx, my - cy))
        if err > max_err:
            max_err = err
        px, py = vx, vy
    return max_err


def test_ij_quarter_circle_ccw_and_cw() -> None:
    verts_ccw = linearize_arc(
        start_xyz=(10.0, 0.0, 0.2),
        end_xyz=(0.0, 10.0, 0.2),
        center_ij=(-10.0, 0.0),
        radius_r=None,
        clockwise=False,
        e_delta=1.5,
        tolerance_mm=0.01,
        min_segment_mm=0.05,
    )
    assert len(verts_ccw) > 5
    assert verts_ccw[-1] == (0.0, 10.0, 0.2, 1.5)
    # Mid-point on quarter circle around (0,0) must be near (+7.071, +7.071)
    mid = verts_ccw[len(verts_ccw) // 2]
    assert mid[0] > 0.0 and mid[1] > 0.0
    assert _max_chord_radial_error(0.0, 0.0, 10.0, 10.0, 0.0, verts_ccw) <= 0.01 + 1e-9

    verts_cw = linearize_arc(
        start_xyz=(0.0, 10.0, 0.2),
        end_xyz=(10.0, 0.0, 0.2),
        center_ij=(0.0, -10.0),
        radius_r=None,
        clockwise=True,
        e_delta=1.5,
        tolerance_mm=0.01,
        min_segment_mm=0.05,
    )
    assert verts_cw[-1] == (10.0, 0.0, 0.2, 1.5)
    assert _max_chord_radial_error(0.0, 0.0, 10.0, 0.0, 10.0, verts_cw) <= 0.01 + 1e-9


def test_r_format_minor_and_major_cw_ccw() -> None:
    # Minor CCW from (1,0) to (0,1) with R=+1 -> center (0,0), mid in first quadrant (+,+)
    minor_ccw = linearize_arc(
        start_xyz=(1.0, 0.0, 0.0),
        end_xyz=(0.0, 1.0, 0.0),
        center_ij=None,
        radius_r=1.0,
        clockwise=False,
        e_delta=0.2,
        tolerance_mm=0.001,
        min_segment_mm=0.02,
    )
    mid_minor = minor_ccw[len(minor_ccw) // 2]
    assert mid_minor[0] > 0.0 and mid_minor[1] > 0.0
    assert _max_chord_radial_error(0.0, 0.0, 1.0, 1.0, 0.0, minor_ccw) <= 0.001 + 1e-9

    # Major CCW from (1,0) to (0,1) with R=-1 -> 270 deg around (1,1), passes through (2,1)
    major_ccw = linearize_arc(
        start_xyz=(1.0, 0.0, 0.0),
        end_xyz=(0.0, 1.0, 0.0),
        center_ij=None,
        radius_r=-1.0,
        clockwise=False,
        e_delta=0.6,
        tolerance_mm=0.001,
        min_segment_mm=0.02,
    )
    assert any(vx > 1.8 for vx, _, _, _ in major_ccw)
    assert _max_chord_radial_error(1.0, 1.0, 1.0, 1.0, 0.0, major_ccw) <= 0.001 + 1e-9

    # Minor CW from (1,0) to (0,1) with R=+1 -> 90 deg around (1,1)
    minor_cw = linearize_arc(
        start_xyz=(1.0, 0.0, 0.0),
        end_xyz=(0.0, 1.0, 0.0),
        center_ij=None,
        radius_r=1.0,
        clockwise=True,
        e_delta=0.2,
        tolerance_mm=0.001,
        min_segment_mm=0.02,
    )
    assert all(vx >= 0.0 and vy >= 0.0 for vx, vy, _, _ in minor_cw)
    assert _max_chord_radial_error(1.0, 1.0, 1.0, 1.0, 0.0, minor_cw) <= 0.001 + 1e-9


def test_full_circle_ij_and_micro_arc_guard() -> None:
    full_cw = linearize_arc(
        start_xyz=(20.0, 10.0, 1.0),
        end_xyz=(20.0, 10.0, 1.0),
        center_ij=(-10.0, 0.0),
        radius_r=None,
        clockwise=True,
        e_delta=3.0,
        tolerance_mm=0.01,
        min_segment_mm=0.05,
    )
    assert len(full_cw) >= 30
    # Circle centered at (10, 10) with R=10 (~0.89 mm chord) passes within half a chord of (0, 10)
    assert min(math.hypot(vx - 0.0, vy - 10.0) for vx, vy, _, _ in full_cw) <= 0.5
    # CW from angle 0 moves toward -Y first
    assert full_cw[0][1] < 10.0

    # Micro-radius <= 1e-5 with coincident endpoints must NOT become a 360-deg ring
    micro = linearize_arc(
        start_xyz=(10.0, 10.0, 0.2),
        end_xyz=(10.0, 10.0, 0.2),
        center_ij=(5e-6, 0.0),
        radius_r=None,
        clockwise=False,
        e_delta=0.0,
        tolerance_mm=0.01,
        min_segment_mm=0.05,
    )
    assert len(micro) == 1
    assert micro[0] == (10.0, 10.0, 0.2, 0.0)


def test_r_format_rounding_clamp_and_invalid_geometry() -> None:
    # chord = 10.0, R = 4.99995 (within 1e-4 rounding tolerance) -> clamps h=0 semicircle
    clamped = linearize_arc(
        start_xyz=(0.0, 0.0, 0.0),
        end_xyz=(10.0, 0.0, 0.0),
        center_ij=None,
        radius_r=4.99995,
        clockwise=False,
        e_delta=1.0,
        tolerance_mm=0.01,
        min_segment_mm=0.05,
    )
    assert len(clamped) > 10
    assert clamped[-1] == (10.0, 0.0, 0.0, 1.0)

    # Impossible R (|R| < d/2 - 1e-4)
    with pytest.raises(ValueError):
        linearize_arc((0.0, 0.0, 0.0), (10.0, 0.0, 0.0), None, 4.9, False, 1.0, 0.01, 0.05)
    # Zero R / I0 J0 / coincident R
    with pytest.raises(ValueError):
        linearize_arc((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0), None, False, 1.0, 0.01, 0.05)
    with pytest.raises(ValueError):
        linearize_arc((1.0, 0.0, 0.0), (1.0, 0.0, 0.0), None, 5.0, False, 1.0, 0.01, 0.05)


def test_tight_fillet_min_segment_cap() -> None:
    # Radius 0.02 mm < min_segment_mm 0.05 mm -> min_segment_mm caps N to 1
    verts = linearize_arc(
        start_xyz=(0.02, 0.0, 0.0),
        end_xyz=(0.0, 0.02, 0.0),
        center_ij=(-0.02, 0.0),
        radius_r=None,
        clockwise=False,
        e_delta=0.01,
        tolerance_mm=0.001,
        min_segment_mm=0.05,
    )
    assert len(verts) == 1
    assert verts[0] == (0.0, 0.02, 0.0, 0.01)


def test_seeded_property_arc_chord_and_e_conservation() -> None:
    rng = random.Random(20261213)
    tol = 0.01
    min_seg = 0.05
    for idx in range(500):
        cx = rng.uniform(20.0, 200.0)
        cy = rng.uniform(20.0, 200.0)
        radius = rng.uniform(0.2, 60.0)
        theta0 = rng.uniform(-math.pi, math.pi)
        cw = bool(idx % 2)
        if idx % 5 == 0:
            # Full circle via I/J
            x0, y0 = cx + radius * math.cos(theta0), cy + radius * math.sin(theta0)
            x1, y1 = x0, y0
            use_r = False
            sweep_sign = -1.0 if cw else 1.0
            sweep_mag = 2.0 * math.pi
        else:
            sweep_mag = rng.uniform(0.05, 1.9 * math.pi)
            sweep_sign = -1.0 if cw else 1.0
            theta1 = theta0 + sweep_sign * sweep_mag
            x0, y0 = cx + radius * math.cos(theta0), cy + radius * math.sin(theta0)
            x1, y1 = cx + radius * math.cos(theta1), cy + radius * math.sin(theta1)
            use_r = bool((idx // 2) % 2) and math.hypot(x1 - x0, y1 - y0) > 1e-3

        z0 = rng.uniform(0.2, 50.0)
        z1 = z0 + rng.uniform(0.0, 1.0)
        e_delta = rng.uniform(0.0, 5.0)
        r_arg = (radius if sweep_mag <= math.pi else -radius) if use_r else None
        ij_arg = None if use_r else (cx - x0, cy - y0)

        verts = linearize_arc(
            start_xyz=(x0, y0, z0),
            end_xyz=(x1, y1, z1),
            center_ij=ij_arg,
            radius_r=r_arg,
            clockwise=cw,
            e_delta=e_delta,
            tolerance_mm=tol,
            min_segment_mm=min_seg,
        )
        assert verts[-1] == (x1, y1, z1, e_delta)
        # Verify monotonic E summing to e_delta
        prev_e = 0.0
        for vx, vy, _, cum_e in verts:
            assert cum_e >= prev_e - 1e-12
            assert math.hypot(vx - cx, vy - cy) == pytest.approx(radius, abs=1e-6)
            prev_e = cum_e
        assert prev_e == pytest.approx(e_delta, abs=1e-12)

        # When arc length >= 2*min_seg and radius >= min_seg, chord error <= tol
        if radius >= min_seg and radius * sweep_mag >= 2.0 * min_seg:
            err = _max_chord_radial_error(cx, cy, radius, x0, y0, verts)
            assert err <= tol + 1e-6


@pytest.mark.parametrize(
    "center_ij",
    [
        (1e8, 0.0),
        (0.0, -1e8),
        (1e308, 0.0),
        (1e308, 1e308),
    ],
)
def test_rejects_excessive_or_overflowing_ij_radius(center_ij: tuple[float, float]) -> None:
    with pytest.raises(ValueError, match=r"exceeds maximum|overflow"):
        linearize_arc(
            start_xyz=(0.0, 0.0, 0.2),
            end_xyz=(0.0, 0.0, 0.2),
            center_ij=center_ij,
            radius_r=None,
            clockwise=True,
            e_delta=0.0,
            tolerance_mm=0.01,
            min_segment_mm=0.05,
        )


@pytest.mark.parametrize("radius_r", [1e8, -1e8, 1e308, -1e308])
def test_rejects_excessive_or_overflowing_r_radius(radius_r: float) -> None:
    with pytest.raises(ValueError, match=r"exceeds maximum|overflow"):
        linearize_arc(
            start_xyz=(0.0, 0.0, 0.2),
            end_xyz=(10.0, 0.0, 0.2),
            center_ij=None,
            radius_r=radius_r,
            clockwise=False,
            e_delta=0.0,
            tolerance_mm=0.01,
            min_segment_mm=0.05,
        )


def test_rejects_segment_count_exceeding_cap() -> None:
    # Full circle at MAX_ARC_RADIUS_MM with 0.01 mm tolerance requires ~22,215 > MAX_ARC_SEGMENTS
    with pytest.raises(ValueError, match="exceeding maximum allowed"):
        linearize_arc(
            start_xyz=(0.0, 0.0, 0.2),
            end_xyz=(0.0, 0.0, 0.2),
            center_ij=(MAX_ARC_RADIUS_MM, 0.0),
            radius_r=None,
            clockwise=True,
            e_delta=0.0,
            tolerance_mm=0.01,
            min_segment_mm=0.05,
        )

    # Custom max_segments cap is also enforced before allocation
    with pytest.raises(ValueError, match="exceeding maximum allowed"):
        linearize_arc(
            start_xyz=(10.0, 0.0, 0.2),
            end_xyz=(0.0, 10.0, 0.2),
            center_ij=(-10.0, 0.0),
            radius_r=None,
            clockwise=False,
            e_delta=1.0,
            tolerance_mm=0.01,
            min_segment_mm=0.05,
            max_segments=5,
        )


def test_overflow_guards_convert_numeric_overflow_to_value_error() -> None:
    # Even if max_radius_mm is raised, radius * abs_sweep overflow must raise ValueError,
    # never OverflowError.
    with pytest.raises(ValueError, match="overflow"):
        linearize_arc(
            start_xyz=(0.0, 0.0, 0.2),
            end_xyz=(0.0, 0.0, 0.2),
            center_ij=(1e308, 0.0),
            radius_r=None,
            clockwise=True,
            e_delta=0.0,
            tolerance_mm=0.01,
            min_segment_mm=0.05,
            max_radius_mm=1e308,
        )

    # R-format at 1e200 avoids r_abs * r_abs OverflowError via factored h computation.
    verts_huge = linearize_arc(
        start_xyz=(0.0, 0.0, 0.2),
        end_xyz=(10.0, 0.0, 0.2),
        center_ij=None,
        radius_r=1e200,
        clockwise=False,
        e_delta=0.0,
        tolerance_mm=0.01,
        min_segment_mm=0.05,
        max_radius_mm=1e200,
    )
    assert verts_huge == [(10.0, 0.0, 0.2, 0.0)]

    # R-format at 1e308 with raised cap converts arc_len overflow to ValueError, not OverflowError.
    with pytest.raises(ValueError, match="overflow"):
        linearize_arc(
            start_xyz=(0.0, 0.0, 0.2),
            end_xyz=(10.0, 0.0, 0.2),
            center_ij=None,
            radius_r=1e308,
            clockwise=False,
            e_delta=0.0,
            tolerance_mm=0.01,
            min_segment_mm=0.05,
            max_radius_mm=1e308,
        )


def test_shallow_large_radius_arc_preserves_valid_behavior() -> None:
    # A shallow 100 mm chord on a 100,000 mm radius circle needs only a few segments.
    radius = 100_000.0
    half_chord = 50.0
    h = math.sqrt(radius * radius - half_chord * half_chord)
    verts_ij = linearize_arc(
        start_xyz=(0.0, 0.0, 0.2),
        end_xyz=(100.0, 0.0, 0.2),
        center_ij=(half_chord, -h),
        radius_r=None,
        clockwise=True,
        e_delta=2.0,
        tolerance_mm=0.01,
        min_segment_mm=0.05,
    )
    assert 1 <= len(verts_ij) <= 10
    assert verts_ij[-1] == (100.0, 0.0, 0.2, 2.0)

    verts_r = linearize_arc(
        start_xyz=(0.0, 0.0, 0.2),
        end_xyz=(100.0, 0.0, 0.2),
        center_ij=None,
        radius_r=radius,
        clockwise=True,
        e_delta=2.0,
        tolerance_mm=0.01,
        min_segment_mm=0.05,
    )
    assert 1 <= len(verts_r) <= 10
    assert verts_r[-1] == (100.0, 0.0, 0.2, 2.0)


def test_iter_linearized_arc_validates_eagerly_and_matches_linearize_arc() -> None:
    # Validation must happen on call, before next() is ever invoked.
    with pytest.raises(ValueError, match="exceeds maximum"):
        iter_linearized_arc(
            start_xyz=(0.0, 0.0, 0.2),
            end_xyz=(0.0, 0.0, 0.2),
            center_ij=(1e8, 0.0),
            radius_r=None,
            clockwise=True,
            e_delta=0.0,
            tolerance_mm=0.01,
            min_segment_mm=0.05,
        )

    args = (
        (10.0, 0.0, 0.2),
        (0.0, 10.0, 0.4),
        (-10.0, 0.0),
        None,
        False,
        1.5,
        0.01,
        0.05,
    )
    it = iter_linearized_arc(*args)
    assert list(it) == linearize_arc(*args)
    assert MAX_ARC_SEGMENTS == 10_000


def test_ij_endpoint_radius_mismatch_rejected() -> None:
    # Large radial mismatch: R_start=10 vs R_end=50
    with pytest.raises(ValueError, match="Inconsistent I/J arc radii"):
        linearize_arc(
            start_xyz=(10.0, 0.0, 0.2),
            end_xyz=(0.0, 50.0, 0.2),
            center_ij=(-10.0, 0.0),
            radius_r=None,
            clockwise=False,
            e_delta=1.0,
            tolerance_mm=0.01,
            min_segment_mm=0.05,
        )

    # Same-ray radial mismatch: diff=0.01 > 0.005 must fail instead of wrapping to 2*pi
    with pytest.raises(ValueError, match="Inconsistent I/J arc radii"):
        linearize_arc(
            start_xyz=(10.0, 0.0, 0.2),
            end_xyz=(10.01, 0.0, 0.2),
            center_ij=(-10.0, 0.0),
            radius_r=None,
            clockwise=False,
            e_delta=1.0,
            tolerance_mm=0.01,
            min_segment_mm=0.05,
        )

    # Small rounding drift within 0.005 mm on same ray passes cleanly as a single chord
    verts = linearize_arc(
        start_xyz=(10.0, 0.0, 0.2),
        end_xyz=(10.002, 0.0, 0.2),
        center_ij=(-10.0, 0.0),
        radius_r=None,
        clockwise=False,
        e_delta=0.0,
        tolerance_mm=0.01,
        min_segment_mm=1e-4,
    )
    assert verts == [(10.002, 0.0, 0.2, 0.0)]

    # Overflowing end-point radius raises ValueError cleanly
    with pytest.raises(ValueError, match="Arc end radius overflowed"):
        linearize_arc(
            start_xyz=(0.0, 0.0, 0.2),
            end_xyz=(1.5e308, 1.5e308, 0.2),
            center_ij=(1.0, 0.0),
            radius_r=None,
            clockwise=False,
            e_delta=0.0,
            tolerance_mm=0.01,
            min_segment_mm=0.05,
        )


def test_micro_arc_returns_single_segment_even_with_tiny_min_segment() -> None:
    verts = linearize_arc(
        start_xyz=(10.0, 10.0, 0.2),
        end_xyz=(10.0, 10.0, 0.2),
        center_ij=(5e-6, 0.0),
        radius_r=None,
        clockwise=False,
        e_delta=0.0,
        tolerance_mm=1e-7,
        min_segment_mm=1e-6,
    )
    assert verts == [(10.0, 10.0, 0.2, 0.0)]


def test_r_format_clamped_semicircle_sweep_is_exact_pi() -> None:
    from skewshift.arc_engine import _resolve_center_r

    _, _, _, _, dphi_ccw = _resolve_center_r(0.1, 0.3, 10.1, 7.3, 6.1032, False)
    _, _, _, _, dphi_cw = _resolve_center_r(0.1, 0.3, 10.1, 7.3, 6.1032, True)
    assert dphi_ccw == math.pi
    assert dphi_cw == -math.pi
