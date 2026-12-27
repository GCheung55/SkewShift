"""Unit and property-based tests for skewshift.math_skew."""

from __future__ import annotations

import math
import random

import pytest

from skewshift.math_skew import (
    MAX_SKEW_DEG,
    SkewFactors,
    compensate_point,
    compute_skew_from_angle,
    compute_skew_from_diagonals,
    validate_skew_factors,
)


def _forward_kinematics(
    x_cmd: float,
    y_cmd: float,
    z_cmd: float,
    pivot_xy: tuple[float, float],
    factors: SkewFactors,
) -> tuple[float, float, float]:
    _, y_c = pivot_xy
    x_phys = x_cmd + (y_cmd - y_c) * factors.s_xy + z_cmd * factors.s_xz
    y_phys = y_cmd + z_cmd * factors.s_yz
    return (x_phys, y_phys, z_cmd)


def test_klipper_diagonal_reference_values() -> None:
    # Klipper example style test: AC=141.52, BD=141.30, AD=100.01
    s = compute_skew_from_diagonals(ac=141.52, bd=141.30, ad=100.01)
    # Exact analytical tan(pi/2 - arccos((AC^2 - BD^2) / (4 * AB * AD)))
    ab = math.sqrt(0.5 * (141.52**2 + 141.30**2) - 100.01**2)
    cos_a = (141.52**2 - 141.30**2) / (4.0 * ab * 100.01)
    expected = cos_a / math.sqrt(1.0 - cos_a**2)
    assert s == pytest.approx(expected, abs=1e-9)
    assert s == pytest.approx(0.001556, abs=1e-6)


def test_omitted_ad_closed_form_matches_equal_sides() -> None:
    s_omitted = compute_skew_from_diagonals(ac=141.60, bd=141.20)
    ab_eq = 0.5 * math.sqrt(141.60**2 + 141.20**2)
    s_explicit = compute_skew_from_diagonals(ac=141.60, bd=141.20, ad=ab_eq)
    assert s_omitted == pytest.approx(s_explicit, abs=1e-12)


def test_square_zero_skew() -> None:
    d = 100.0 * math.sqrt(2.0)
    assert compute_skew_from_diagonals(ac=d, bd=d, ad=100.0) == pytest.approx(0.0, abs=1e-12)
    assert compute_skew_from_diagonals(ac=d, bd=d) == pytest.approx(0.0, abs=1e-12)


def test_sign_symmetry_and_angle_mode() -> None:
    s_pos = compute_skew_from_diagonals(ac=141.6, bd=141.2, ad=100.0)
    s_neg = compute_skew_from_diagonals(ac=141.2, bd=141.6, ad=100.0)
    assert s_pos > 0.0
    assert s_neg == pytest.approx(-s_pos, abs=1e-12)

    assert compute_skew_from_angle(0.25) == pytest.approx(math.tan(math.radians(0.25)), abs=1e-12)
    assert compute_skew_from_angle(-0.25) == pytest.approx(
        -compute_skew_from_angle(0.25), abs=1e-12
    )


@pytest.mark.parametrize(
    ("ac", "bd", "ad"),
    [
        (10.0, 10.0, 10.0),  # AB^2 <= 0
        (141.5, 14.15, 100.0),  # Typo -> > 5 deg / invalid
        (200.0, 50.0, 100.0),  # > 5 deg
        (141.5, 141.3, 0.0),  # non-positive AD
        (-141.5, 141.3, 100.0),  # negative AC
        (float("nan"), 141.3, 100.0),
        (200.0, 1e-6, None),  # |cos(alpha)| ~ 1 / > 5 deg
    ],
)
def test_diagonal_rejections(ac: float, bd: float, ad: float | None) -> None:
    with pytest.raises(ValueError):
        compute_skew_from_diagonals(ac, bd, ad)


def test_angle_and_factor_validation_rejects_out_of_range() -> None:
    with pytest.raises(ValueError):
        compute_skew_from_angle(5.01)
    with pytest.raises(ValueError):
        compute_skew_from_angle(-5.01)
    with pytest.raises(ValueError):
        compute_skew_from_angle(float("inf"))

    validate_skew_factors(SkewFactors(s_xy=math.tan(math.radians(MAX_SKEW_DEG))))
    with pytest.raises(ValueError):
        validate_skew_factors(SkewFactors(s_xz=0.09))
    with pytest.raises(ValueError):
        validate_skew_factors(SkewFactors(s_yz=float("nan")))


def test_3d_inverse_shear_cross_term_and_layer1_anchor() -> None:
    factors = SkewFactors(s_xy=0.04, s_xz=-0.03, s_yz=0.05)
    pivot = (128.0, 128.0)
    # At z=0, y_comp == y (layer 1 anchored to bed)
    x0, y0, z0 = compensate_point(100.0, 200.0, 0.0, pivot, factors)
    assert z0 == 0.0
    assert y0 == 200.0
    assert x0 == pytest.approx(100.0 - (200.0 - 128.0) * 0.04, abs=1e-12)

    # At z=250 with both s_xy and s_yz non-zero, cross-term z*s_xy*s_yz = 0.5 mm matters.
    cmd = compensate_point(150.0, 180.0, 250.0, pivot, factors)
    phys = _forward_kinematics(*cmd, pivot, factors)
    assert phys == pytest.approx((150.0, 180.0, 250.0), abs=1e-9)


def test_seeded_property_3d_round_trip_invariant() -> None:
    rng = random.Random(20261213)
    limit = math.tan(math.radians(MAX_SKEW_DEG))
    for _ in range(2_000):
        factors = SkewFactors(
            s_xy=rng.uniform(-limit, limit),
            s_xz=rng.uniform(-limit, limit),
            s_yz=rng.uniform(-limit, limit),
        )
        pivot = (rng.uniform(-150.0, 200.0), rng.uniform(-150.0, 200.0))
        target = (
            rng.uniform(-150.0, 350.0),
            rng.uniform(-150.0, 350.0),
            rng.uniform(0.0, 300.0),
        )
        cmd = compensate_point(*target, pivot, factors)
        phys = _forward_kinematics(*cmd, pivot, factors)
        assert abs(phys[0] - target[0]) <= 1e-9
        assert abs(phys[1] - target[1]) <= 1e-9
        assert abs(phys[2] - target[2]) <= 1e-9


def test_bool_inputs_rejected_and_tangent_boundary_consistent() -> None:
    with pytest.raises(ValueError):
        compute_skew_from_diagonals(True, True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        compute_skew_from_diagonals(141.4, 141.4, True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        compute_skew_from_angle(True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        validate_skew_factors(SkewFactors(s_xy=False))  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        validate_skew_factors(SkewFactors(), max_deg=True)  # type: ignore[arg-type]
