#!/usr/bin/env python3
"""Generate support-free binary calibration STL assets for SkewShift.

Produces two single-shell watertight manifold binary STLs in ``src/skewshift/assets/``
using only the Python standard library:

- ``calibration_xy_100mm.stl``: Flat 100 x 100 x 4.0 mm XY calibration frame with
  8 mm bars (84 mm inner opening), 3.0 mm 45-degree corner caliper flats, 0.6 mm
  bottom elephant's-foot bevel, and 0.4 mm debossed A/B/C/D/XY markings.
- ``calibration_xyz_80mm.stl``: Lightweight 80 x 80 x 80 mm 3-wall orthogonal corner
  triad (4 mm walls, 10 mm hollow XY base frame with 60 mm inner opening and 6 mm
  interior Z-depth shelf at Z = 4.0 mm), 45-degree pointed-roof pentagon wall cutouts,
  2.0 mm outer bottom bevel & top corner chamfers, 0.6 mm inner base bevel, and
  0.4 mm debossed 45-degree-roofed A/B/C/D/XZ/YZ/XY markings.

Every label is isolated inside its own local rectangular patch bridged cleanly into a
coarse structural face so pixel grid lines never leak across walls, bevels, or seams.
Every triangle above Z = 0 is verified to have an overhang <= 45.0 degrees.
"""

from __future__ import annotations

import argparse
import math
import struct
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = REPO_ROOT / "src" / "skewshift" / "assets"

XY_STL_NAME = "calibration_xy_100mm.stl"
XYZ_STL_NAME = "calibration_xyz_80mm.stl"

XY_HEADER = b"SkewShift 100mm XY calibration frame (support-free, 45deg caliper flats)"
XYZ_HEADER = b"SkewShift 80mm XYZ corner triad (support-free, 45deg arch & caliper flats)"

Vec3 = tuple[float, float, float]
Tri = tuple[Vec3, Vec3, Vec3]
Rect2D = tuple[float, float, float, float]  # (u_min, u_max, v_min, v_max)

_SQRT2 = math.sqrt(2.0)
_OVERHANG_TOL = 1e-4

# Crisp bold 5x5 bitmap font (row 0 = top, row 4 = bottom) with zero 2x2 checkerboard
# diagonal touches, yielding watertight low-triangle debossed glyphs optimized for 0.4 mm nozzles.
_FONT_5X5: dict[str, tuple[str, ...]] = {
    "A": (
        "#####",
        "#...#",
        "#####",
        "#...#",
        "#...#",
    ),
    "B": (
        "####.",
        "#..##",
        "####.",
        "#..##",
        "####.",
    ),
    "C": (
        "#####",
        "#....",
        "#....",
        "#....",
        "#####",
    ),
    "D": (
        "####.",
        "#..##",
        "#...#",
        "#..##",
        "####.",
    ),
    "X": (
        "#...#",
        "##.##",
        ".###.",
        "##.##",
        "#...#",
    ),
    "Y": (
        "#...#",
        "##.##",
        ".###.",
        "..#..",
        "..#..",
    ),
    "Z": (
        "#####",
        "...##",
        ".###.",
        "##...",
        "#####",
    ),
}


@dataclass(frozen=True)
class LabelSpec:
    """Single debossed text label placed in local face coordinates (u, v)."""

    text: str
    u0: float
    v0: float
    pitch: float
    reverse_u: bool = False


def _snap(value: float) -> float:
    return round(value, 6)


def _unique_sorted(values: Iterable[float], *, tol: float = 1e-7) -> list[float]:
    ordered = sorted(_snap(v) for v in values)
    if not ordered:
        return []
    out = [ordered[0]]
    for v in ordered[1:]:
        if v - out[-1] > tol:
            out.append(v)
    return out


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _norm(v: Vec3) -> Vec3:
    mag = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if mag == 0.0:
        return (0.0, 0.0, 0.0)
    return (v[0] / mag, v[1] / mag, v[2] / mag)


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _tri_normal(tri: Tri) -> Vec3:
    a, b, c = tri
    return _norm(_cross(_sub(b, a), _sub(c, a)))


def _add_oriented_tri(tris: list[Tri], a: Vec3, b: Vec3, c: Vec3, out_hint: Vec3) -> None:
    sa = (_snap(a[0]), _snap(a[1]), _snap(a[2]))
    sb = (_snap(b[0]), _snap(b[1]), _snap(b[2]))
    sc = (_snap(c[0]), _snap(c[1]), _snap(c[2]))
    if len({sa, sb, sc}) < 3:
        return
    n = _cross(_sub(sb, sa), _sub(sc, sa))
    if _dot(n, n) < 1e-18:
        return
    if _dot(n, out_hint) < 0.0:
        tris.append((sa, sc, sb))
    else:
        tris.append((sa, sb, sc))


def _add_oriented_quad(
    tris: list[Tri],
    a: Vec3,
    b: Vec3,
    c: Vec3,
    d: Vec3,
    out_hint: Vec3,
) -> None:
    _add_oriented_tri(tris, a, b, c, out_hint)
    _add_oriented_tri(tris, a, c, d, out_hint)


def _add_polyline_bridge(
    tris: list[Tri],
    seq_a: Sequence[Vec3],
    seq_b: Sequence[Vec3],
    out_hint: Vec3,
) -> None:
    """Triangulate the planar strip between two collinear sequences of arbitrary lengths."""
    if len(seq_a) < 2 or len(seq_b) < 2:
        raise ValueError("Polyline bridge sequences must have at least 2 points")
    a0 = seq_a[0]
    ad = _sub(seq_a[-1], a0)
    alen2 = _dot(ad, ad)
    b0 = seq_b[0]
    bd = _sub(seq_b[-1], b0)
    blen2 = _dot(bd, bd)

    def _param(pt: Vec3, p0: Vec3, pdir: Vec3, plen2: float) -> float:
        return _dot(_sub(pt, p0), pdir) / plen2 if plen2 > 0.0 else 0.0

    ia = 0
    ib = 0
    na = len(seq_a) - 1
    nb = len(seq_b) - 1
    while ia < na or ib < nb:
        if ia == na:
            _add_oriented_tri(tris, seq_a[ia], seq_b[ib + 1], seq_b[ib], out_hint)
            ib += 1
        elif ib == nb:
            _add_oriented_tri(tris, seq_a[ia], seq_a[ia + 1], seq_b[ib], out_hint)
            ia += 1
        else:
            pa_next = _param(seq_a[ia + 1], a0, ad, alen2)
            pb_next = _param(seq_b[ib + 1], b0, bd, blen2)
            if pa_next <= pb_next:
                _add_oriented_tri(tris, seq_a[ia], seq_a[ia + 1], seq_b[ib], out_hint)
                ia += 1
            else:
                _add_oriented_tri(tris, seq_a[ia], seq_b[ib + 1], seq_b[ib], out_hint)
                ib += 1


def _pack_binary_stl(header_text: bytes, tris: Sequence[Tri]) -> bytes:
    if header_text.startswith(b"solid "):
        raise ValueError("Binary STL header must not start with b'solid '")
    header = header_text[:80].ljust(80, b"\x00")
    buf = bytearray(84 + 50 * len(tris))
    buf[:80] = header
    struct.pack_into("<I", buf, 80, len(tris))
    offset = 84
    for a, b, c in tris:
        n = _tri_normal((a, b, c))
        struct.pack_into(
            "<12fH",
            buf,
            offset,
            n[0],
            n[1],
            n[2],
            a[0],
            a[1],
            a[2],
            b[0],
            b[1],
            b[2],
            c[0],
            c[1],
            c[2],
            0,
        )
        offset += 50
    return bytes(buf)


def _make_label_pixels(spec: LabelSpec) -> list[Rect2D]:
    """Return debossed pixel rectangles in face coordinates (u, v)."""
    glyphs = [_FONT_5X5[ch] for ch in spec.text]
    total_cols = len(glyphs) * 5 + max(0, len(glyphs) - 1)
    rects: list[Rect2D] = []
    col_offset = 0
    for glyph in glyphs:
        for row_idx, row in enumerate(glyph):
            v_min = _snap(spec.v0 + (4 - row_idx) * spec.pitch)
            v_max = _snap(v_min + spec.pitch)
            for col_idx, ch in enumerate(row):
                if ch != "#":
                    continue
                g_col = col_offset + col_idx
                if spec.reverse_u:
                    g_col = (total_cols - 1) - g_col
                u_min = _snap(spec.u0 + g_col * spec.pitch)
                u_max = _snap(u_min + spec.pitch)
                rects.append((u_min, u_max, v_min, v_max))
        col_offset += 6
    return rects


def _label_bbox(spec: LabelSpec) -> Rect2D:
    n_chars = len(spec.text)
    total_cols = n_chars * 5 + max(0, n_chars - 1)
    return (
        _snap(spec.u0),
        _snap(spec.u0 + total_cols * spec.pitch),
        _snap(spec.v0),
        _snap(spec.v0 + 5 * spec.pitch),
    )


def _point_in_rect_list(u: float, v: float, rects: Sequence[Rect2D]) -> bool:
    return any(u0 < u < u1 and v0 < v < v1 for u0, u1, v0, v1 in rects)


def _emit_label_patch(
    tris: list[Tri],
    spec: LabelSpec,
    *,
    hole_rect: Rect2D,
    depth: float,
    roof_vertical: bool,
    map_pt: Callable[[float, float, float], Vec3],
    out_normal: Vec3,
    u_dir: Vec3,
    v_dir: Vec3,
    v_edge_splits: Sequence[float] = (),
) -> None:
    """Emit one debossed label strictly inside ``hole_rect`` without leaking breakpoints.

    The glyph sits inside ``[g_u0, g_u1] x [g_v0, g_v1]``, surrounded by a flat collar
    bridging the fine glyph perimeter to the 4 unsplit edges of ``hole_rect``.
    """
    pixels = _make_label_pixels(spec)
    g_u0, g_u1, g_v0, g_v1 = _label_bbox(spec)
    h_u0, h_u1, h_v0, h_v1 = hole_rect
    if not (h_u0 < g_u0 and g_u1 < h_u1 and h_v0 < g_v0 and g_v1 < h_v1):
        raise ValueError(
            f"Label {spec.text!r} bbox {(g_u0, g_u1, g_v0, g_v1)} "
            f"does not fit strictly inside hole {hole_rect}"
        )

    u_vals: list[float] = [g_u0, g_u1]
    v_vals: list[float] = [g_v0, g_v1]
    for u0, u1, v0, v1 in pixels:
        u_vals.extend((u0, u1))
        v_vals.extend((v0, v1))
        if roof_vertical:
            if v1 - v0 <= depth + 1e-6:
                raise ValueError(f"Pixel height {v1 - v0:.4f} must exceed deboss depth {depth:.4f}")
            v_vals.append(v1 - depth)

    us = _unique_sorted(u_vals)
    vs = _unique_sorted(v_vals)

    # On horizontal faces (roof_vertical=False), bridge 2x2 checkerboard diagonal-only
    # pixel touches with a tiny 0.06 mm square so every vertical deboss wall edge is 2-manifold.
    if not roof_vertical and pixels:
        bridge_half = 0.06
        extra_u: list[float] = []
        extra_v: list[float] = []
        for i in range(len(us) - 2):
            u = us[i + 1]
            u_l = 0.5 * (us[i] + u)
            u_r = 0.5 * (u + us[i + 2])
            for j in range(len(vs) - 2):
                v = vs[j + 1]
                v_b = 0.5 * (vs[j] + v)
                v_t = 0.5 * (v + vs[j + 2])
                ll = _point_in_rect_list(u_l, v_b, pixels)
                lr = _point_in_rect_list(u_r, v_b, pixels)
                ul = _point_in_rect_list(u_l, v_t, pixels)
                ur = _point_in_rect_list(u_r, v_t, pixels)
                if (ll and ur and not lr and not ul) or (lr and ul and not ll and not ur):
                    extra_u.extend((u - bridge_half, u + bridge_half))
                    extra_v.extend((v - bridge_half, v + bridge_half))
                    pixels.append(
                        (
                            _snap(u - bridge_half),
                            _snap(u + bridge_half),
                            _snap(v - bridge_half),
                            _snap(v + bridge_half),
                        )
                    )
        if extra_u or extra_v:
            us = _unique_sorted([*us, *extra_u])
            vs = _unique_sorted([*vs, *extra_v])

    # Include a thin 0.0-padded outer ring on the patch grid only when a pixel touches the
    # edge of the glyph bbox, so the flat collar connects cleanly at depth=0 everywhere.
    pad_u0 = _snap(0.5 * (h_u0 + g_u0))
    pad_u1 = _snap(0.5 * (h_u1 + g_u1))
    pad_v0 = _snap(0.5 * (h_v0 + g_v0))
    pad_v1 = _snap(0.5 * (h_v1 + g_v1))
    us = _unique_sorted([pad_u0, *us, pad_u1])
    vs = _unique_sorted([pad_v0, *vs, pad_v1])

    nu = len(us) - 1
    nv = len(vs) - 1

    # States: 1 = FLAT, 2 = DEBOSS_FULL, 3 = DEBOSS_ROOF (linear d -> 0 over sub-row of height d).
    base_state = [[1] * nv for _ in range(nu)]
    for i in range(nu):
        uc = 0.5 * (us[i] + us[i + 1])
        for j in range(nv):
            vc = 0.5 * (vs[j] + vs[j + 1])
            if _point_in_rect_list(uc, vc, pixels):
                base_state[i][j] = 2

    state = [row[:] for row in base_state]
    if roof_vertical:
        for i in range(nu):
            for j in range(nv):
                if base_state[i][j] != 2:
                    continue
                if not (j + 1 < nv and base_state[i][j + 1] == 2):
                    dv = vs[j + 1] - vs[j]
                    if abs(dv - depth) > 1e-4:
                        raise ValueError(
                            f"Expected roof sub-row height {depth}, got {dv:.6f} for {spec.text!r}"
                        )
                    state[i][j] = 3

    def _dspan(st: int) -> tuple[float, float]:
        if st == 2:
            return (depth, depth)
        if st == 3:
            return (depth, 0.0)
        return (0.0, 0.0)

    neg_u = (-u_dir[0], -u_dir[1], -u_dir[2])
    neg_v = (-v_dir[0], -v_dir[1], -v_dir[2])

    # Emit patch quads without cross-row T-junctions so every neighbor shares exact edges.
    for j in range(nv):
        v0, v1 = vs[j], vs[j + 1]
        for i in range(nu):
            st = state[i][j]
            u0, u1 = us[i], us[i + 1]
            db, dt = _dspan(st)
            hint = (
                (out_normal[0] - v_dir[0], out_normal[1] - v_dir[1], out_normal[2] - v_dir[2])
                if st == 3
                else out_normal
            )
            _add_oriented_quad(
                tris,
                map_pt(u0, v0, db),
                map_pt(u1, v0, db),
                map_pt(u1, v1, dt),
                map_pt(u0, v1, dt),
                hint,
            )

    # Internal vertical deboss walls (u constant).
    for i in range(nu - 1):
        u = us[i + 1]
        for j in range(nv):
            lb, lt = _dspan(state[i][j])
            rb, rt = _dspan(state[i + 1][j])
            if lb == rb and lt == rt:
                continue
            v0, v1 = vs[j], vs[j + 1]
            if lb <= rb and lt <= rt:
                if lb < rb:
                    _add_oriented_tri(
                        tris, map_pt(u, v0, lb), map_pt(u, v0, rb), map_pt(u, v1, rt), u_dir
                    )
                if lt < rt:
                    _add_oriented_tri(
                        tris, map_pt(u, v0, lb), map_pt(u, v1, rt), map_pt(u, v1, lt), u_dir
                    )
            elif lb >= rb and lt >= rt:
                if rb < lb:
                    _add_oriented_tri(
                        tris, map_pt(u, v0, rb), map_pt(u, v0, lb), map_pt(u, v1, lt), neg_u
                    )
                if rt < lt:
                    _add_oriented_tri(
                        tris, map_pt(u, v0, rb), map_pt(u, v1, lt), map_pt(u, v1, rt), neg_u
                    )
            else:
                raise ValueError("Unexpected crossing depth profiles at vertical edge")

    # Internal horizontal deboss sills/walls (v constant).
    for i in range(nu):
        u0, u1 = us[i], us[i + 1]
        for j in range(nv - 1):
            _, d_b = _dspan(state[i][j])
            d_t, _ = _dspan(state[i][j + 1])
            if abs(d_b - d_t) < 1e-9:
                continue
            v = vs[j + 1]
            if d_b < d_t:
                _add_oriented_quad(
                    tris,
                    map_pt(u0, v, d_b),
                    map_pt(u1, v, d_b),
                    map_pt(u1, v, d_t),
                    map_pt(u0, v, d_t),
                    v_dir,
                )
            else:
                if roof_vertical:
                    raise ValueError(
                        f"Unexpected flat ceiling on vertical face for {spec.text!r} at v={v}"
                    )
                _add_oriented_quad(
                    tris,
                    map_pt(u0, v, d_t),
                    map_pt(u1, v, d_t),
                    map_pt(u1, v, d_b),
                    map_pt(u0, v, d_b),
                    neg_v,
                )

    # Flat collar bridging the 4 fine edges of [pad_u0,pad_u1]x[pad_v0,pad_v1] to coarse hole_rect.
    _add_polyline_bridge(
        tris,
        [map_pt(h_u0, h_v0, 0.0), map_pt(h_u1, h_v0, 0.0)],
        [map_pt(u, pad_v0, 0.0) for u in us],
        out_normal,
    )
    _add_polyline_bridge(
        tris,
        [map_pt(h_u0, h_v1, 0.0), map_pt(h_u1, h_v1, 0.0)],
        [map_pt(u, pad_v1, 0.0) for u in us],
        out_normal,
    )
    _add_polyline_bridge(
        tris,
        [map_pt(h_u0, h_v0, 0.0), map_pt(h_u0, h_v1, 0.0)],
        [map_pt(pad_u0, v, 0.0) for v in vs],
        out_normal,
    )
    _add_polyline_bridge(
        tris,
        [map_pt(h_u1, h_v0, 0.0), map_pt(h_u1, h_v1, 0.0)],
        [map_pt(pad_u1, v, 0.0) for v in vs],
        out_normal,
    )


def _emit_labeled_rect(
    tris: list[Tri],
    rect: Rect2D,
    labels: Sequence[LabelSpec],
    *,
    hole_pad: float,
    depth: float,
    roof_vertical: bool,
    map_pt: Callable[[float, float, float], Vec3],
    out_normal: Vec3,
    u_dir: Vec3,
    v_dir: Vec3,
    v_edge_splits: Sequence[float] = (),
) -> None:
    """Emit a flat rectangle containing zero or more isolated debossed labels.

    The outer 4 edges of ``rect`` remain completely unsplit (2 vertices per edge) so
    neighboring walls, bevels, and cutouts share exact single-segment seams.
    """
    r_u0, r_u1, r_v0, r_v1 = rect
    if not labels:
        _add_oriented_quad(
            tris,
            map_pt(r_u0, r_v0, 0.0),
            map_pt(r_u1, r_v0, 0.0),
            map_pt(r_u1, r_v1, 0.0),
            map_pt(r_u0, r_v1, 0.0),
            out_normal,
        )
        return

    holes: list[tuple[LabelSpec, Rect2D]] = []
    for spec in labels:
        g_u0, g_u1, g_v0, g_v1 = _label_bbox(spec)
        hole = (
            _snap(g_u0 - hole_pad),
            _snap(g_u1 + hole_pad),
            _snap(g_v0 - hole_pad),
            _snap(g_v1 + hole_pad),
        )
        if not (r_u0 < hole[0] and hole[1] < r_u1 and r_v0 < hole[2] and hole[3] < r_v1):
            raise ValueError(f"Label hole {hole} for {spec.text!r} does not fit inside {rect}")
        holes.append((spec, hole))

    # Build a small inner bounding grid across the holes, strictly inside rect.
    in_us = _unique_sorted([u for _, (hu0, hu1, _, _) in holes for u in (hu0, hu1)])
    in_vs = _unique_sorted([v for _, (_, _, hv0, hv1) in holes for v in (hv0, hv1)])

    for i in range(len(in_us) - 1):
        u0, u1 = in_us[i], in_us[i + 1]
        uc = 0.5 * (u0 + u1)
        for j in range(len(in_vs) - 1):
            v0, v1 = in_vs[j], in_vs[j + 1]
            vc = 0.5 * (v0 + v1)
            if any(hu0 < uc < hu1 and hv0 < vc < hv1 for _, (hu0, hu1, hv0, hv1) in holes):
                continue
            _add_oriented_quad(
                tris,
                map_pt(u0, v0, 0.0),
                map_pt(u1, v0, 0.0),
                map_pt(u1, v1, 0.0),
                map_pt(u0, v1, 0.0),
                out_normal,
            )

    # Emit each isolated debossed label inside its hole.
    for spec, hole in holes:
        _emit_label_patch(
            tris,
            spec,
            hole_rect=hole,
            depth=depth,
            roof_vertical=roof_vertical,
            map_pt=map_pt,
            out_normal=out_normal,
            u_dir=u_dir,
            v_dir=v_dir,
        )

    # Bridge the 4 edges of the inner hole grid to the 4 UNSPLIT outer edges of `rect`.
    _add_polyline_bridge(
        tris,
        [map_pt(r_u0, r_v0, 0.0), map_pt(r_u1, r_v0, 0.0)],
        [map_pt(u, in_vs[0], 0.0) for u in in_us],
        out_normal,
    )
    _add_polyline_bridge(
        tris,
        [map_pt(r_u0, r_v1, 0.0), map_pt(r_u1, r_v1, 0.0)],
        [map_pt(u, in_vs[-1], 0.0) for u in in_us],
        out_normal,
    )
    left_v = _unique_sorted([r_v0, *v_edge_splits, r_v1])
    _add_polyline_bridge(
        tris,
        [map_pt(r_u0, v, 0.0) for v in left_v],
        [map_pt(in_us[0], v, 0.0) for v in in_vs],
        out_normal,
    )
    _add_polyline_bridge(
        tris,
        [map_pt(r_u1, v, 0.0) for v in left_v],
        [map_pt(in_us[-1], v, 0.0) for v in in_vs],
        out_normal,
    )


def build_xy_frame_stl() -> bytes:
    """Build the upgraded 100 x 100 x 4.0 mm flat XY calibration frame binary STL."""
    size = 100.0
    height = 4.0
    bar = 8.0
    chamfer = 3.0
    bevel = 0.6
    deboss = 0.4
    pitch = 0.85  # 4.25 x 4.25 mm bold letters inside 8 mm bars
    hole_pad = 0.35

    in_lo = bar  # 8.0
    in_hi = size - bar  # 92.0
    in_bot_lo = _snap(in_lo - bevel)  # 7.4
    in_bot_hi = _snap(in_hi + bevel)  # 92.6

    diag_shift = bevel * _SQRT2
    bot_c = _snap(chamfer + diag_shift - bevel)

    # Top-face labels strictly inside straight bar rectangles [8,92]x[0,8] and [8,92]x[92,100].
    bot_bar_labels = [
        LabelSpec("A", 9.0, 1.875, pitch),
        LabelSpec("X", 45.2, 1.875, pitch),
        LabelSpec("Y", 50.55, 1.875, pitch),
        LabelSpec("D", 86.75, 1.875, pitch),
    ]
    top_bar_labels = [
        LabelSpec("B", 9.0, 93.875, pitch),
        LabelSpec("C", 86.75, 93.875, pitch),
    ]

    tris: list[Tri] = []
    map_top = lambda u, v, d: (u, v, height - d)  # noqa: E731
    up: Vec3 = (0.0, 0.0, 1.0)
    down: Vec3 = (0.0, 0.0, -1.0)
    ux: Vec3 = (1.0, 0.0, 0.0)
    vy: Vec3 = (0.0, 1.0, 0.0)

    _emit_labeled_rect(
        tris,
        (in_lo, in_hi, 0.0, in_lo),
        bot_bar_labels,
        hole_pad=hole_pad,
        depth=deboss,
        roof_vertical=False,
        map_pt=map_top,
        out_normal=up,
        u_dir=ux,
        v_dir=vy,
        v_edge_splits=(chamfer,),
    )
    _emit_labeled_rect(
        tris,
        (in_lo, in_hi, in_hi, size),
        top_bar_labels,
        hole_pad=hole_pad,
        depth=deboss,
        roof_vertical=False,
        map_pt=map_top,
        out_normal=up,
        u_dir=ux,
        v_dir=vy,
        v_edge_splits=(size - chamfer,),
    )
    for rect in (
        (0.0, chamfer, chamfer, in_lo),
        (0.0, chamfer, in_lo, in_hi),
        (chamfer, in_lo, in_lo, in_hi),
        (0.0, chamfer, in_hi, size - chamfer),
        (size - chamfer, size, chamfer, in_lo),
        (in_hi, size - chamfer, in_lo, in_hi),
        (size - chamfer, size, in_lo, in_hi),
        (size - chamfer, size, in_hi, size - chamfer),
    ):
        _emit_labeled_rect(
            tris,
            rect,
            [],
            hole_pad=hole_pad,
            depth=deboss,
            roof_vertical=False,
            map_pt=map_top,
            out_normal=up,
            u_dir=ux,
            v_dir=vy,
        )
    # 4 corner blocks (matching x=3,8,92,97 and y=3,8,92,97 cleanly with zero T-junctions).
    for q in (
        (
            (chamfer, 0.0, height),
            (in_lo, 0.0, height),
            (in_lo, chamfer, height),
            (chamfer, chamfer, height),
        ),
        (
            (in_hi, 0.0, height),
            (size - chamfer, 0.0, height),
            (size - chamfer, chamfer, height),
            (in_hi, chamfer, height),
        ),
        (
            (in_hi, size - chamfer, height),
            (size - chamfer, size - chamfer, height),
            (size - chamfer, size, height),
            (in_hi, size, height),
        ),
        (
            (chamfer, size - chamfer, height),
            (in_lo, size - chamfer, height),
            (in_lo, size, height),
            (chamfer, size, height),
        ),
        (
            (chamfer, chamfer, height),
            (in_lo, chamfer, height),
            (in_lo, in_lo, height),
            (chamfer, in_lo, height),
        ),
        (
            (chamfer, in_hi, height),
            (in_lo, in_hi, height),
            (in_lo, size - chamfer, height),
            (chamfer, size - chamfer, height),
        ),
        (
            (in_hi, chamfer, height),
            (size - chamfer, chamfer, height),
            (size - chamfer, in_lo, height),
            (in_hi, in_lo, height),
        ),
        (
            (in_hi, in_hi, height),
            (size - chamfer, in_hi, height),
            (size - chamfer, size - chamfer, height),
            (in_hi, size - chamfer, height),
        ),
    ):
        _add_oriented_quad(tris, *q, up)
    for t in (
        ((chamfer, 0.0, height), (chamfer, chamfer, height), (0.0, chamfer, height)),
        ((size - chamfer, 0.0, height), (size, chamfer, height), (size - chamfer, chamfer, height)),
        (
            (size - chamfer, size - chamfer, height),
            (size, size - chamfer, height),
            (size - chamfer, size, height),
        ),
        ((0.0, size - chamfer, height), (chamfer, size - chamfer, height), (chamfer, size, height)),
    ):
        _add_oriented_tri(tris, *t, up)

    # 2. Outer vertical octagon walls (Z = bevel -> height) sharing exact breakpoints.
    def _emit_ring_wall(
        pts_lo: Sequence[tuple[float, float]],
        pts_hi: Sequence[tuple[float, float]],
        z_lo: float,
        z_hi: float,
        normals: Sequence[Vec3],
    ) -> None:
        n = len(pts_lo)
        for k in range(n):
            k1 = (k + 1) % n
            _add_oriented_quad(
                tris,
                (pts_lo[k][0], pts_lo[k][1], z_lo),
                (pts_lo[k1][0], pts_lo[k1][1], z_lo),
                (pts_hi[k1][0], pts_hi[k1][1], z_hi),
                (pts_hi[k][0], pts_hi[k][1], z_hi),
                normals[k],
            )

    # Use matching breakpoints [3, 8, 92, 97] along the outer ring.
    outer_top_ring = [
        (chamfer, 0.0),
        (in_lo, 0.0),
        (in_hi, 0.0),
        (size - chamfer, 0.0),
        (size, chamfer),
        (size, in_lo),
        (size, in_hi),
        (size, size - chamfer),
        (size - chamfer, size),
        (in_hi, size),
        (in_lo, size),
        (chamfer, size),
        (0.0, size - chamfer),
        (0.0, in_hi),
        (0.0, in_lo),
        (0.0, chamfer),
    ]
    outer_bot_ring = [
        (bot_c, bevel),
        (in_lo, bevel),
        (in_hi, bevel),
        (size - bot_c, bevel),
        (size - bevel, bot_c),
        (size - bevel, in_lo),
        (size - bevel, in_hi),
        (size - bevel, size - bot_c),
        (size - bot_c, size - bevel),
        (in_hi, size - bevel),
        (in_lo, size - bevel),
        (bot_c, size - bevel),
        (bevel, size - bot_c),
        (bevel, in_hi),
        (bevel, in_lo),
        (bevel, bot_c),
    ]
    outer_normals_v: list[Vec3] = [
        (0, -1, 0),
        (0, -1, 0),
        (0, -1, 0),
        (1, -1, 0),
        (1, 0, 0),
        (1, 0, 0),
        (1, 0, 0),
        (1, 1, 0),
        (0, 1, 0),
        (0, 1, 0),
        (0, 1, 0),
        (-1, 1, 0),
        (-1, 0, 0),
        (-1, 0, 0),
        (-1, 0, 0),
        (-1, -1, 0),
    ]
    outer_normals_b: list[Vec3] = [(nx, ny, -1) for nx, ny, _ in outer_normals_v]
    _emit_ring_wall(outer_top_ring, outer_top_ring, bevel, height, outer_normals_v)
    _emit_ring_wall(outer_bot_ring, outer_top_ring, 0.0, bevel, outer_normals_b)

    # 3. Inner square walls & bottom 45-degree elephant's-foot bevel.
    inner_top_ring = [(in_lo, in_lo), (in_hi, in_lo), (in_hi, in_hi), (in_lo, in_hi)]
    inner_bot_ring = [
        (in_bot_lo, in_bot_lo),
        (in_bot_hi, in_bot_lo),
        (in_bot_hi, in_bot_hi),
        (in_bot_lo, in_bot_hi),
    ]
    inner_normals_v: list[Vec3] = [(0, 1, 0), (-1, 0, 0), (0, -1, 0), (1, 0, 0)]
    inner_normals_b: list[Vec3] = [(nx, ny, -1) for nx, ny, _ in inner_normals_v]
    _emit_ring_wall(inner_top_ring, inner_top_ring, bevel, height, inner_normals_v)
    _emit_ring_wall(inner_bot_ring, inner_top_ring, 0.0, bevel, inner_normals_b)

    # 4. Flat bed face (Z = 0.0), sharing exact outer & inner ring vertices.
    # Outer straight bars use [in_lo, in_hi]; inner hole edges use [in_bot_lo, in_bot_hi].
    for p_in0, p_in1, p_out0, p_out1 in (
        (
            (in_bot_lo, in_bot_lo, 0.0),
            (in_bot_hi, in_bot_lo, 0.0),
            (in_lo, bevel, 0.0),
            (in_hi, bevel, 0.0),
        ),
        (
            (in_bot_lo, in_bot_hi, 0.0),
            (in_bot_hi, in_bot_hi, 0.0),
            (in_lo, size - bevel, 0.0),
            (in_hi, size - bevel, 0.0),
        ),
        (
            (in_bot_lo, in_bot_lo, 0.0),
            (in_bot_lo, in_bot_hi, 0.0),
            (bevel, in_lo, 0.0),
            (bevel, in_hi, 0.0),
        ),
        (
            (in_bot_hi, in_bot_lo, 0.0),
            (in_bot_hi, in_bot_hi, 0.0),
            (size - bevel, in_lo, 0.0),
            (size - bevel, in_hi, 0.0),
        ),
    ):
        _add_oriented_quad(tris, p_in0, p_in1, p_out1, p_out0, down)
    for t in (
        # Bottom-left corner
        ((bot_c, bevel, 0.0), (in_lo, bevel, 0.0), (in_bot_lo, in_bot_lo, 0.0)),
        ((bevel, bot_c, 0.0), (bot_c, bevel, 0.0), (in_bot_lo, in_bot_lo, 0.0)),
        ((bevel, in_lo, 0.0), (bevel, bot_c, 0.0), (in_bot_lo, in_bot_lo, 0.0)),
        # Bottom-right corner
        ((in_hi, bevel, 0.0), (size - bot_c, bevel, 0.0), (in_bot_hi, in_bot_lo, 0.0)),
        ((size - bot_c, bevel, 0.0), (size - bevel, bot_c, 0.0), (in_bot_hi, in_bot_lo, 0.0)),
        ((size - bevel, bot_c, 0.0), (size - bevel, in_lo, 0.0), (in_bot_hi, in_bot_lo, 0.0)),
        # Top-right corner
        (
            (size - bevel, in_hi, 0.0),
            (size - bevel, size - bot_c, 0.0),
            (in_bot_hi, in_bot_hi, 0.0),
        ),
        (
            (size - bevel, size - bot_c, 0.0),
            (size - bot_c, size - bevel, 0.0),
            (in_bot_hi, in_bot_hi, 0.0),
        ),
        (
            (size - bot_c, size - bevel, 0.0),
            (in_hi, size - bevel, 0.0),
            (in_bot_hi, in_bot_hi, 0.0),
        ),
        # Top-left corner
        ((in_lo, size - bevel, 0.0), (bot_c, size - bevel, 0.0), (in_bot_lo, in_bot_hi, 0.0)),
        ((bot_c, size - bevel, 0.0), (bevel, size - bot_c, 0.0), (in_bot_lo, in_bot_hi, 0.0)),
        ((bevel, size - bot_c, 0.0), (bevel, in_hi, 0.0), (in_bot_lo, in_bot_hi, 0.0)),
    ):
        _add_oriented_tri(tris, *t, down)

    return _pack_binary_stl(XY_HEADER, tris)


def build_xyz_triad_stl() -> bytes:
    """Build the support-free 80 x 80 x 80 mm 3-wall orthogonal corner triad binary STL."""
    size = 80.0
    wall = 4.0
    base_h = 4.0
    base_w = 10.0  # inner opening [10, 70] x [10, 70] -> 6 mm shelf along X/Y in [4, 10]
    chamfer = 2.0  # outer bottom bevel Z=0..2 & top corner chamfers Z=78..80
    inner_bevel = 0.6  # inner base elephant's-foot bevel Z=0..0.6
    deboss = 0.4
    pitch = 0.85  # 4.25 x 4.25 mm bold letters inside 10 mm / 8 mm bars
    shelf_pitch = 0.75  # 3.75 x 3.75 mm inside 6 mm interior shelf
    hole_pad = 0.35

    in_lo = base_w  # 10.0
    in_hi = size - base_w  # 70.0
    in_bot_lo = _snap(in_lo - inner_bevel)  # 9.4
    in_bot_hi = _snap(in_hi + inner_bevel)  # 70.6

    cut_lo = 10.0
    cut_hi = 70.0
    cut_mid = 40.0
    cut_z_lo = 10.0
    cut_z_knee = 40.0
    cut_z_peak = 70.0

    # Labels grouped into clean coarse wall rectangles (leaving all outer seams unsplit).
    xz_bot = [
        LabelSpec("A", 2.8, 3.475, pitch),
        LabelSpec("X", 35.2, 3.475, pitch),
        LabelSpec("Z", 40.55, 3.475, pitch),
        LabelSpec("D", 72.95, 3.475, pitch),
    ]
    xz_top_b = [LabelSpec("B", 2.8, 71.875, pitch)]
    xz_top_c = [LabelSpec("C", 72.95, 71.875, pitch)]

    yz_bot = [
        LabelSpec("A", 2.8, 3.475, pitch, reverse_u=True),
        LabelSpec("Z", 35.2, 3.475, pitch, reverse_u=True),
        LabelSpec("Y", 40.55, 3.475, pitch, reverse_u=True),
        LabelSpec("D", 72.95, 3.475, pitch, reverse_u=True),
    ]
    yz_top_b = [LabelSpec("B", 2.8, 71.875, pitch, reverse_u=True)]
    yz_top_c = [LabelSpec("C", 72.95, 71.875, pitch, reverse_u=True)]

    xy_a = [LabelSpec("A", 11.5, 5.125, shelf_pitch)]
    xy_d = [LabelSpec("D", 72.5, 5.125, shelf_pitch)]
    xy_b = [LabelSpec("B", 4.9, 72.875, pitch)]
    xy_xy = [
        LabelSpec("X", 35.2, 72.875, pitch),
        LabelSpec("Y", 40.55, 72.875, pitch),
    ]
    xy_c = [LabelSpec("C", 72.875, 72.875, pitch)]

    tris: list[Tri] = []
    ux: Vec3 = (1.0, 0.0, 0.0)
    uy: Vec3 = (0.0, 1.0, 0.0)
    uz: Vec3 = (0.0, 0.0, 1.0)
    neg_x: Vec3 = (-1.0, 0.0, 0.0)
    neg_y: Vec3 = (0.0, -1.0, 0.0)
    neg_z: Vec3 = (0.0, 0.0, -1.0)

    def _emit_outer_wall(
        bot_labels: Sequence[LabelSpec],
        top_b_labels: Sequence[LabelSpec],
        top_c_labels: Sequence[LabelSpec],
        map_pt: Callable[[float, float, float], Vec3],
        out_n: Vec3,
        u_dir: Vec3,
    ) -> None:
        # Bottom full bar [0, 80] x [2, 10] split at u=10, 70 to align with side bars and sill.
        # Split bottom bar at x=4? Wait: outer face meets bottom bevel along [0, 80] at Z=2.
        # Keep Z=2..10 as one single rect [0, 80] x [2, 10] for minimal triangles + clean labels!
        _emit_labeled_rect(
            tris,
            (0.0, size, chamfer, cut_z_lo),
            bot_labels,
            hole_pad=hole_pad,
            depth=deboss,
            roof_vertical=True,
            map_pt=map_pt,
            out_normal=out_n,
            u_dir=u_dir,
            v_dir=uz,
        )
        # Side bars Z=10..70 (left u=0..10, right u=70..80), meeting cutout side & roof knee.
        for rect in (
            (0.0, cut_lo, cut_z_lo, cut_z_knee),
            (0.0, cut_lo, cut_z_knee, cut_z_peak),
            (cut_hi, size, cut_z_lo, cut_z_knee),
            (cut_hi, size, cut_z_knee, cut_z_peak),
        ):
            _emit_labeled_rect(
                tris,
                rect,
                [],
                hole_pad=hole_pad,
                depth=deboss,
                roof_vertical=True,
                map_pt=map_pt,
                out_normal=out_n,
                u_dir=u_dir,
                v_dir=uz,
            )
        # Two triangles filling above the 45-degree pointed roof (Z=40..70).
        _add_oriented_tri(
            tris,
            map_pt(cut_lo, cut_z_knee, 0.0),
            map_pt(cut_mid, cut_z_peak, 0.0),
            map_pt(cut_lo, cut_z_peak, 0.0),
            out_n,
        )
        _add_oriented_tri(
            tris,
            map_pt(cut_hi, cut_z_knee, 0.0),
            map_pt(cut_hi, cut_z_peak, 0.0),
            map_pt(cut_mid, cut_z_peak, 0.0),
            out_n,
        )
        # Top band Z=70..78: left [0,10], mid [10,70], right [70,80].
        _emit_labeled_rect(
            tris,
            (0.0, cut_lo, cut_z_peak, size - chamfer),
            top_b_labels,
            hole_pad=hole_pad,
            depth=deboss,
            roof_vertical=True,
            map_pt=map_pt,
            out_normal=out_n,
            u_dir=u_dir,
            v_dir=uz,
        )
        _emit_labeled_rect(
            tris,
            (cut_lo, cut_hi, cut_z_peak, size - chamfer),
            [],
            hole_pad=hole_pad,
            depth=deboss,
            roof_vertical=True,
            map_pt=map_pt,
            out_normal=out_n,
            u_dir=u_dir,
            v_dir=uz,
        )
        _emit_labeled_rect(
            tris,
            (cut_hi, size, cut_z_peak, size - chamfer),
            top_c_labels,
            hole_pad=hole_pad,
            depth=deboss,
            roof_vertical=True,
            map_pt=map_pt,
            out_normal=out_n,
            u_dir=u_dir,
            v_dir=uz,
        )
        # Top chamfer band Z=78..80 (chamfer triangles at B and C + center quad [2, 78]).
        _add_oriented_tri(
            tris,
            map_pt(0.0, size - chamfer, 0.0),
            map_pt(chamfer, size - chamfer, 0.0),
            map_pt(chamfer, size, 0.0),
            out_n,
        )
        _add_oriented_quad(
            tris,
            map_pt(chamfer, size - chamfer, 0.0),
            map_pt(size - chamfer, size - chamfer, 0.0),
            map_pt(size - chamfer, size, 0.0),
            map_pt(chamfer, size, 0.0),
            out_n,
        )
        _add_oriented_tri(
            tris,
            map_pt(size - chamfer, size - chamfer, 0.0),
            map_pt(size, size - chamfer, 0.0),
            map_pt(size - chamfer, size, 0.0),
            out_n,
        )

    # Bridge bottom/top bands and chamfer transitions cleanly to match Z=10 and Z=78 seams.
    def _emit_outer_wall_exact(
        bot_labels: Sequence[LabelSpec],
        top_b_labels: Sequence[LabelSpec],
        top_c_labels: Sequence[LabelSpec],
        map_pt: Callable[[float, float, float], Vec3],
        out_n: Vec3,
        u_dir: Vec3,
    ) -> None:
        # Bottom bar Z=2..9.2 keeps outer bevel edge [0, 80] unsplit, then bridges to [0,10,70,80].
        _emit_labeled_rect(
            tris,
            (0.0, size, chamfer, 9.2),
            bot_labels,
            hole_pad=hole_pad,
            depth=deboss,
            roof_vertical=True,
            map_pt=map_pt,
            out_normal=out_n,
            u_dir=u_dir,
            v_dir=uz,
        )
        # Transition band Z=9.2..10.0 bridging bottom edge (0,80) to top edge (0,10,70,80).
        _add_polyline_bridge(
            tris,
            [map_pt(0.0, 9.2, 0.0), map_pt(size, 9.2, 0.0)],
            [
                map_pt(0.0, cut_z_lo, 0.0),
                map_pt(cut_lo, cut_z_lo, 0.0),
                map_pt(cut_hi, cut_z_lo, 0.0),
                map_pt(size, cut_z_lo, 0.0),
            ],
            out_n,
        )
        # Side bars Z=10..70
        for rect in (
            (0.0, cut_lo, cut_z_lo, cut_z_knee),
            (0.0, cut_lo, cut_z_knee, cut_z_peak),
            (cut_hi, size, cut_z_lo, cut_z_knee),
            (cut_hi, size, cut_z_knee, cut_z_peak),
        ):
            _emit_labeled_rect(
                tris,
                rect,
                [],
                hole_pad=hole_pad,
                depth=deboss,
                roof_vertical=True,
                map_pt=map_pt,
                out_normal=out_n,
                u_dir=u_dir,
                v_dir=uz,
            )
        # Roof spandrel triangles Z=40..70
        _add_oriented_tri(
            tris,
            map_pt(cut_lo, cut_z_knee, 0.0),
            map_pt(cut_mid, cut_z_peak, 0.0),
            map_pt(cut_lo, cut_z_peak, 0.0),
            out_n,
        )
        _add_oriented_tri(
            tris,
            map_pt(cut_hi, cut_z_knee, 0.0),
            map_pt(cut_hi, cut_z_peak, 0.0),
            map_pt(cut_mid, cut_z_peak, 0.0),
            out_n,
        )
        # Top band Z=70..78: [0,10], [10,40], [40,70], [70,80]
        _emit_labeled_rect(
            tris,
            (0.0, cut_lo, cut_z_peak, size - chamfer),
            top_b_labels,
            hole_pad=hole_pad,
            depth=deboss,
            roof_vertical=True,
            map_pt=map_pt,
            out_normal=out_n,
            u_dir=u_dir,
            v_dir=uz,
        )
        _add_oriented_quad(
            tris,
            map_pt(cut_lo, cut_z_peak, 0.0),
            map_pt(cut_mid, cut_z_peak, 0.0),
            map_pt(cut_mid, size - chamfer, 0.0),
            map_pt(cut_lo, size - chamfer, 0.0),
            out_n,
        )
        _add_oriented_quad(
            tris,
            map_pt(cut_mid, cut_z_peak, 0.0),
            map_pt(cut_hi, cut_z_peak, 0.0),
            map_pt(cut_hi, size - chamfer, 0.0),
            map_pt(cut_mid, size - chamfer, 0.0),
            out_n,
        )
        _emit_labeled_rect(
            tris,
            (cut_hi, size, cut_z_peak, size - chamfer),
            top_c_labels,
            hole_pad=hole_pad,
            depth=deboss,
            roof_vertical=True,
            map_pt=map_pt,
            out_normal=out_n,
            u_dir=u_dir,
            v_dir=uz,
        )
        # Top chamfer band Z=78..80, matching Z=78 breakpoints [0, 10, 40, 70, 80] via bridge.
        _add_polyline_bridge(
            tris,
            [
                map_pt(0.0, size - chamfer, 0.0),
                map_pt(cut_lo, size - chamfer, 0.0),
                map_pt(cut_mid, size - chamfer, 0.0),
                map_pt(cut_hi, size - chamfer, 0.0),
                map_pt(size, size - chamfer, 0.0),
            ],
            [
                map_pt(chamfer, size, 0.0),
                map_pt(wall, size, 0.0),
                map_pt(size - chamfer, size, 0.0),
            ],
            out_n,
        )

    del _emit_outer_wall  # superseded by _emit_outer_wall_exact above

    # 1. Outer XZ (Y=0) and Outer YZ (X=0) faces
    _emit_outer_wall_exact(xz_bot, xz_top_b, xz_top_c, lambda u, v, d: (u, d, v), neg_y, ux)
    _emit_outer_wall_exact(yz_bot, yz_top_b, yz_top_c, lambda u, v, d: (d, u, v), neg_x, uy)

    # 2. Inner XZ (Y=4, X=4..80, Z=4..80) and Inner YZ (X=4, Y=4..80, Z=4..80) faces
    def _emit_inner_wall(
        map_pt: Callable[[float, float], Vec3],
        out_n: Vec3,
    ) -> None:
        # Bottom strip Z=4..10 split at u=10, 70 (matches base shelf seams cleanly!)
        for u0, u1 in ((wall, cut_lo), (cut_lo, cut_hi), (cut_hi, size)):
            _add_oriented_quad(
                tris,
                map_pt(u0, base_h),
                map_pt(u1, base_h),
                map_pt(u1, cut_z_lo),
                map_pt(u0, cut_z_lo),
                out_n,
            )
        # Side bars Z=10..70
        for u0, u1 in ((wall, cut_lo), (cut_hi, size)):
            _add_oriented_quad(
                tris,
                map_pt(u0, cut_z_lo),
                map_pt(u1, cut_z_lo),
                map_pt(u1, cut_z_knee),
                map_pt(u0, cut_z_knee),
                out_n,
            )
            _add_oriented_quad(
                tris,
                map_pt(u0, cut_z_knee),
                map_pt(u1, cut_z_knee),
                map_pt(u1, cut_z_peak),
                map_pt(u0, cut_z_peak),
                out_n,
            )
        # Roof spandrels Z=40..70
        _add_oriented_tri(
            tris,
            map_pt(cut_lo, cut_z_knee),
            map_pt(cut_mid, cut_z_peak),
            map_pt(cut_lo, cut_z_peak),
            out_n,
        )
        _add_oriented_tri(
            tris,
            map_pt(cut_hi, cut_z_knee),
            map_pt(cut_hi, cut_z_peak),
            map_pt(cut_mid, cut_z_peak),
            out_n,
        )
        # Top band Z=70..78
        for u0, u1 in ((wall, cut_lo), (cut_lo, cut_mid), (cut_mid, cut_hi), (cut_hi, size)):
            _add_oriented_quad(
                tris,
                map_pt(u0, cut_z_peak),
                map_pt(u1, cut_z_peak),
                map_pt(u1, size - chamfer),
                map_pt(u0, size - chamfer),
                out_n,
            )
        # Top chamfer band Z=78..80 (single rim edge [4, 78] on top!)
        _add_polyline_bridge(
            tris,
            [
                map_pt(wall, size - chamfer),
                map_pt(cut_lo, size - chamfer),
                map_pt(cut_mid, size - chamfer),
                map_pt(cut_hi, size - chamfer),
                map_pt(size, size - chamfer),
            ],
            [map_pt(wall, size), map_pt(size - chamfer, size)],
            out_n,
        )

    _emit_inner_wall(lambda u, z: (u, wall, z), uy)
    _emit_inner_wall(lambda u, z: (wall, u, z), ux)

    # 3. Pentagon cutout tunnel walls (5 clean single quads each).
    pentagon = [
        (cut_lo, cut_z_lo),
        (cut_hi, cut_z_lo),
        (cut_hi, cut_z_knee),
        (cut_mid, cut_z_peak),
        (cut_lo, cut_z_knee),
    ]
    pent_normals_xz: list[Vec3] = [(0, 0, 1), (-1, 0, 0), (-1, 0, -1), (1, 0, -1), (1, 0, 0)]
    pent_normals_yz: list[Vec3] = [(0, 0, 1), (0, -1, 0), (0, -1, -1), (0, 1, -1), (0, 1, 0)]
    for k in range(5):
        u0, z0 = pentagon[k]
        u1, z1 = pentagon[(k + 1) % 5]
        _add_oriented_quad(
            tris,
            (u0, 0.0, z0),
            (u1, 0.0, z0 if k == 0 else z1),
            (u1, wall, z1),
            (u0, wall, z0),
            pent_normals_xz[k],
        )
        _add_oriented_quad(
            tris, (0.0, u0, z0), (0.0, u1, z1), (wall, u1, z1), (wall, u0, z0), pent_normals_yz[k]
        )

    # 4. Vertical wall end faces (X=80, Y=0..4; Y=80, X=0..4) + C top chamfers.
    # First close the Z=2..9.2 side edge on the outer XZ/YZ end faces cleanly.
    _add_polyline_bridge(
        tris,
        [
            (size, 0.0, chamfer),
            (size, 0.0, 9.2),
            (size, 0.0, cut_z_lo),
            (size, 0.0, cut_z_knee),
            (size, 0.0, cut_z_peak),
            (size, 0.0, size - chamfer),
        ],
        [
            (size, wall, base_h),
            (size, wall, cut_z_lo),
            (size, wall, cut_z_knee),
            (size, wall, cut_z_peak),
            (size, wall, size - chamfer),
        ],
        ux,
    )
    _add_oriented_quad(
        tris,
        (size, 0.0, size - chamfer),
        (size, wall, size - chamfer),
        (size - chamfer, wall, size),
        (size - chamfer, 0.0, size),
        (1.0, 0.0, 1.0),
    )
    _add_polyline_bridge(
        tris,
        [
            (0.0, size, chamfer),
            (0.0, size, 9.2),
            (0.0, size, cut_z_lo),
            (0.0, size, cut_z_knee),
            (0.0, size, cut_z_peak),
            (0.0, size, size - chamfer),
        ],
        [
            (wall, size, base_h),
            (wall, size, cut_z_lo),
            (wall, size, cut_z_knee),
            (wall, size, cut_z_peak),
            (wall, size, size - chamfer),
        ],
        uy,
    )
    _add_oriented_quad(
        tris,
        (0.0, size, size - chamfer),
        (wall, size, size - chamfer),
        (wall, size - chamfer, size),
        (0.0, size - chamfer, size),
        (0.0, 1.0, 1.0),
    )

    # 5. Shared B top corner chamfer triangle (0,0,78)-(2,0,80)-(0,2,80) + top rim (Z=80.0).
    _add_oriented_tri(
        tris,
        (0.0, 0.0, size - chamfer),
        (chamfer, 0.0, size),
        (0.0, chamfer, size),
        (-1.0, -1.0, 1.0),
    )
    # Top rim L-shape with exact shared vertices along X=2,4,78 and Y=2,4,78.
    _add_oriented_tri(tris, (chamfer, 0.0, size), (wall, 0.0, size), (wall, wall, size), uz)
    _add_oriented_tri(tris, (chamfer, 0.0, size), (wall, wall, size), (0.0, chamfer, size), uz)
    _add_oriented_tri(tris, (0.0, chamfer, size), (wall, wall, size), (0.0, wall, size), uz)
    _add_oriented_quad(
        tris,
        (wall, 0.0, size),
        (size - chamfer, 0.0, size),
        (size - chamfer, wall, size),
        (wall, wall, size),
        uz,
    )
    _add_oriented_quad(
        tris,
        (0.0, wall, size),
        (wall, wall, size),
        (wall, size - chamfer, size),
        (0.0, size - chamfer, size),
        uz,
    )

    # 6. Exposed XY base top face (Z = 4.0) matching inner walls & hole [10,70]x[10,70].
    map_xy = lambda u, v, d: (u, v, base_h - d)  # noqa: E731
    _emit_labeled_rect(
        tris,
        (wall, in_lo, wall, in_lo),
        [],
        hole_pad=hole_pad,
        depth=deboss,
        roof_vertical=False,
        map_pt=map_xy,
        out_normal=uz,
        u_dir=ux,
        v_dir=uy,
    )
    _emit_labeled_rect(
        tris,
        (in_lo, in_hi, wall, in_lo),
        xy_a,
        hole_pad=hole_pad,
        depth=deboss,
        roof_vertical=False,
        map_pt=map_xy,
        out_normal=uz,
        u_dir=ux,
        v_dir=uy,
    )
    _emit_labeled_rect(
        tris,
        (in_hi, size, wall, in_lo),
        xy_d,
        hole_pad=hole_pad,
        depth=deboss,
        roof_vertical=False,
        map_pt=map_xy,
        out_normal=uz,
        u_dir=ux,
        v_dir=uy,
    )
    _emit_labeled_rect(
        tris,
        (wall, in_lo, in_lo, in_hi),
        [],
        hole_pad=hole_pad,
        depth=deboss,
        roof_vertical=False,
        map_pt=map_xy,
        out_normal=uz,
        u_dir=ux,
        v_dir=uy,
    )
    _emit_labeled_rect(
        tris,
        (in_hi, size, in_lo, in_hi),
        [],
        hole_pad=hole_pad,
        depth=deboss,
        roof_vertical=False,
        map_pt=map_xy,
        out_normal=uz,
        u_dir=ux,
        v_dir=uy,
    )
    _emit_labeled_rect(
        tris,
        (wall, in_lo, in_hi, size),
        xy_b,
        hole_pad=hole_pad,
        depth=deboss,
        roof_vertical=False,
        map_pt=map_xy,
        out_normal=uz,
        u_dir=ux,
        v_dir=uy,
    )
    _emit_labeled_rect(
        tris,
        (in_lo, in_hi, in_hi, size),
        xy_xy,
        hole_pad=hole_pad,
        depth=deboss,
        roof_vertical=False,
        map_pt=map_xy,
        out_normal=uz,
        u_dir=ux,
        v_dir=uy,
    )
    _emit_labeled_rect(
        tris,
        (in_hi, size, in_hi, size),
        xy_c,
        hole_pad=hole_pad,
        depth=deboss,
        roof_vertical=False,
        map_pt=map_xy,
        out_normal=uz,
        u_dir=ux,
        v_dir=uy,
    )

    # 7. Outer +X and +Y base vertical strips (Z = 2 -> 4), matching (size,0,2)-(size,4,4) cleanly.
    _add_oriented_tri(tris, (size, 0.0, chamfer), (size, wall, chamfer), (size, wall, base_h), ux)
    _add_polyline_bridge(
        tris,
        [(size, wall, chamfer), (size, size, chamfer)],
        [(size, wall, base_h), (size, in_lo, base_h), (size, in_hi, base_h), (size, size, base_h)],
        ux,
    )
    _add_oriented_tri(tris, (0.0, size, chamfer), (wall, size, base_h), (wall, size, chamfer), uy)
    _add_polyline_bridge(
        tris,
        [(wall, size, chamfer), (size, size, chamfer)],
        [(wall, size, base_h), (in_lo, size, base_h), (in_hi, size, base_h), (size, size, base_h)],
        uy,
    )

    # 8. Outer bottom 45-degree bevel (Z = 0 -> 2), matching seam vertices at wall=4.
    _add_oriented_quad(
        tris,
        (chamfer, chamfer, 0.0),
        (size - chamfer, chamfer, 0.0),
        (size, 0.0, chamfer),
        (0.0, 0.0, chamfer),
        (0, -1, -1),
    )
    _add_polyline_bridge(
        tris,
        [(size - chamfer, chamfer, 0.0), (size - chamfer, size - chamfer, 0.0)],
        [(size, 0.0, chamfer), (size, wall, chamfer), (size, size, chamfer)],
        (1, 0, -1),
    )
    _add_polyline_bridge(
        tris,
        [(chamfer, size - chamfer, 0.0), (size - chamfer, size - chamfer, 0.0)],
        [(0.0, size, chamfer), (wall, size, chamfer), (size, size, chamfer)],
        (0, 1, -1),
    )
    _add_oriented_quad(
        tris,
        (chamfer, size - chamfer, 0.0),
        (chamfer, chamfer, 0.0),
        (0.0, 0.0, chamfer),
        (0.0, size, chamfer),
        (-1, 0, -1),
    )

    # 9. Inner base hole walls (Z = 0.6 -> 4.0) and inner bottom 45-deg bevel (Z = 0 -> 0.6).
    for p0, p1, p2, p3, n_hint in (
        (
            (in_lo, in_lo, inner_bevel),
            (in_hi, in_lo, inner_bevel),
            (in_hi, in_lo, base_h),
            (in_lo, in_lo, base_h),
            uy,
        ),
        (
            (in_hi, in_lo, inner_bevel),
            (in_hi, in_hi, inner_bevel),
            (in_hi, in_hi, base_h),
            (in_hi, in_lo, base_h),
            neg_x,
        ),
        (
            (in_hi, in_hi, inner_bevel),
            (in_lo, in_hi, inner_bevel),
            (in_lo, in_hi, base_h),
            (in_hi, in_hi, base_h),
            neg_y,
        ),
        (
            (in_lo, in_hi, inner_bevel),
            (in_lo, in_lo, inner_bevel),
            (in_lo, in_lo, base_h),
            (in_lo, in_hi, base_h),
            ux,
        ),
        (
            (in_bot_lo, in_bot_lo, 0.0),
            (in_bot_hi, in_bot_lo, 0.0),
            (in_hi, in_lo, inner_bevel),
            (in_lo, in_lo, inner_bevel),
            (0, 1, -1),
        ),
        (
            (in_bot_hi, in_bot_lo, 0.0),
            (in_bot_hi, in_bot_hi, 0.0),
            (in_hi, in_hi, inner_bevel),
            (in_hi, in_lo, inner_bevel),
            (-1, 0, -1),
        ),
        (
            (in_bot_hi, in_bot_hi, 0.0),
            (in_bot_lo, in_bot_hi, 0.0),
            (in_lo, in_hi, inner_bevel),
            (in_hi, in_hi, inner_bevel),
            (0, -1, -1),
        ),
        (
            (in_bot_lo, in_bot_hi, 0.0),
            (in_bot_lo, in_bot_lo, 0.0),
            (in_lo, in_lo, inner_bevel),
            (in_lo, in_hi, inner_bevel),
            (1, 0, -1),
        ),
    ):
        _add_oriented_quad(tris, p0, p1, p2, p3, n_hint)

    # 10. Bed face (Z = 0.0): [2, 78] x [2, 78] minus [9.4, 70.6] x [9.4, 70.6].
    for q in (
        (
            (chamfer, chamfer, 0.0),
            (size - chamfer, chamfer, 0.0),
            (in_bot_hi, in_bot_lo, 0.0),
            (in_bot_lo, in_bot_lo, 0.0),
        ),
        (
            (size - chamfer, chamfer, 0.0),
            (size - chamfer, size - chamfer, 0.0),
            (in_bot_hi, in_bot_hi, 0.0),
            (in_bot_hi, in_bot_lo, 0.0),
        ),
        (
            (size - chamfer, size - chamfer, 0.0),
            (chamfer, size - chamfer, 0.0),
            (in_bot_lo, in_bot_hi, 0.0),
            (in_bot_hi, in_bot_hi, 0.0),
        ),
        (
            (chamfer, size - chamfer, 0.0),
            (chamfer, chamfer, 0.0),
            (in_bot_lo, in_bot_lo, 0.0),
            (in_bot_lo, in_bot_hi, 0.0),
        ),
    ):
        _add_oriented_quad(tris, *q, neg_z)

    return _pack_binary_stl(XYZ_HEADER, tris)


def validate_stl_bytes(
    raw: bytes,
    *,
    expected_bbox: tuple[Vec3, Vec3],
    max_overhang_deg: float = 45.0,
) -> dict[str, Any]:
    """Validate binary STL structure, manifoldness, bbox, and max overhang angle."""
    if len(raw) < 84:
        raise ValueError(f"STL too short: {len(raw)} bytes")
    if raw[:80].startswith(b"solid "):
        raise ValueError("Binary STL header must not start with 'solid '")
    tri_count = struct.unpack("<I", raw[80:84])[0]
    if tri_count <= 0:
        raise ValueError("STL contains zero triangles")
    if len(raw) != 84 + 50 * tri_count:
        raise ValueError(f"STL byte length {len(raw)} != expected {84 + 50 * tri_count}")

    min_nz = -math.sin(math.radians(max_overhang_deg)) - _OVERHANG_TOL
    edge_counts: dict[tuple[Vec3, Vec3], int] = {}
    signed_volume = 0.0
    worst_nz = 1.0
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []

    offset = 84
    for idx in range(tri_count):
        vals = struct.unpack("<12fH", raw[offset : offset + 50])
        offset += 50
        if not all(math.isfinite(v) for v in vals[:12]):
            raise ValueError(f"Non-finite coordinate at triangle {idx}")
        a: Vec3 = (vals[3], vals[4], vals[5])
        b: Vec3 = (vals[6], vals[7], vals[8])
        c: Vec3 = (vals[9], vals[10], vals[11])
        for pt in (a, b, c):
            xs.append(pt[0])
            ys.append(pt[1])
            zs.append(pt[2])
        n_raw = _cross(_sub(b, a), _sub(c, a))
        area2 = math.sqrt(_dot(n_raw, n_raw))
        if area2 <= 1e-12:
            raise ValueError(f"Degenerate triangle {idx}: {a}, {b}, {c}")
        n = (n_raw[0] / area2, n_raw[1] / area2, n_raw[2] / area2)

        on_bed = a[2] <= 1e-5 and b[2] <= 1e-5 and c[2] <= 1e-5
        if not on_bed:
            if n[2] < worst_nz:
                worst_nz = n[2]
            if n[2] < min_nz:
                overhang_deg = math.degrees(math.asin(max(-1.0, min(1.0, -n[2]))))
                raise ValueError(
                    f"Triangle {idx} exceeds max overhang {max_overhang_deg:.1f} deg: "
                    f"{overhang_deg:.2f} deg (nz={n[2]:.5f}) at {a}, {b}, {c}"
                )

        signed_volume += (
            a[0] * (b[1] * c[2] - b[2] * c[1])
            + a[1] * (b[2] * c[0] - b[0] * c[2])
            + a[2] * (b[0] * c[1] - b[1] * c[0])
        ) / 6.0
        for u, v in ((a, b), (b, c), (c, a)):
            edge_counts[(u, v)] = edge_counts.get((u, v), 0) + 1

    if len(edge_counts) != 3 * tri_count:
        raise ValueError(
            f"Non-manifold duplicate directed edges: {len(edge_counts)} vs {3 * tri_count}"
        )
    for (u, v), count in edge_counts.items():
        if count != 1 or edge_counts.get((v, u)) != 1:
            raise ValueError(f"Open or non-manifold edge: {u} -> {v} (count={count})")
    if signed_volume <= 0.0:
        raise ValueError(f"Expected positive signed volume, got {signed_volume}")

    bbox = ((min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))
    for lo_got, lo_exp in zip(bbox[0], expected_bbox[0], strict=True):
        if abs(lo_got - lo_exp) > 1e-4:
            raise ValueError(f"Bbox min mismatch: got {bbox}, expected {expected_bbox}")
    for hi_got, hi_exp in zip(bbox[1], expected_bbox[1], strict=True):
        if abs(hi_got - hi_exp) > 1e-4:
            raise ValueError(f"Bbox max mismatch: got {bbox}, expected {expected_bbox}")

    max_overhang = math.degrees(math.asin(max(0.0, min(1.0, -worst_nz))))
    vol_cm3 = signed_volume / 1000.0
    return {
        "bytes": len(raw),
        "triangles": tri_count,
        "volume_cm3": vol_cm3,
        "est_pla_grams": vol_cm3 * 1.24 * 0.95,
        "max_overhang_deg": max_overhang,
        "bbox": bbox,
    }


def generate_all() -> dict[str, tuple[bytes, dict[str, Any]]]:
    """Generate and validate all bundled calibration STLs."""
    xy_raw = build_xy_frame_stl()
    xy_stats = validate_stl_bytes(
        xy_raw,
        expected_bbox=((0.0, 0.0, 0.0), (100.0, 100.0, 4.0)),
    )
    xyz_raw = build_xyz_triad_stl()
    xyz_stats = validate_stl_bytes(
        xyz_raw,
        expected_bbox=((0.0, 0.0, 0.0), (80.0, 80.0, 80.0)),
    )
    return {
        XY_STL_NAME: (xy_raw, xy_stats),
        XYZ_STL_NAME: (xyz_raw, xyz_stats),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify checked-in STL assets match generated output byte-for-byte.",
    )
    args = parser.parse_args(argv)

    outputs = generate_all()
    stale: list[str] = []

    for fname, (payload, stats) in outputs.items():
        dest = ASSETS_DIR / fname
        if args.check:
            if not dest.is_file() or dest.read_bytes() != payload:
                stale.append(fname)
        else:
            ASSETS_DIR.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(payload)
        print(
            f"{fname}: {stats['triangles']} tris, {stats['bytes']} bytes, "
            f"{stats['volume_cm3']:.2f} cm^3 (~{stats['est_pla_grams']:.1f} g PLA), "
            f"max overhang {stats['max_overhang_deg']:.2f} deg"
        )

    if stale:
        print(
            f"ERROR: Stale calibration STL asset(s): {', '.join(stale)}. "
            "Run `python scripts/generate_calibration_stls.py`.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
