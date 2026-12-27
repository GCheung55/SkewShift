"""Unit, fixture, and randomized state-machine tests for skewshift.gcode_processor."""

from __future__ import annotations

import io
import random
import re
from pathlib import Path

import pytest

from skewshift.gcode_lexer import (
    detect_firmware_skew,
    extract_g28_axes,
    extract_role_name,
    fmt_e,
    fmt_fixed,
    fmt_xyz,
    parse_gm_opcode,
    parse_m_opcode,
    parse_tokens,
    sanitize_header_profile_name,
    split_line,
    strip_lexical_wrappers,
)
from skewshift.gcode_processor import (
    BedBounds,
    GCodeProcessingError,
    GCodeProcessor,
    ProcessingCancelledError,
    ProcessorConfig,
    has_applied_marker,
)
from skewshift.math_skew import SkewFactors, compensate_point

FIXTURES_DIR = Path(__file__).parent / "fixtures"
_PARAM_RE = re.compile(r"([XYZE])\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))", re.IGNORECASE)


def _run(
    gcode: str,
    *,
    s_xy: float = 0.01,
    s_xz: float = 0.0,
    s_yz: float = 0.0,
    bounds: BedBounds | None = None,
    policy: str = "error",
    allow_fw: bool = False,
    cancel_check=None,
) -> tuple[str, object]:
    bed_bounds = bounds if bounds is not None else BedBounds(0.0, 256.0, 0.0, 256.0)
    cfg = ProcessorConfig(
        profile_name="test-printer",
        factors=SkewFactors(s_xy=s_xy, s_xz=s_xz, s_yz=s_yz),
        bed_bounds=bed_bounds,
        out_of_bounds_policy=policy,  # type: ignore[arg-type]
        allow_firmware_skew_coexistence=allow_fw,
    )
    out = io.StringIO()
    stats = GCodeProcessor(cfg).process_stream(io.StringIO(gcode), out, cancel_check=cancel_check)
    return out.getvalue(), stats


@pytest.mark.parametrize(
    ("fixture_name", "bounds"),
    [
        ("bambu_x1c.gcode", BedBounds(0.0, 256.0, 0.0, 256.0)),
        ("klipper.gcode", BedBounds(0.0, 250.0, 0.0, 250.0)),
        ("marlin.gcode", BedBounds(0.0, 220.0, 0.0, 220.0)),
    ],
)
def test_real_fixtures_isolation_marker_and_arc_removal(
    fixture_name: str, bounds: BedBounds
) -> None:
    raw = (FIXTURES_DIR / fixture_name).read_text(encoding="utf-8")
    out_txt, stats = _run(raw, s_xy=0.005, s_xz=0.002, s_yz=-0.001, bounds=bounds)
    out_lines = out_txt.splitlines()

    assert out_lines[0].startswith('; SKEWSHIFT_APPLIED profile="test-printer"')
    assert len(out_lines[0]) < 4096
    assert stats.arcs_linearized >= 1
    assert stats.lines_skewed > 0

    # Zero G2/G3 moves should remain in output (all fixture arcs are inside BODY).
    for line in out_lines:
        code = line.split(";", 1)[0].strip()
        assert not re.search(r"(?:^|\s)G0*[23](?![\d.])", code, re.IGNORECASE)

    if fixture_name == "bambu_x1c.gcode":
        # AMS cutter & poop chute lines remain byte-identical
        assert "G1 X0 Y256 F12000 ; cutter" in out_lines
        assert "G1 X70 Y250 E10 F800" in out_lines
        # ; SKEW_DISABLE line stays verbatim
        assert "G1 X130 Y130 E0.5" in out_lines
        # ; CHANGE_LAYER Z-only move with non-zero s_xz/s_yz must synthesize X/Y (stays active!)
        z04_lines = [line for line in out_lines if "Z0.4" in line]
        assert any("X" in line and "Y" in line for line in z04_lines)
        # Epilogue stays byte-identical
        assert "G1 X0 Y250 F12000" in out_lines


def test_z_only_synthesis_in_g90_and_g91() -> None:
    gcode = (
        "\n".join(
            [
                "; LAYER_CHANGE",
                "G90",
                "M83",
                "G1 X100 Y100 Z0.2 F6000",
                "G1 Z10.2 F1200",
                "G91",
                "G1 Z10.0 F1200",
                "; END_GCODE",
            ]
        )
        + "\n"
    )
    out_txt, _ = _run(gcode, s_xy=0.0, s_xz=0.01, s_yz=-0.02)
    lines = out_txt.splitlines()
    # G1 Z10.2 -> X=-10.2*0.01=-0.102 (99.8980), Y=-10.2*(-0.02)=+0.204 (100.2040)
    z10_line = next(line for line in lines if "Z10.2" in line)
    assert "X99.8980" in z10_line and "Y100.2040" in z10_line
    # Next G91 G1 Z10.0 -> relative delta dx' = -0.1000, dy' = +0.2000
    rel_line = next(
        line for line in lines if "Z10 " in line or line.startswith("G1 X-0.1000 Y0.2000 Z10")
    )
    assert "X-0.1000" in rel_line and "Y0.2000" in rel_line


def test_e_conservation_across_m83_and_m82_arcs() -> None:
    # M83 relative E sum
    gcode_m83 = (
        "\n".join(
            [
                "; LAYER_CHANGE",
                "G90",
                "M83",
                "G1 X100 Y100 Z0.2",
                "G2 X150 Y100 I25 J0 E3.14159",
                "; END_GCODE",
            ]
        )
        + "\n"
    )
    out_m83, stats_m83 = _run(gcode_m83, s_xy=0.004)
    assert stats_m83.arcs_linearized == 1
    e_vals = [
        float(m.group(2))
        for line in out_m83.splitlines()
        if line.startswith("G1 ") and "X100.0000 Y100.0000" not in line
        for m in _PARAM_RE.finditer(line)
        if m.group(1) == "E"
    ]
    assert sum(e_vals) == pytest.approx(3.14159, abs=1e-5)

    # M82 absolute E ends at exact target E
    gcode_m82 = (
        "\n".join(
            [
                "; LAYER_CHANGE",
                "G90",
                "M82",
                "G92 E10.0",
                "G1 X100 Y100 Z0.2",
                "G3 X150 Y100 I25 J0 E13.14159",
                "; END_GCODE",
            ]
        )
        + "\n"
    )
    out_m82, _ = _run(gcode_m82, s_xy=0.004)
    arc_lines = [line for line in out_m82.splitlines() if line.startswith("G1 ") and "E" in line]
    last_e = [float(m.group(2)) for m in _PARAM_RE.finditer(arc_lines[-1]) if m.group(1) == "E"][-1]
    assert last_e == pytest.approx(13.14159, abs=1e-5)


def test_lexical_edge_cases_and_g28_reset() -> None:
    gcode = (
        "\n".join(
            [
                "N10 G28 X Y*12",
                "; LAYER_CHANGE",
                "N20 g1x100y100z0.2 (inline paren) ; trailing note",
                "N30 G28",
                "N40 G91",
                "N50 G1 X10 Y10",
                "; END_GCODE",
            ]
        )
        + "\n"
    )
    out_txt, _ = _run(gcode, s_xy=0.01)
    lines = out_txt.splitlines()
    # After N20 (z=0.2, x=100, y=100, pivot=128): x' = 100 - (100-128)*0.01 = 100.28
    assert any("X100.2800 Y100.0000" in line and "; trailing note" in line for line in lines)
    # After N30 G28, cursor is uninitialized so N50 G1 X10 Y10 emits verbatim
    assert "N50 G1 X10 Y10" in lines


def test_error_guardrails() -> None:
    with pytest.raises(GCodeProcessingError, match="G20"):
        _run("G20\n; LAYER_CHANGE\nG1 X1 Y1\n")

    with pytest.raises(GCodeProcessingError, match="G18"):
        _run("G18\n; LAYER_CHANGE\nG1 X10 Y10\nG2 X20 Z10 I5 K0\n")

    with pytest.raises(GCodeProcessingError, match=r"G90\.1"):
        _run("G90.1\n; LAYER_CHANGE\nG1 X10 Y10\n")

    with pytest.raises(GCodeProcessingError, match="G92 X/Y"):
        _run("; LAYER_CHANGE\nG1 X100 Y100\nG92 X0 Y0\n")

    with pytest.raises(GCodeProcessingError, match="Never entered printable BODY"):
        _run("G28\nG1 X10 Y10\n")

    # Bed boundary error vs log
    oob_gcode = "; LAYER_CHANGE\nG1 X255 Y255 Z0.2\n"
    with pytest.raises(GCodeProcessingError, match="bed bounds"):
        _run(oob_gcode, s_xy=-0.05)  # 255 - (255-128)*(-0.05) = 261.35 > 256
    out_log, stats_log = _run(oob_gcode, s_xy=-0.05, policy="log")
    assert stats_log.out_of_bounds is True
    assert "X261.3500" in out_log

    # Center-origin delta bed [-125, 125] passes negative coordinates cleanly
    delta_out, delta_stats = _run(
        "; LAYER_CHANGE\nG1 X-50 Y-50 Z0.2\n",
        s_xy=0.01,
        bounds=BedBounds(-125.0, 125.0, -125.0, 125.0),
    )
    assert delta_stats.out_of_bounds is False
    assert "X-49.5000 Y-50.0000" in delta_out

    # Firmware skew detection vs comment/CLEAR=1/coexistence
    with pytest.raises(GCodeProcessingError, match="SET_SKEW"):
        _run("SET_SKEW XY=141.5,141.3,100\n; LAYER_CHANGE\nG1 X100 Y100\n")
    with pytest.raises(GCodeProcessingError, match="M852"):
        _run("M852 I0.002\n; LAYER_CHANGE\nG1 X100 Y100\n")
    # Commented M852 and SET_SKEW CLEAR=1 must pass
    _, fw_clear_stats = _run("; M852 I0.002\nSET_SKEW CLEAR=1\n; LAYER_CHANGE\nG1 X100 Y100\n")
    assert fw_clear_stats.firmware_skew_detected is None
    # Coexistence opt-in passes
    _, fw_opt_stats = _run(
        "SKEW_PROFILE LOAD=default\n; LAYER_CHANGE\nG1 X100 Y100\n",
        allow_fw=True,
    )
    assert fw_opt_stats.firmware_skew_detected == "SKEW_PROFILE"


def test_cancellation_aborts_pass() -> None:
    lines = ["; LAYER_CHANGE\n", "G1 X100 Y100 Z0.2\n"] + ["G1 X110 Y110\n"] * 50_005
    with pytest.raises(ProcessingCancelledError):
        _run("".join(lines), cancel_check=lambda: True)


def test_seeded_randomized_modal_and_region_sequence() -> None:
    rng = random.Random(20261213)
    factors = SkewFactors(s_xy=0.008, s_xz=-0.003, s_yz=0.004)
    bounds = BedBounds(0.0, 256.0, 0.0, 256.0)
    lines = ["G28", "G1 X10 Y10 F6000", "; EXECUTABLE_BLOCK_START", "; LAYER_CHANGE", "G90", "M83"]
    abs_xyz = True
    x, y, z = 10.0, 10.0, 0.2
    lines.append("G1 X10 Y10 Z0.2")

    for step in range(300):
        roll = rng.random()
        if roll < 0.05:
            abs_xyz = not abs_xyz
            lines.append("G90" if abs_xyz else "G91")
        elif roll < 0.10:
            lines.append("; CP TOOLCHANGE START")
            if not abs_xyz:
                lines.append("G90")
            lines.append("G1 X0 Y256 F12000")
            if not abs_xyz:
                lines.append("G91")
            lines.append("; CP TOOLCHANGE END")
            x, y = 0.0, 256.0
        elif roll < 0.14:
            lines.append("M620 S0A")
            if not abs_xyz:
                lines.append("G90")
            lines.append("G1 X5 Y255 F12000")
            if not abs_xyz:
                lines.append("G91")
            lines.append("M621 S0A")
            x, y = 5.0, 255.0
        else:
            nx = rng.uniform(40.0, 200.0)
            ny = rng.uniform(40.0, 200.0)
            nz = z + (0.2 if step % 25 == 0 else 0.0)
            if abs_xyz:
                rx, ry, rz = round(nx, 3), round(ny, 3), round(nz, 3)
                lines.append(f"G1 X{rx:.3f} Y{ry:.3f} Z{rz:.3f} E0.1")
                x, y, z = rx, ry, rz
            else:
                dx, dy, dz = round(nx - x, 3), round(ny - y, 3), round(nz - z, 3)
                lines.append(f"G1 X{dx:.3f} Y{dy:.3f} Z{dz:.3f} E0.1")
                x, y, z = x + dx, y + dy, z + dz

    lines.append("; EXECUTABLE_BLOCK_END")
    lines.append("G1 X0 Y250 F12000")

    out_txt, stats = _run(
        "\n".join(lines) + "\n",
        s_xy=factors.s_xy,
        s_xz=factors.s_xz,
        s_yz=factors.s_yz,
        bounds=bounds,
    )
    assert stats.out_of_bounds is False
    out_lines = out_txt.splitlines()
    # Hard-stop lines inside toolchanges/epilogue must remain verbatim
    assert "G1 X0 Y256 F12000" in out_lines
    assert "G1 X5 Y255 F12000" in out_lines
    assert "G1 X0 Y250 F12000" in out_lines
    # Final point check in G90 if last move was G90
    if abs_xyz:
        exp_x, exp_y, _ = compensate_point(x, y, z, bounds.center_xy, factors)
        last_body_g1 = [line for line in out_lines if line.startswith("G1 ")][-2]
        assert f"X{exp_x:.4f}" in last_body_g1
        assert f"Y{exp_y:.4f}" in last_body_g1


def test_real_orcaslicer_bambu_and_unspaced_markers() -> None:
    bambu_gcode = (
        "; HEADER_BLOCK_START\n"
        "; generated by OrcaSlicer 2.3.2\n"
        "; HEADER_BLOCK_END\n"
        "; THUMBNAIL_BLOCK_START\n"
        "; thumbnail G20 fake payload\n"
        "; THUMBNAIL_BLOCK_END\n"
        "; EXECUTABLE_BLOCK_START\n"
        "M1002 gcode_claim_action : 2\n"
        "EXCLUDE_OBJECT_DEFINE NAME=Cylinder_G20\n"
        "; FEATURE: Custom\n"
        "G90\n"
        "M83\n"
        "G1 X0 Y256 F12000\n"
        "; CHANGE_LAYER\n"
        "; Z_HEIGHT: 0.2\n"
        "; LAYER_HEIGHT: 0.2\n"
        "G1 Z0.2 F1200\n"
        "; FEATURE: Outer wall\n"
        "G1 X100 Y100 F6000\n"
        "G3 X150 Y150 I0 J50 E1.2\n"
        "; FLUSH_START\n"
        "G1 X0 Y256 F12000\n"
        "; FLUSH_END\n"
        "; FEATURE: Outer wall\n"
        "G1 X160 Y160 E0.4\n"
        "; FEATURE: Custom\n"
        "G1 X0 Y256 F12000\n"
        "; EXECUTABLE_BLOCK_END\n"
        "; CONFIG_BLOCK_START\n"
        "; LAYER_CHANGE\n"
        "; CONFIG_BLOCK_END\n"
    )
    out_txt, stats = _run(bambu_gcode, s_xy=0.01)
    assert stats.arcs_linearized == 1
    assert stats.out_of_bounds is False
    lines = out_txt.splitlines()
    # Hard-stop moves inside start custom block, FLUSH_START..END, and end FEATURE: Custom
    # stay verbatim.
    assert lines.count("G1 X0 Y256 F12000") == 3
    assert "M1002 gcode_claim_action : 2" in lines
    assert "EXCLUDE_OBJECT_DEFINE NAME=Cylinder_G20" in lines
    assert "G3 " not in out_txt

    unspaced_non_bambu = (
        ";EXECUTABLE_BLOCK_START\n"
        ";TYPE:Custom\n"
        "G1 X0 Y256 F12000\n"
        ";LAYER_CHANGE\n"
        ";Z:0.2\n"
        ";TYPE:Outer wall\n"
        "G1 X100 Y200 E1.0\n"
        ";TYPE:Custom\n"
        "G1 X0 Y256 F12000\n"
        ";EXECUTABLE_BLOCK_END\n"
    )
    out_non_bambu, stats2 = _run(unspaced_non_bambu, s_xy=0.01)
    assert stats2.lines_skewed == 1
    assert stats2.out_of_bounds is False
    nb_lines = out_non_bambu.splitlines()
    assert nb_lines.count("G1 X0 Y256 F12000") == 2
    assert "G1 X99.2800 Y200.0000 E1.00000" in nb_lines


@pytest.mark.parametrize(
    "bad_name",
    [
        "printer-a\nM117 INERT_GCODE_MARKER",
        "printer-a\rM117 INERT_GCODE_MARKER",
        "printer-a\x00M117",
        "printer-a\u2028M117",
        "   ",
    ],
)
def test_processor_config_rejects_invalid_profile_name(bad_name: str) -> None:
    with pytest.raises(ValueError, match="Profile name"):
        ProcessorConfig(
            profile_name=bad_name,
            factors=SkewFactors(s_xy=0.001),
            bed_bounds=BedBounds(0.0, 256.0, 0.0, 256.0),
        )


def test_process_stream_sanitizes_header_even_if_config_mutated() -> None:
    cfg = ProcessorConfig(
        profile_name="valid-printer",
        factors=SkewFactors(s_xy=0.001),
        bed_bounds=BedBounds(0.0, 256.0, 0.0, 256.0),
    )
    # Bypass frozen dataclass validation to verify defense-in-depth at the sink.
    object.__setattr__(cfg, "profile_name", 'printer-a\r\nM117 INERT_GCODE_MARKER\u2028"quoted"')
    out = io.StringIO()
    GCodeProcessor(cfg).process_stream(io.StringIO("; LAYER_CHANGE\nG1 X100 Y100 Z0.2\n"), out)

    lines = out.getvalue().splitlines()
    assert lines[0].startswith("; SKEWSHIFT_APPLIED profile=")
    assert "INERT_GCODE_MARKER" in lines[0]
    assert "\r" not in lines[0] and "\n" not in lines[0] and "\u2028" not in lines[0]
    # Line 2 must be the original input line, never an injected uncommented G-code command.
    assert lines[1] == "; LAYER_CHANGE"
    assert not any(line.lstrip().startswith("M117") for line in lines)


@pytest.mark.parametrize(
    "arc_line",
    [
        "G2 X0 Y0 I100000000 J0",
        "G2 X10 Y0 R100000000",
        f"G2 X0 Y0 I1{'0' * 308} J0",
        "G2 X0 Y0 I1000000 J0",
    ],
)
def test_arc_bounds_and_overflow_rejected_with_bounded_output(arc_line: str) -> None:
    gcode = f";LAYER_CHANGE\nG90\nG0 X0 Y0 Z0.2\n{arc_line}\n"
    cfg = ProcessorConfig(
        profile_name="test-printer",
        factors=SkewFactors(s_xy=0.001),
        bed_bounds=BedBounds(0.0, 256.0, 0.0, 256.0),
        out_of_bounds_policy="error",
    )
    out = io.StringIO()
    with pytest.raises(GCodeProcessingError, match="Line 4:"):
        GCodeProcessor(cfg).process_stream(io.StringIO(gcode), out)
    # Output must remain bounded (header + preamble/setup lines only, no amplification).
    assert len(out.getvalue().splitlines()) <= 10


def test_out_of_bounds_error_policy_fails_fast_during_arc_emission() -> None:
    # A valid 100 mm radius full circle starting at (250, 128) sweeps outside [0, 256]
    # almost immediately. Under policy='error', it must abort before emitting all segments
    # or any trailing G-code lines.
    gcode = (
        "; LAYER_CHANGE\n"
        "G90\n"
        "G1 X250 Y128 Z0.2\n"
        "G3 X250 Y128 I100 J0\n"
        "G1 X128 Y128 ; trailing move must not be emitted\n"
    )
    cfg_err = ProcessorConfig(
        profile_name="test-printer",
        factors=SkewFactors(s_xy=0.001),
        bed_bounds=BedBounds(0.0, 256.0, 0.0, 256.0),
        out_of_bounds_policy="error",
    )
    out_err = io.StringIO()
    with pytest.raises(GCodeProcessingError, match="bed bounds"):
        GCodeProcessor(cfg_err).process_stream(io.StringIO(gcode), out_err)
    emitted_err = out_err.getvalue()
    assert "trailing move must not be emitted" not in emitted_err
    # Full circle with R=100, tol=0.01 would have ~223 segments; fail-fast aborts well before EOF.
    assert len(emitted_err.splitlines()) < 100

    # Under policy='log', the same bounded arc completes and marks out_of_bounds=True.
    out_log, stats_log = _run(gcode, s_xy=0.001, policy="log")
    assert stats_log.out_of_bounds is True
    assert stats_log.arcs_linearized == 1
    assert "trailing move must not be emitted" in out_log


def test_cancellation_polled_during_large_arc_emission() -> None:
    # Full circle with R=500 mm, tol=0.01 mm requires ~497 segments (> _ARC_CANCEL_POLL_INTERVAL).
    gcode = "; LAYER_CHANGE\nG90\nG1 X500 Y0 Z0.2\nG3 X500 Y0 I-500 J0\n"
    cfg = ProcessorConfig(
        profile_name="test-printer",
        factors=SkewFactors(s_xy=0.001),
        bed_bounds=BedBounds(-1000.0, 1000.0, -1000.0, 1000.0),
        out_of_bounds_policy="error",
    )
    checks = 0

    def cancel_immediately() -> bool:
        nonlocal checks
        checks += 1
        return True

    out = io.StringIO()
    with pytest.raises(ProcessingCancelledError):
        GCodeProcessor(cfg).process_stream(io.StringIO(gcode), out, cancel_check=cancel_immediately)
    assert checks == 1
    assert len(out.getvalue().splitlines()) < 300


def test_fixed_point_z_and_f_formatting_avoids_scientific_notation_and_truncation() -> None:
    gcode = (
        "; LAYER_CHANGE\n"
        "G90\n"
        "G1 X100 Y100 Z100.0125 F1000000\n"
        "G1 X105 Y100 Z250.0005\n"
        "G91\n"
        "G1 X1 Y0 Z0.00005\n"
        "G90\n"
        "G2 X116 Y100 I5 J0 F1000000\n"
    )
    out_txt, stats = _run(gcode, s_xy=0.01, s_xz=0.0, s_yz=0.0)
    assert stats.arcs_linearized == 1
    assert "Z100.0125" in out_txt
    assert "Z250.0005" in out_txt
    assert "Z0.00005" in out_txt
    assert "F1000000" in out_txt
    for line in out_txt.splitlines():
        code = line.split(";", 1)[0]
        assert not re.search(r"[ZF][+-]?\d+(?:\.\d+)?[eE][+-]?\d+", code), (
            f"Unexpected scientific notation in G-code line: {line}"
        )


def test_m486_and_sd_commands_do_not_corrupt_modal_state_or_trigger_g20() -> None:
    gcode = (
        "; LAYER_CHANGE\n"
        "G90\n"
        "G1 X100 Y100 Z0.2\n"
        "M486 Apart_g91\n"
        "M486 ABracket_G20\n"
        "M23 /g20/part_m82.gcode\n"
        "G1 X120 Y100\n"
    )
    out_txt, _ = _run(gcode, s_xy=0.01)
    lines = out_txt.splitlines()
    # Pivot is (128, 128); at X=120, Y=100, s_xy=0.01 -> X' = 120 - (100 - 128) * 0.01 = 120.2800
    assert "G1 X120.2800 Y100.0000" in lines


def test_partial_g28_preserves_unhomed_axes() -> None:
    gcode_x = "; LAYER_CHANGE\nG90\nG1 X100 Y150 Z0.2\nG28 X\nG1 X120\n"
    out_x, _ = _run(gcode_x, s_xy=0.01)
    # Y=150 preserved -> X' = 120 - (150 - 128) * 0.01 = 119.7800
    assert "G1 X119.7800 Y150.0000" in out_x.splitlines()

    gcode_z = "; LAYER_CHANGE\nG90\nG1 X100 Y150 Z0.2\nG28 Z\nG1 X120\n"
    out_z, _ = _run(gcode_z, s_xy=0.01)
    assert "G1 X119.7800 Y150.0000" in out_z.splitlines()


def test_paused_region_e_only_and_g91_moves_preserve_physical_cursor() -> None:
    gcode_e_then_g91 = (
        "; LAYER_CHANGE\n"
        "G90\n"
        "G1 X100 Y100 Z50.0\n"
        "; SKEW_DISABLE\n"
        "G1 E-0.8 F1800\n"
        "; SKEW_ENABLE\n"
        "G91\n"
        "G1 X10 Y0\n"
    )
    out_txt, _ = _run(gcode_e_then_g91, s_xy=0.0, s_xz=0.02, s_yz=0.0)
    # Physical X stayed at 99.0000 during E-only retract; +10 mm relative move must emit X10.0000.
    assert "G1 X10.0000 Y0.0000" in out_txt.splitlines()

    gcode_e_then_z = (
        "; LAYER_CHANGE\n"
        "G90\n"
        "G1 X100 Y100 Z50.0\n"
        "; SKEW_DISABLE\n"
        "G1 E-0.8 F1800\n"
        "; SKEW_ENABLE\n"
        "G1 Z60.0\n"
    )
    out_z, _ = _run(gcode_e_then_z, s_xy=0.0, s_xz=0.02, s_yz=0.0)
    assert "G1 X98.8000 Y100.0000 Z60" in out_z.splitlines()

    gcode_paused_g91 = (
        "; LAYER_CHANGE\n"
        "G90\n"
        "G1 X100 Y100 Z50.0\n"
        "; SKEW_DISABLE\n"
        "G91\n"
        "G1 X10 Y0\n"
        "; SKEW_ENABLE\n"
        "G1 X5 Y0\n"
    )
    out_paused_g91, _ = _run(gcode_paused_g91, s_xy=0.0, s_xz=0.02, s_yz=0.0)
    assert "G1 X5.0000 Y0.0000" in out_paused_g91.splitlines()


def test_g2_g3_p_k_mid_body_g92_and_extra_linear_tokens() -> None:
    with pytest.raises(GCodeProcessingError, match=r"P"):
        _run("; LAYER_CHANGE\nG90\nG1 X100 Y100 Z0.2\nG2 X150 Y100 I25 J0 P2\n")

    with pytest.raises(GCodeProcessingError, match=r"K"):
        _run("; LAYER_CHANGE\nG90\nG1 X100 Y100 Z0.2\nG2 X150 Y100 I25 J0 K1\n")

    # Paused-body G92 X/Y must still be rejected.
    with pytest.raises(GCodeProcessingError, match=r"G92 X/Y"):
        _run("; LAYER_CHANGE\nG90\nG1 X100 Y100 Z0.2\n; SKEW_DISABLE\nG92 X0 Y0\n")

    # Mid-body G92 Z with non-zero XZ/YZ skew must be rejected.
    with pytest.raises(GCodeProcessingError, match=r"G92 Z"):
        _run("; LAYER_CHANGE\nG90\nG1 X100 Y100 Z0.2\nG92 Z0.0\n", s_xy=0.0, s_xz=0.01)

    # Extra linear parameter tokens (e.g., laser/tool S1) are preserved on rewrite.
    out_extra, _ = _run("; LAYER_CHANGE\nG90\nG1 X100 Y100 Z0.2 S1\n", s_xy=0.01)
    assert "G1 X100.2800 Y100.0000 Z0.2 S1" in out_extra.splitlines()

    # Extra linear parameter tokens are also preserved in G91 relative mode.
    out_extra_g91, _ = _run(
        "; LAYER_CHANGE\nG90\nG1 X100 Y100 Z0.2\nG91\nG1 X10 Y0 S1\n",
        s_xy=0.01,
    )
    assert "G1 X10.0000 Y0.0000 S1" in out_extra_g91.splitlines()

    # Paused helical arcs in both G90 and G91 pass through verbatim and track emitted axes.
    paused_arcs_gcode = (
        "; LAYER_CHANGE\n"
        "G90\n"
        "G1 X100 Y100 Z50.0\n"
        "; SKEW_DISABLE\n"
        "G2 X120 Y120 Z51.0 I10 J10 E0.5\n"
        "G91\n"
        "G2 X10 Y10 Z1.0 I5 J5 E0.2\n"
        "; SKEW_ENABLE\n"
        "G1 X5 Y0\n"
    )
    out_paused_arcs, _ = _run(paused_arcs_gcode, s_xy=0.0, s_xz=0.02, s_yz=0.0)
    assert "G2 X120 Y120 Z51.0 I10 J10 E0.5" in out_paused_arcs.splitlines()
    assert "G2 X10 Y10 Z1.0 I5 J5 E0.2" in out_paused_arcs.splitlines()
    # After paused G90 arc to (120,120,51) and G91 arc by (10,10,1) -> logical (130,130,52),
    # emitted_x=130.0; next G91 X5 -> x_comp=135 - 52*0.02 = 133.96 -> dx=3.9600.
    assert "G1 X3.9600 Y0.0000" in out_paused_arcs.splitlines()

    # Preamble G92 X/Y/Z initializes logical and emitted cursors; mid-body G92 Z works
    # when XZ/YZ skew are both zero.
    out_g92, _ = _run(
        "G92 X10 Y20 Z0.5\n; LAYER_CHANGE\nG91\nG1 X5 Y5\nG92 Z0.5\n",
        s_xy=0.01,
        s_xz=0.0,
        s_yz=0.0,
    )
    assert "G92 X10 Y20 Z0.5" in out_g92.splitlines()
    # Pivot (128,128): (10,20)+(5,5)->(15,25); x_comp=15-(25-128)*0.01=16.03 -> dx=6.0300
    assert "G1 X6.0300 Y5.0000" in out_g92.splitlines()


def test_utf8_bom_stripped_and_applied_marker_anchored() -> None:
    with pytest.raises(GCodeProcessingError, match="G20"):
        _run("\ufeffG20\n; LAYER_CHANGE\nG1 X100 Y100 Z0.2\n")

    with pytest.raises(GCodeProcessingError, match="SET_SKEW"):
        _run("\ufeffSET_SKEW XY=141.5,141.3,100\n; LAYER_CHANGE\nG1 X100 Y100 Z0.2\n")

    out_txt, stats = _run("\ufeff; LAYER_CHANGE\nG1 X100 Y100 Z0.2\n", s_xy=0.01)
    assert stats.lines_skewed == 1
    assert "\ufeff" not in out_txt

    assert has_applied_marker(b"; note: checks for ; SKEWSHIFT_APPLIED\n") is False
    assert has_applied_marker(b'\xef\xbb\xbf; SKEWSHIFT_APPLIED profile="x"\n') is True


def test_gcode_lexer_helpers_cover_eol_markers_and_formatting() -> None:
    assert split_line("G1 X1 ; note\r\n") == ("G1 X1 ", "; note", "\r\n")
    assert split_line("G1 X1\n") == ("G1 X1", "", "\n")
    assert split_line("G1 X1 ; note") == ("G1 X1 ", "; note", "")
    assert split_line("G1 X1") == ("G1 X1", "", "")

    assert strip_lexical_wrappers("N10 G1 (fast) X10*42") == "G1   X10"
    assert parse_tokens("G1x10.5 y-2") == [("G", "1"), ("X", "10.5"), ("Y", "-2")]
    assert parse_gm_opcode("G01") is not None
    assert parse_gm_opcode("T0") is None
    assert parse_m_opcode("M620.1") is not None
    assert parse_m_opcode("M620foo") is None
    assert extract_g28_axes("G28 X Z") == {"X", "Z"}
    assert extract_g28_axes("G28") == set()

    assert detect_firmware_skew("") is None
    assert detect_firmware_skew("SET_SKEW XY=141.5,141.3,100") == "SET_SKEW"
    assert detect_firmware_skew("SET_SKEW CLEAR=1") is None
    assert detect_firmware_skew("SKEW_PROFILE LOAD=default") == "SKEW_PROFILE"
    assert detect_firmware_skew("M852 I0.001") == "M852"
    assert detect_firmware_skew("G1 X0 Y0") is None

    assert sanitize_header_profile_name('lab\n"a"') == "lab 'a'"
    assert extract_role_name("TYPE:INNER WALL") == "INNER WALL"
    assert extract_role_name("FEATURE: OUTER WALL") == "OUTER WALL"
    assert extract_role_name("LAYER_CHANGE") is None

    assert fmt_xyz(-0.00001) == "0.0000"
    assert fmt_e(-0.000001) == "0.00000"
    assert fmt_fixed(-0.0000001) == "0"
    assert fmt_fixed(12.345000) == "12.345"


def test_relative_helical_arc_formats_dx_dy_and_z_steps() -> None:
    gcode = "; LAYER_CHANGE\nG90\nM83\nG1 X100 Y100 Z0.2\nG91\nG2 X10 Y0 Z0.4 I5 J0 E0.5 F1200\n"
    out_txt, stats = _run(gcode, s_xy=0.01, s_xz=0.0, s_yz=0.0)
    assert stats.arcs_linearized == 1  # type: ignore[attr-defined]
    arc_lines = [line for line in out_txt.splitlines() if line.startswith("G1 X") and " E" in line]
    assert len(arc_lines) >= 2
    assert all(" Z" in line for line in arc_lines)
    assert arc_lines[0].endswith("F1200")
