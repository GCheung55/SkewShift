"""Stateless G-code lexical parsing, marker detection, and formatting helpers."""

from __future__ import annotations

import re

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

APPLIED_MARKER_RE: re.Pattern[bytes] = re.compile(
    rb"^(?:\xef\xbb\xbf)?; SKEWSHIFT_APPLIED\b", re.MULTILINE
)


def has_applied_marker(head: bytes) -> bool:
    """Return True when `head` contains a line-start `; SKEWSHIFT_APPLIED` marker."""
    return APPLIED_MARKER_RE.search(head) is not None


def split_line(raw_line: str) -> tuple[str, str, str]:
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


def strip_lexical_wrappers(code_part: str) -> str:
    """Strip inline parenthetical comments, leading `N` line numbers, and `*checksum`."""
    cleaned = _PAREN_COMMENT_RE.sub(" ", code_part)
    cleaned = _LEADING_N_RE.sub("", cleaned)
    cleaned = _CHECKSUM_RE.sub("", cleaned)
    return cleaned.strip()


def parse_tokens(code_clean: str) -> list[tuple[str, str]]:
    """Extract uppercase `(letter, numeric_string)` G-code word tokens."""
    return [(m.group(1).upper(), m.group(2)) for m in _TOKEN_RE.finditer(code_clean)]


def parse_gm_opcode(first_word: str) -> re.Match[str] | None:
    """Match a leading `G` or `M` opcode token."""
    return _GM_OPCODE_RE.match(first_word)


def parse_m_opcode(first_word: str) -> re.Match[str] | None:
    """Match a full `M` opcode token (including optional fractional subcode)."""
    return _M_OPCODE_RE.match(first_word)


def extract_g28_axes(code_clean: str) -> set[str]:
    """Return uppercase homed axis letters following a `G28` command."""
    g28_rest = _G28_PREFIX_RE.sub("", code_clean, count=1)
    return {m.group(1).upper() for m in _G28_AXIS_RE.finditer(g28_rest)}


def detect_firmware_skew(code_clean: str) -> str | None:
    """Identify active firmware skew commands (`SET_SKEW`, `SKEW_PROFILE`, `M852`)."""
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


def sanitize_header_profile_name(profile_name: str) -> str:
    """Guarantee a single-line, quote-safe profile label for the line-1 header comment."""
    return _HEADER_CONTROL_RE.sub(" ", profile_name).replace('"', "'").strip()


def extract_role_name(tag_upper: str) -> str | None:
    """Extract the trimmed role/feature name from an uppercase `TYPE:` or `FEATURE:` comment."""
    if tag_upper.startswith("TYPE:"):
        return tag_upper[5:].strip()
    if tag_upper.startswith("FEATURE:"):
        return tag_upper[8:].strip()
    return None


def fmt_xyz(val: float) -> str:
    """Format an X/Y/Z coordinate to 4 decimal places without negative zero."""
    rounded = round(val, 4)
    if rounded == 0.0:
        rounded = 0.0
    return f"{rounded:.4f}"


def fmt_e(val: float) -> str:
    """Format an extrusion coordinate to 5 decimal places without negative zero."""
    rounded = round(val, 5)
    if rounded == 0.0:
        rounded = 0.0
    return f"{rounded:.5f}"


def fmt_fixed(val: float, decimals: int = 6) -> str:
    """Format a fixed-point scalar without scientific notation or negative zero."""
    rounded = round(val, decimals)
    if rounded == 0.0:
        rounded = 0.0
    text = f"{rounded:.{decimals}f}".rstrip("0").rstrip(".")
    return text if text and text != "-0" else "0"
