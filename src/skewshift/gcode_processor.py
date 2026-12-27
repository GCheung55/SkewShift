"""Streaming G-code state machine and skew post-processor for SkewShift."""

from __future__ import annotations

import argparse
import contextlib
import math
import os
import re
import stat
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, TextIO, cast

from skewshift import __version__
from skewshift.arc_engine import iter_linearized_arc
from skewshift.math_skew import SkewFactors, compensate_point, validate_skew_factors
from skewshift.profile_store import ProfileStoreError, validate_profile_name

_TOKEN_RE = re.compile(r"(?<![A-Za-z_])([A-Za-z])\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))")
_GM_OPCODE_RE = re.compile(r"^([GM])0*(\d+)", re.IGNORECASE)
_M_OPCODE_RE = re.compile(r"^M0*(\d+(?:\.\d+)?)(?![A-Za-z0-9_.])", re.IGNORECASE)
_G28_AXIS_RE = re.compile(r"(?<![A-Za-z_])([XYZ])(?![A-Za-z_])", re.IGNORECASE)
_G28_PREFIX_RE = re.compile(r"^G0*28(?![\d.])", re.IGNORECASE)
_PAREN_COMMENT_RE = re.compile(r"\([^)]*\)")
_LEADING_N_RE = re.compile(r"^\s*N\d+\s*", re.IGNORECASE)
_CHECKSUM_RE = re.compile(r"\*\d+\s*$")
_SET_SKEW_RE = re.compile(r"^SET_SKEW(?:\s|$)")
_SET_SKEW_CLEAR_RE = re.compile(r"\bCLEAR\s*=\s*1\b")
_SKEW_PROFILE_RE = re.compile(r"^SKEW_PROFILE(?:\s|$)")
_M852_RE = re.compile(r"\bM0*852(?:\s|$)")
_HEADER_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f\u0085\u2028\u2029]+")

_SYNTH_EPS = 1e-4
_CANCEL_POLL_INTERVAL = 50_000
_ARC_CANCEL_POLL_INTERVAL = 256
APPLIED_MARKER_RE: re.Pattern[bytes] = re.compile(
    rb"^(?:\xef\xbb\xbf)?; SKEWSHIFT_APPLIED\b", re.MULTILINE
)


def has_applied_marker(head: bytes) -> bool:
    """Return True when `head` contains a line-start `; SKEWSHIFT_APPLIED` marker."""
    return APPLIED_MARKER_RE.search(head) is not None


class GCodeProcessingError(Exception):
    """Raised when G-code violates SkewShift invariants or guardrails."""


class ProcessingCancelledError(GCodeProcessingError):
    """Raised when slicing cancellation is requested mid-stream."""


@dataclass(frozen=True)
class BedBounds:
    """Axis-aligned build-plate bounds derived from printable_area."""

    min_x: float
    max_x: float
    min_y: float
    max_y: float

    def __post_init__(self) -> None:
        if self.min_x >= self.max_x or self.min_y >= self.max_y:
            raise ValueError(f"Invalid bed bounds: {self}")

    @property
    def center_xy(self) -> tuple[float, float]:
        return (0.5 * (self.min_x + self.max_x), 0.5 * (self.min_y + self.max_y))

    def contains(self, x: float, y: float, eps: float = 1e-4) -> bool:
        return (
            self.min_x - eps <= x <= self.max_x + eps and self.min_y - eps <= y <= self.max_y + eps
        )


@dataclass(frozen=True)
class ProcessorConfig:
    """Configuration for a single streaming G-code compensation pass."""

    profile_name: str
    factors: SkewFactors
    bed_bounds: BedBounds
    arc_tolerance_mm: float = 0.01
    arc_min_segment_mm: float = 0.05
    out_of_bounds_policy: Literal["error", "log"] = "error"
    allow_firmware_skew_coexistence: bool = False

    def __post_init__(self) -> None:
        try:
            clean_name = validate_profile_name(self.profile_name)
        except ProfileStoreError as exc:
            raise ValueError(str(exc)) from exc
        object.__setattr__(self, "profile_name", clean_name)


def _sanitize_header_profile_name(profile_name: str) -> str:
    """Guarantee a single-line, quote-safe profile label for the line-1 header comment."""
    return _HEADER_CONTROL_RE.sub(" ", profile_name).replace('"', "'").strip()


@dataclass(frozen=True)
class SliceStats:
    """Summary statistics collected during a streaming G-code pass."""

    lines_total: int
    lines_skewed: int
    arcs_linearized: int
    segments_emitted: int
    min_x_emitted: float | None
    max_x_emitted: float | None
    min_y_emitted: float | None
    max_y_emitted: float | None
    out_of_bounds: bool
    firmware_skew_detected: str | None


@dataclass
class _State:
    abs_xyz: bool = True
    abs_e: bool = True
    plane: str = "G17"
    x: float | None = None
    y: float | None = None
    z: float | None = None
    e: float = 0.0
    emitted_x: float | None = None
    emitted_y: float | None = None
    emitted_z: float | None = None
    emitted_was_skewed: bool = False
    region: Literal["PREAMBLE", "BODY", "EPILOGUE"] = "PREAMBLE"
    saw_exec_block_start: bool = False
    in_toolchange: bool = False
    toolchange_mode: Literal["none", "cp", "m620"] = "none"
    in_custom_block: bool = False
    in_flush_block: bool = False
    in_nozzle_change: bool = False
    manual_disable: bool = False
    in_metadata_block: bool = False
    body_entered: bool = False
    firmware_skew_detected: str | None = None
    lines_total: int = 0
    lines_skewed: int = 0
    arcs_linearized: int = 0
    segments_emitted: int = 0
    min_x_emitted: float | None = None
    max_x_emitted: float | None = None
    min_y_emitted: float | None = None
    max_y_emitted: float | None = None
    out_of_bounds: bool = False

    def is_skew_active(self) -> bool:
        return (
            self.region == "BODY"
            and not self.in_toolchange
            and not self.in_custom_block
            and not self.in_flush_block
            and not self.in_nozzle_change
            and not self.manual_disable
        )


def _split_line(raw_line: str) -> tuple[str, str, str]:
    """Return `(code_without_comments, trailing_semicolon_comment, line_ending)`."""
    if raw_line.endswith("\r\n"):
        body, eol = raw_line[:-2], "\r\n"
    elif raw_line.endswith("\n"):
        body, eol = raw_line[:-1], "\n"
    else:
        body, eol = raw_line, ""

    semi_idx = body.find(";")
    if semi_idx >= 0:
        code_part = body[:semi_idx]
        comment_part = body[semi_idx:]
    else:
        code_part = body
        comment_part = ""
    return code_part, comment_part, eol


def _strip_lexical_wrappers(code_part: str) -> str:
    cleaned = _PAREN_COMMENT_RE.sub(" ", code_part)
    cleaned = _LEADING_N_RE.sub("", cleaned)
    cleaned = _CHECKSUM_RE.sub("", cleaned)
    return cleaned.strip()


def _parse_tokens(code_clean: str) -> list[tuple[str, str]]:
    return [(m.group(1).upper(), m.group(2)) for m in _TOKEN_RE.finditer(code_clean)]


def _detect_firmware_skew(code_clean: str) -> str | None:
    upper = code_clean.upper()
    if not upper:
        return None
    if _SET_SKEW_RE.match(upper):
        if _SET_SKEW_CLEAR_RE.search(upper):
            return None
        return "SET_SKEW"
    if _SKEW_PROFILE_RE.match(upper):
        return "SKEW_PROFILE"
    if _M852_RE.search(upper):
        return "M852"
    return None


def _fmt_xyz(val: float) -> str:
    rounded = round(val, 4)
    if rounded == 0.0:
        rounded = 0.0
    return f"{rounded:.4f}"


def _fmt_e(val: float) -> str:
    rounded = round(val, 5)
    if rounded == 0.0:
        rounded = 0.0
    return f"{rounded:.5f}"


def _fmt_fixed(val: float, decimals: int = 6) -> str:
    rounded = round(val, decimals)
    if rounded == 0.0:
        rounded = 0.0
    text = f"{rounded:.{decimals}f}".rstrip("0").rstrip(".")
    return text if text and text != "-0" else "0"


class GCodeProcessor:
    """Streaming single-pass G-code skew compensator."""

    def __init__(self, config: ProcessorConfig) -> None:
        try:
            validate_skew_factors(config.factors)
        except ValueError as exc:
            raise GCodeProcessingError(str(exc)) from exc
        if config.out_of_bounds_policy not in ("error", "log"):
            raise GCodeProcessingError(
                f"Invalid out_of_bounds_policy: {config.out_of_bounds_policy!r}"
            )
        if config.arc_tolerance_mm <= 0.0 or config.arc_min_segment_mm <= 0.0:
            raise GCodeProcessingError("Arc tolerance and min segment must be > 0")
        self.config = config
        self._pivot = config.bed_bounds.center_xy

    def _record_emitted_xy(self, st: _State, x_phys: float, y_phys: float) -> None:
        if not (math.isfinite(x_phys) and math.isfinite(y_phys)):
            raise GCodeProcessingError(
                f"Non-finite compensated coordinates: X={x_phys}, Y={y_phys}"
            )
        if st.min_x_emitted is None or x_phys < st.min_x_emitted:
            st.min_x_emitted = x_phys
        if st.max_x_emitted is None or x_phys > st.max_x_emitted:
            st.max_x_emitted = x_phys
        if st.min_y_emitted is None or y_phys < st.min_y_emitted:
            st.min_y_emitted = y_phys
        if st.max_y_emitted is None or y_phys > st.max_y_emitted:
            st.max_y_emitted = y_phys
        if not self.config.bed_bounds.contains(x_phys, y_phys):
            st.out_of_bounds = True
            if self.config.out_of_bounds_policy == "error":
                raise GCodeProcessingError(
                    f"Skewed coordinates exceed bed bounds {self.config.bed_bounds}: "
                    f"X=[{st.min_x_emitted}, {st.max_x_emitted}], "
                    f"Y=[{st.min_y_emitted}, {st.max_y_emitted}]"
                )

    @staticmethod
    def _extract_role_name(tag_upper: str) -> str | None:
        if tag_upper.startswith("TYPE:"):
            return tag_upper[5:].strip()
        if tag_upper.startswith("FEATURE:"):
            return tag_upper[8:].strip()
        return None

    def _handle_comment_markers(self, st: _State, comment_part: str) -> None:
        marker = comment_part.strip()
        if not marker.startswith(";"):
            return
        tag = marker[1:].strip()
        if not tag:
            return
        upper = tag.upper()

        if (
            upper.startswith("HEADER_BLOCK_START")
            or upper.startswith("CONFIG_BLOCK_START")
            or upper.startswith("THUMBNAIL_BLOCK_START")
        ):
            st.in_metadata_block = True
            return
        if (
            upper.startswith("HEADER_BLOCK_END")
            or upper.startswith("CONFIG_BLOCK_END")
            or upper.startswith("THUMBNAIL_BLOCK_END")
        ):
            st.in_metadata_block = False
            return
        if st.in_metadata_block:
            return

        if upper.startswith("SKEW_DISABLE"):
            st.manual_disable = True
            return
        if upper.startswith("SKEW_ENABLE"):
            st.manual_disable = False
            return

        role_name = self._extract_role_name(upper)

        if st.region == "PREAMBLE":
            if upper.startswith("EXECUTABLE_BLOCK_START"):
                st.saw_exec_block_start = True
                return
            if upper.startswith("LAYER_CHANGE") or upper.startswith("CHANGE_LAYER"):
                st.region = "BODY"
                st.body_entered = True
                st.in_custom_block = False
                return
            if role_name and role_name != "CUSTOM":
                st.region = "BODY"
                st.body_entered = True
                st.in_custom_block = False
                return

        if st.region == "BODY":
            if (
                upper.startswith("EXECUTABLE_BLOCK_END")
                or upper.startswith("MACHINE_END_GCODE")
                or upper.startswith("END_GCODE")
            ):
                st.region = "EPILOGUE"
                st.in_toolchange = False
                st.toolchange_mode = "none"
                st.in_custom_block = False
                st.in_flush_block = False
                st.in_nozzle_change = False
                return
            if upper.startswith("CP TOOLCHANGE START"):
                st.in_toolchange = True
                st.toolchange_mode = "cp"
                return
            if upper.startswith("CP TOOLCHANGE END") and st.toolchange_mode == "cp":
                st.in_toolchange = False
                st.toolchange_mode = "none"
                return
            if upper.startswith("FLUSH_START") or upper.startswith("VFLUSH_START"):
                st.in_flush_block = True
                return
            if upper.startswith("FLUSH_END") or upper.startswith("VFLUSH_END"):
                st.in_flush_block = False
                return
            if upper.startswith("NOZZLE_CHANGE_START"):
                st.in_nozzle_change = True
                return
            if upper.startswith("NOZZLE_CHANGE_END"):
                st.in_nozzle_change = False
                return
            if upper.startswith("LAYER_CHANGE") or upper.startswith("CHANGE_LAYER"):
                st.in_custom_block = False
                return
            if role_name is not None:
                if role_name == "CUSTOM":
                    st.in_custom_block = True
                elif role_name:
                    st.in_custom_block = False
                return

    def _emit_line(self, out_stream: TextIO, text: str, comment_part: str, eol: str) -> None:
        if comment_part:
            sep = " " if text and not text.endswith(" ") else ""
            out_stream.write(f"{text}{sep}{comment_part}{eol}")
        else:
            out_stream.write(f"{text}{eol}")

    def _handle_linear_move(
        self,
        st: _State,
        raw_line: str,
        cmd: str,
        params: dict[str, float],
        extra_tokens: list[tuple[str, str]],
        comment_part: str,
        eol: str,
        out_stream: TextIO,
    ) -> None:
        has_x = "X" in params
        has_y = "Y" in params
        has_z = "Z" in params
        has_e = "E" in params

        if has_x:
            st.x = params["X"] if st.abs_xyz else (st.x + params["X"] if st.x is not None else None)
        if has_y:
            st.y = params["Y"] if st.abs_xyz else (st.y + params["Y"] if st.y is not None else None)
        if has_z:
            st.z = params["Z"] if st.abs_xyz else (st.z + params["Z"] if st.z is not None else None)
        if has_e:
            st.e = params["E"] if st.abs_e else st.e + params["E"]

        if not st.is_skew_active() or st.x is None or st.y is None:
            out_stream.write(raw_line)
            if st.abs_xyz:
                if has_x:
                    st.emitted_x = params["X"]
                if has_y:
                    st.emitted_y = params["Y"]
                if has_z:
                    st.emitted_z = params["Z"]
            else:
                if has_x and st.emitted_x is not None:
                    st.emitted_x += params["X"]
                if has_y and st.emitted_y is not None:
                    st.emitted_y += params["Y"]
                if has_z and st.emitted_z is not None:
                    st.emitted_z += params["Z"]
            if has_x or has_y:
                st.emitted_was_skewed = False
            return

        z_eff = st.z if st.z is not None else 0.0
        x_target, y_target, _ = compensate_point(
            st.x, st.y, z_eff, self._pivot, self.config.factors
        )

        if st.abs_xyz:
            need_xy = has_x or has_y
            if (
                not need_xy
                and has_z
                and st.emitted_was_skewed
                and st.emitted_x is not None
                and st.emitted_y is not None
                and (
                    abs(x_target - st.emitted_x) > _SYNTH_EPS
                    or abs(y_target - st.emitted_y) > _SYNTH_EPS
                )
            ):
                need_xy = True

            if not need_xy:
                out_stream.write(raw_line)
                st.emitted_z = st.z
                return

            x_str = _fmt_xyz(x_target)
            y_str = _fmt_xyz(y_target)
            x_emit = float(x_str)
            y_emit = float(y_str)
            parts = [cmd, f"X{x_str}", f"Y{y_str}"]
            if has_z:
                parts.append(f"Z{_fmt_fixed(params['Z'])}")
            if has_e:
                parts.append(f"E{_fmt_e(params['E'])}")
            if "F" in params:
                parts.append(f"F{_fmt_fixed(params['F'])}")
            for letter, num_str in extra_tokens:
                parts.append(f"{letter}{num_str}")

            self._record_emitted_xy(st, x_emit, y_emit)
            self._emit_line(out_stream, " ".join(parts), comment_part, eol)
            st.emitted_x = x_emit
            st.emitted_y = y_emit
            st.emitted_z = st.z
            st.emitted_was_skewed = True
            st.lines_skewed += 1
            return

        # Relative mode (G91)
        if st.emitted_x is None or st.emitted_y is None:
            out_stream.write(raw_line)
            st.emitted_z = st.z
            st.emitted_was_skewed = False
            return

        dx_target = x_target - st.emitted_x
        dy_target = y_target - st.emitted_y
        need_xy = (
            has_x
            or has_y
            or (
                has_z
                and st.emitted_was_skewed
                and (abs(dx_target) > _SYNTH_EPS or abs(dy_target) > _SYNTH_EPS)
            )
        )
        if not need_xy:
            out_stream.write(raw_line)
            st.emitted_z = st.z
            return

        dx_str = _fmt_xyz(dx_target)
        dy_str = _fmt_xyz(dy_target)
        dx_emit = float(dx_str)
        dy_emit = float(dy_str)
        parts = [cmd, f"X{dx_str}", f"Y{dy_str}"]
        if has_z:
            parts.append(f"Z{_fmt_fixed(params['Z'])}")
        if has_e:
            parts.append(f"E{_fmt_e(params['E'])}")
        if "F" in params:
            parts.append(f"F{_fmt_fixed(params['F'])}")
        for letter, num_str in extra_tokens:
            parts.append(f"{letter}{num_str}")

        new_emitted_x = st.emitted_x + dx_emit
        new_emitted_y = st.emitted_y + dy_emit
        self._record_emitted_xy(st, new_emitted_x, new_emitted_y)
        self._emit_line(out_stream, " ".join(parts), comment_part, eol)
        st.emitted_x = new_emitted_x
        st.emitted_y = new_emitted_y
        st.emitted_z = st.z
        st.emitted_was_skewed = True
        st.lines_skewed += 1

    def _handle_arc_move(
        self,
        st: _State,
        raw_line: str,
        clockwise: bool,
        params: dict[str, float],
        comment_part: str,
        eol: str,
        line_no: int,
        out_stream: TextIO,
        cancel_check: Callable[[], bool] | None = None,
    ) -> None:
        if st.plane != "G17":
            raise GCodeProcessingError(
                f"Unsupported arc plane {st.plane} on line {line_no}; only G17 is supported in v1"
            )

        has_e = "E" in params
        e_start = st.e
        e_delta = (params["E"] - e_start if st.abs_e else params["E"]) if has_e else 0.0

        if st.x is None or st.y is None:
            if "X" in params and st.abs_xyz:
                st.x = params["X"]
            if "Y" in params and st.abs_xyz:
                st.y = params["Y"]
            if "Z" in params and st.abs_xyz:
                st.z = params["Z"]
            if has_e:
                st.e = params["E"] if st.abs_e else st.e + params["E"]
            st.emitted_x = st.x
            st.emitted_y = st.y
            st.emitted_z = st.z
            st.emitted_was_skewed = False
            out_stream.write(raw_line)
            return

        x0, y0 = st.x, st.y
        z0 = st.z if st.z is not None else 0.0
        if st.abs_xyz:
            x1 = params.get("X", x0)
            y1 = params.get("Y", y0)
            z1 = params.get("Z", z0)
        else:
            x1 = x0 + params.get("X", 0.0)
            y1 = y0 + params.get("Y", 0.0)
            z1 = z0 + params.get("Z", 0.0)

        if not st.is_skew_active():
            st.x, st.y = x1, y1
            if "Z" in params or st.z is not None:
                st.z = z1
            if has_e:
                st.e = params["E"] if st.abs_e else st.e + params["E"]
            if st.abs_xyz:
                if "X" in params:
                    st.emitted_x = params["X"]
                if "Y" in params:
                    st.emitted_y = params["Y"]
                if "Z" in params:
                    st.emitted_z = params["Z"]
            else:
                if "X" in params and st.emitted_x is not None:
                    st.emitted_x += params["X"]
                if "Y" in params and st.emitted_y is not None:
                    st.emitted_y += params["Y"]
                if "Z" in params and st.emitted_z is not None:
                    st.emitted_z += params["Z"]
            if "X" in params or "Y" in params:
                st.emitted_was_skewed = False
            out_stream.write(raw_line)
            return

        if not st.abs_xyz and (st.emitted_x is None or st.emitted_y is None):
            raise GCodeProcessingError(
                f"Relative arc on line {line_no} with uninitialized emitted position"
            )

        center_ij: tuple[float, float] | None = None
        radius_r: float | None = None
        if "R" in params:
            radius_r = params["R"]
        elif "I" in params or "J" in params:
            center_ij = (params.get("I", 0.0), params.get("J", 0.0))
        else:
            raise GCodeProcessingError(
                f"Arc command on line {line_no} missing I/J and R parameters"
            )

        try:
            vertices = iter_linearized_arc(
                start_xyz=(x0, y0, z0),
                end_xyz=(x1, y1, z1),
                center_ij=center_ij,
                radius_r=radius_r,
                clockwise=clockwise,
                e_delta=e_delta,
                tolerance_mm=self.config.arc_tolerance_mm,
                min_segment_mm=self.config.arc_min_segment_mm,
            )
        except (ValueError, OverflowError) as exc:
            raise GCodeProcessingError(f"Line {line_no}: {exc}") from exc

        has_z_change = "Z" in params and abs(z1 - z0) > 1e-9
        f_val = params.get("F")
        prev_cum_e = 0.0
        prev_z = z0
        segments_in_arc = 0

        try:
            for idx, (vx, vy, vz, cum_e) in enumerate(vertices):
                if (
                    cancel_check is not None
                    and idx > 0
                    and (idx % _ARC_CANCEL_POLL_INTERVAL == 0)
                    and cancel_check()
                ):
                    raise ProcessingCancelledError("Slicing cancelled during skew pass")

                x_comp, y_comp, _ = compensate_point(vx, vy, vz, self._pivot, self.config.factors)
                parts = ["G1"]
                if st.abs_xyz:
                    x_str = _fmt_xyz(x_comp)
                    y_str = _fmt_xyz(y_comp)
                    x_emit = float(x_str)
                    y_emit = float(y_str)
                    parts.extend([f"X{x_str}", f"Y{y_str}"])
                    self._record_emitted_xy(st, x_emit, y_emit)
                    st.emitted_x = x_emit
                    st.emitted_y = y_emit
                else:
                    assert st.emitted_x is not None and st.emitted_y is not None
                    dx_str = _fmt_xyz(x_comp - st.emitted_x)
                    dy_str = _fmt_xyz(y_comp - st.emitted_y)
                    new_emitted_x = st.emitted_x + float(dx_str)
                    new_emitted_y = st.emitted_y + float(dy_str)
                    self._record_emitted_xy(st, new_emitted_x, new_emitted_y)
                    st.emitted_x = new_emitted_x
                    st.emitted_y = new_emitted_y
                    parts.extend([f"X{dx_str}", f"Y{dy_str}"])

                if has_z_change:
                    z_out = vz if st.abs_xyz else (vz - prev_z)
                    parts.append(f"Z{_fmt_xyz(z_out)}")
                    prev_z = vz

                if has_e:
                    if st.abs_e:
                        parts.append(f"E{_fmt_e(e_start + cum_e)}")
                    else:
                        e_step = round(cum_e, 5) - round(prev_cum_e, 5)
                        parts.append(f"E{_fmt_e(e_step)}")
                    prev_cum_e = cum_e

                if idx == 0 and f_val is not None:
                    parts.append(f"F{_fmt_fixed(f_val)}")

                line_comment = comment_part if idx == 0 else ""
                self._emit_line(out_stream, " ".join(parts), line_comment, eol or "\n")
                segments_in_arc += 1
        except (ValueError, OverflowError) as exc:
            raise GCodeProcessingError(f"Line {line_no}: {exc}") from exc

        st.x, st.y = x1, y1
        if "Z" in params or st.z is not None:
            st.z = z1
            st.emitted_z = z1
        if has_e:
            st.e = e_start + e_delta
        st.arcs_linearized += 1
        st.segments_emitted += segments_in_arc
        st.lines_skewed += 1
        st.emitted_was_skewed = True

    def _process_command_line(
        self,
        st: _State,
        raw_line: str,
        code_clean: str,
        comment_part: str,
        eol: str,
        line_no: int,
        out_stream: TextIO,
        cancel_check: Callable[[], bool] | None = None,
    ) -> None:
        if st.region == "PREAMBLE":
            fw_cmd = _detect_firmware_skew(code_clean)
            if fw_cmd is not None:
                st.firmware_skew_detected = fw_cmd
                if not self.config.allow_firmware_skew_coexistence:
                    raise GCodeProcessingError(
                        f"Firmware skew command {fw_cmd} detected on line {line_no}; "
                        "disable firmware skew or enable coexistence"
                    )

        first_word = code_clean.split(None, 1)[0]
        gm_match = _GM_OPCODE_RE.match(first_word)
        if gm_match is None:
            out_stream.write(raw_line)
            return
        if gm_match.group(1).upper() == "M":
            m_match = _M_OPCODE_RE.match(first_word)
            if m_match is not None:
                m_num = float(m_match.group(1))
                if math.isclose(m_num, 82.0, abs_tol=1e-6):
                    st.abs_e = True
                elif math.isclose(m_num, 83.0, abs_tol=1e-6):
                    st.abs_e = False
                elif math.isclose(m_num, 620.0, abs_tol=1e-6) and st.region == "BODY":
                    st.in_toolchange = True
                    st.toolchange_mode = "m620"
                elif (
                    math.isclose(m_num, 621.0, abs_tol=1e-6)
                    and st.region == "BODY"
                    and st.toolchange_mode == "m620"
                ):
                    st.in_toolchange = False
                    st.toolchange_mode = "none"
            out_stream.write(raw_line)
            return

        tokens = _parse_tokens(code_clean)
        if not tokens:
            out_stream.write(raw_line)
            return

        # Scan modal/control codes and gather parameters.
        motion_cmd: str | None = None
        params: dict[str, float] = {}
        extra_tokens: list[tuple[str, str]] = []

        for letter, num_str in tokens:
            if letter == "G":
                g_num = float(num_str)
                if math.isclose(g_num, 20.0, abs_tol=1e-6):
                    raise GCodeProcessingError(f"Unsupported G20 (inches) on line {line_no}")
                if math.isclose(g_num, 18.0, abs_tol=1e-6) or math.isclose(
                    g_num, 19.0, abs_tol=1e-6
                ):
                    raise GCodeProcessingError(
                        f"Unsupported arc plane G{int(g_num)} on line {line_no}"
                    )
                if math.isclose(g_num, 90.1, abs_tol=1e-6):
                    raise GCodeProcessingError(
                        f"Unsupported absolute arc center mode G90.1 on line {line_no}"
                    )
                if math.isclose(g_num, 91.1, abs_tol=1e-6) or math.isclose(
                    g_num, 21.0, abs_tol=1e-6
                ):
                    continue
                if math.isclose(g_num, 17.0, abs_tol=1e-6):
                    st.plane = "G17"
                    continue
                if math.isclose(g_num, 90.0, abs_tol=1e-6):
                    st.abs_xyz = True
                    continue
                if math.isclose(g_num, 91.0, abs_tol=1e-6):
                    st.abs_xyz = False
                    continue
                if math.isclose(g_num, 92.0, abs_tol=1e-6):
                    motion_cmd = "G92"
                    continue
                if math.isclose(g_num, 28.0, abs_tol=1e-6):
                    motion_cmd = "G28"
                    continue
                if g_num in (0.0, 1.0, 2.0, 3.0):
                    motion_cmd = f"G{int(g_num)}"
                    continue
            elif motion_cmd in ("G0", "G1", "G2", "G3", "G92", "G28"):
                if letter in ("X", "Y", "Z", "E", "F", "I", "J", "R"):
                    params[letter] = float(num_str)
                elif motion_cmd in ("G2", "G3"):
                    if letter == "P" and not math.isclose(float(num_str), 1.0, abs_tol=1e-6):
                        raise GCodeProcessingError(
                            f"Unsupported multi-turn arc parameter P{num_str} on line {line_no}"
                        )
                    if letter == "K":
                        raise GCodeProcessingError(
                            f"Unsupported arc parameter K{num_str} on line {line_no}"
                        )
                elif motion_cmd in ("G0", "G1"):
                    extra_tokens.append((letter, num_str))

        if motion_cmd is None:
            out_stream.write(raw_line)
            return

        if motion_cmd in ("G0", "G1"):
            self._handle_linear_move(
                st, raw_line, motion_cmd, params, extra_tokens, comment_part, eol, out_stream
            )
            return

        if motion_cmd in ("G2", "G3"):
            self._handle_arc_move(
                st,
                raw_line,
                clockwise=(motion_cmd == "G2"),
                params=params,
                comment_part=comment_part,
                eol=eol,
                line_no=line_no,
                out_stream=out_stream,
                cancel_check=cancel_check,
            )
            return

        if motion_cmd == "G92":
            if st.region == "BODY" and ("X" in params or "Y" in params):
                raise GCodeProcessingError(
                    f"Unsupported mid-body G92 X/Y origin reset on line {line_no}"
                )
            if (
                st.region == "BODY"
                and "Z" in params
                and (self.config.factors.s_xz != 0.0 or self.config.factors.s_yz != 0.0)
            ):
                raise GCodeProcessingError(
                    f"Unsupported mid-body G92 Z reset with non-zero XZ/YZ skew on line {line_no}"
                )
            if "E" in params:
                st.e = params["E"]
            if "X" in params:
                st.x = params["X"]
                st.emitted_x = params["X"]
                st.emitted_was_skewed = False
            if "Y" in params:
                st.y = params["Y"]
                st.emitted_y = params["Y"]
                st.emitted_was_skewed = False
            if "Z" in params:
                st.z = params["Z"]
                st.emitted_z = params["Z"]
            out_stream.write(raw_line)
            return

        if motion_cmd == "G28":
            g28_rest = _G28_PREFIX_RE.sub("", code_clean, count=1)
            homed_axes = {m.group(1).upper() for m in _G28_AXIS_RE.finditer(g28_rest)}
            if not homed_axes:
                st.x = st.y = st.z = None
                st.emitted_x = st.emitted_y = st.emitted_z = None
                st.emitted_was_skewed = False
            else:
                if "X" in homed_axes:
                    st.x = None
                    st.emitted_x = None
                    st.emitted_was_skewed = False
                if "Y" in homed_axes:
                    st.y = None
                    st.emitted_y = None
                    st.emitted_was_skewed = False
                if "Z" in homed_axes:
                    st.z = None
                    st.emitted_z = None
            out_stream.write(raw_line)

    def process_stream(
        self,
        in_stream: TextIO,
        out_stream: TextIO,
        cancel_check: Callable[[], bool] | None = None,
    ) -> SliceStats:
        """Stream G-code from `in_stream` to `out_stream` applying skew compensation."""
        factors = self.config.factors
        safe_profile = _sanitize_header_profile_name(self.config.profile_name)
        out_stream.write(
            f'; SKEWSHIFT_APPLIED profile="{safe_profile}" '
            f"s_xy={factors.s_xy:.6f} s_xz={factors.s_xz:.6f} s_yz={factors.s_yz:.6f}\n"
        )

        st = _State()
        for line_no, raw_line in enumerate(in_stream, start=1):
            if line_no == 1 and raw_line.startswith("\ufeff"):
                raw_line = raw_line[1:]
            st.lines_total += 1
            if (
                cancel_check is not None
                and (line_no % _CANCEL_POLL_INTERVAL == 0)
                and cancel_check()
            ):
                raise ProcessingCancelledError("Slicing cancelled during skew pass")

            # Fast path for empty or pure comment lines that are not region markers.
            stripped = raw_line.lstrip()
            if not stripped:
                out_stream.write(raw_line)
                continue
            if stripped.startswith(";"):
                self._handle_comment_markers(st, stripped)
                out_stream.write(raw_line)
                continue

            code_part, comment_part, eol = _split_line(raw_line)
            if comment_part:
                self._handle_comment_markers(st, comment_part)
            code_clean = _strip_lexical_wrappers(code_part)
            if not code_clean:
                out_stream.write(raw_line)
                continue

            self._process_command_line(
                st,
                raw_line,
                code_clean,
                comment_part,
                eol,
                line_no,
                out_stream,
                cancel_check=cancel_check,
            )

        if not factors.is_identity() and not st.body_entered:
            raise GCodeProcessingError(
                "Never entered printable BODY region; no skew compensation applied"
            )
        if st.out_of_bounds and self.config.out_of_bounds_policy == "error":
            raise GCodeProcessingError(
                f"Skewed coordinates exceed bed bounds {self.config.bed_bounds}: "
                f"X=[{st.min_x_emitted}, {st.max_x_emitted}], "
                f"Y=[{st.min_y_emitted}, {st.max_y_emitted}]"
            )

        return SliceStats(
            lines_total=st.lines_total,
            lines_skewed=st.lines_skewed,
            arcs_linearized=st.arcs_linearized,
            segments_emitted=st.segments_emitted,
            min_x_emitted=st.min_x_emitted,
            max_x_emitted=st.max_x_emitted,
            min_y_emitted=st.min_y_emitted,
            max_y_emitted=st.max_y_emitted,
            out_of_bounds=st.out_of_bounds,
            firmware_skew_detected=st.firmware_skew_detected,
        )


def rewrite_gcode_atomic(
    processor: GCodeProcessor,
    input_path: Path,
    output_path: Path,
    *,
    cancel_check: Callable[[], bool] | None = None,
    temp_file_factory: Callable[..., Any] = tempfile.NamedTemporaryFile,
) -> SliceStats:
    """Stream G-code through `processor` into a sibling temp file and swap atomically."""
    mode_source = output_path if output_path.exists() else input_path
    target_mode = stat.S_IMODE(mode_source.stat().st_mode)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with (
            input_path.open("r", encoding="utf-8-sig", errors="replace") as fin,
            temp_file_factory(
                mode="w",
                encoding="utf-8",
                newline="",
                dir=output_path.parent,
                prefix=f".{output_path.name}.",
                suffix=".skew.tmp",
                delete=False,
            ) as fout,
        ):
            tmp_path = Path(fout.name)
            stats = processor.process_stream(
                fin,
                cast(TextIO, fout),
                cancel_check=cancel_check,
            )
            fout.flush()
            os.fsync(fout.fileno())
        with contextlib.suppress(OSError):
            os.chmod(tmp_path, target_mode)
        os.replace(tmp_path, output_path)
        tmp_path = None
        return stats
    finally:
        if tmp_path is not None:
            with contextlib.suppress(OSError):
                tmp_path.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for standalone G-code skew processing and benchmarking."""
    parser = argparse.ArgumentParser(
        prog="skewshift",
        description="Apply SkewShift compensation to an ASCII G-code file.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--input", required=True, type=Path, help="Input .gcode path")
    parser.add_argument("--output", required=True, type=Path, help="Output .gcode path")
    parser.add_argument("--profile", default="cli", help="Profile label for header marker")
    parser.add_argument("--s-xy", type=float, default=0.0)
    parser.add_argument("--s-xz", type=float, default=0.0)
    parser.add_argument("--s-yz", type=float, default=0.0)
    parser.add_argument(
        "--bounds",
        default="0,256,0,256",
        help="Bed bounds as min_x,max_x,min_y,max_y",
    )
    parser.add_argument("--policy", choices=("error", "log"), default="error")
    parser.add_argument(
        "--verify-idempotent",
        action="store_true",
        help="Verify that header marker is present and a second pass preserves output cleanly.",
    )
    args = parser.parse_args(argv)

    try:
        bounds_vals = [float(v) for v in args.bounds.split(",")]
    except ValueError as exc:
        parser.error(f"--bounds must be 4 comma-separated floats: {exc}")
    if len(bounds_vals) != 4:
        parser.error("--bounds must have 4 comma-separated floats")

    try:
        head = args.input.read_bytes()[:4096]
    except OSError as exc:
        print(f"skewshift error: unable to read input {args.input}: {exc}", file=sys.stderr)
        return 1

    if head[:4] == b"GCDE":
        print(
            "skewshift error: binary G-code (.bgcode) is unsupported; export ASCII .gcode.",
            file=sys.stderr,
        )
        return 1
    if has_applied_marker(head):
        print(
            f"skewshift error: {args.input} already contains ; SKEWSHIFT_APPLIED.",
            file=sys.stderr,
        )
        return 1

    try:
        config = ProcessorConfig(
            profile_name=args.profile,
            factors=SkewFactors(s_xy=args.s_xy, s_xz=args.s_xz, s_yz=args.s_yz),
            bed_bounds=BedBounds(*bounds_vals),
            out_of_bounds_policy=args.policy,
        )
        processor = GCodeProcessor(config)
        stats = rewrite_gcode_atomic(processor, args.input, args.output)

        if args.verify_idempotent:
            out_head = args.output.read_bytes()[:4096]
            if not has_applied_marker(out_head):
                raise GCodeProcessingError(
                    "Idempotency check failed: output missing ; SKEWSHIFT_APPLIED header"
                )
    except (OSError, ValueError, OverflowError, GCodeProcessingError) as exc:
        print(f"skewshift error: {exc}", file=sys.stderr)
        return 1

    print(stats)
    return 0


if __name__ == "__main__":
    sys.exit(main())
