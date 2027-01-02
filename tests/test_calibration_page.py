"""Tests for SkewShiftPage UI capability, protocol messages, and static binary STL assets."""

from __future__ import annotations

import math
import re
import struct
from html.parser import HTMLParser
from importlib import resources
from pathlib import Path

import pytest

from skewshift.calibration_page import CALIBRATION_STL_FILES, PAGE_NAME
from skewshift.profile_store import PROFILES_FILENAME, ProfileStore
from skewshift.skew_pipeline import PIPELINE_NAME
from tests.fakes.orca_stub import install_orca_stub

_MAX_BUNDLE_BYTES = 512 * 1024
_URL_ATTRS = frozenset({"src", "href", "srcset", "action", "formaction", "poster", "data"})
_EXTERNAL_SCHEME_RE = re.compile(r"^\s*(?:https?:|wss?:|//)", re.IGNORECASE)
_CSS_URL_RE = re.compile(r"url\s*\(\s*(['\"]?)(.*?)\1\s*\)", re.IGNORECASE | re.DOTALL)
_CSS_IMPORT_RE = re.compile(r"@import\s+(?:url\s*\()?\s*(['\"]?)(.*?)\1", re.IGNORECASE)
_FORBIDDEN_SCRIPT_PATTERNS = (
    ("window.confirm", re.compile(r"\bwindow\.confirm\b")),
    ("window.alert", re.compile(r"\bwindow\.alert\b")),
    ("history.pushState", re.compile(r"\bhistory\.pushState\b")),
    ("history.replaceState", re.compile(r"\bhistory\.replaceState\b")),
    (
        "popstate listener",
        re.compile(r"addEventListener\s*\(\s*['\"`]popstate['\"`]|\bonpopstate\b"),
    ),
    ("sendBeacon", re.compile(r"\bsendBeacon\b")),
)


class _OfflineHygieneParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.has_color_scheme_meta = False
        self.external_urls: list[tuple[str, str, str]] = []
        self.inline_styles: list[str] = []
        self.style_blocks: list[str] = []
        self.script_blocks: list[str] = []
        self._current_tag: str | None = None
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lower_tag = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if (
            lower_tag == "meta"
            and attr_map.get("name", "").strip().lower() == "color-scheme"
            and attr_map.get("content", "").strip().lower() == "light dark"
        ):
            self.has_color_scheme_meta = True

        for attr_name, raw_val in attrs:
            lower_attr = attr_name.lower()
            val = raw_val or ""
            if lower_attr in _URL_ATTRS:
                candidates = (
                    [part.strip().split()[0] for part in val.split(",") if part.strip()]
                    if lower_attr == "srcset"
                    else [val]
                )
                for candidate in candidates:
                    if _EXTERNAL_SCHEME_RE.match(candidate):
                        self.external_urls.append((lower_tag, lower_attr, candidate))
            elif lower_attr == "style" and val:
                self.inline_styles.append(val)

        if lower_tag in ("style", "script"):
            self._current_tag = lower_tag
            self._chunks = []

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        lower_tag = tag.lower()
        if lower_tag in ("style", "script"):
            self.handle_endtag(lower_tag)

    def handle_data(self, data: str) -> None:
        if self._current_tag is not None:
            self._chunks.append(data)

    def handle_endtag(self, tag: str) -> None:
        lower_tag = tag.lower()
        if self._current_tag == lower_tag:
            content = "".join(self._chunks)
            if lower_tag == "style":
                self.style_blocks.append(content)
            else:
                self.script_blocks.append(content)
            self._current_tag = None
            self._chunks = []


def _assert_offline_bundle_hygiene(html: str, label: str) -> None:
    encoded_size = len(html.encode("utf-8"))
    assert encoded_size < _MAX_BUNDLE_BYTES, (
        f"{label} size {encoded_size} bytes exceeds {_MAX_BUNDLE_BYTES} bytes"
    )

    parser = _OfflineHygieneParser()
    parser.feed(html)
    parser.close()

    assert parser.has_color_scheme_meta, (
        f"{label} missing <meta name='color-scheme' content='light dark'>"
    )
    assert parser.external_urls == [], f"{label} contains external URLs: {parser.external_urls}"

    for css in (*parser.style_blocks, *parser.inline_styles):
        for match in _CSS_URL_RE.finditer(css):
            target = match.group(2).strip()
            assert not _EXTERNAL_SCHEME_RE.match(target), (
                f"{label} CSS url() references external resource: {target!r}"
            )
        for match in _CSS_IMPORT_RE.finditer(css):
            target = match.group(2).strip()
            assert not _EXTERNAL_SCHEME_RE.match(target), (
                f"{label} CSS @import references external resource: {target!r}"
            )

    for script_body in parser.script_blocks:
        for desc, pattern in _FORBIDDEN_SCRIPT_PATTERNS:
            assert not pattern.search(script_body), f"{label} script contains forbidden {desc}"

    for token in ("var(--orca-bg", "var(--orca-fg", "var(--orca-accent", "var(--orca-border"):
        assert token in html, f"{label} missing theme token {token!r}"


def _parse_and_validate_binary_stl(
    raw: bytes,
    *,
    max_overhang_deg: float = 45.0,
) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    assert len(raw) >= 84
    header = raw[:80]
    assert not header.startswith(b"solid "), "Binary STL header must not start with 'solid '"
    tri_count = struct.unpack("<I", raw[80:84])[0]
    assert tri_count > 0
    assert len(raw) == 84 + 50 * tri_count

    min_nz = -math.sin(math.radians(max_overhang_deg)) - 1e-4
    edge_counts: dict[tuple[tuple[float, ...], tuple[float, ...]], int] = {}
    signed_volume = 0.0
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []

    offset = 84
    for idx in range(tri_count):
        vals = struct.unpack("<12fH", raw[offset : offset + 50])
        offset += 50
        assert all(math.isfinite(v) for v in vals[:12])
        a = vals[3:6]
        b = vals[6:9]
        c = vals[9:12]
        for pt in (a, b, c):
            xs.append(pt[0])
            ys.append(pt[1])
            zs.append(pt[2])
        ab = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        ac = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
        nx = ab[1] * ac[2] - ab[2] * ac[1]
        ny = ab[2] * ac[0] - ab[0] * ac[2]
        nz = ab[0] * ac[1] - ab[1] * ac[0]
        area2 = math.sqrt(nx * nx + ny * ny + nz * nz)
        assert area2 > 1e-12, f"Degenerate triangle {idx}"
        on_bed = a[2] <= 1e-5 and b[2] <= 1e-5 and c[2] <= 1e-5
        if not on_bed:
            unit_nz = nz / area2
            assert unit_nz >= min_nz, (
                f"Triangle {idx} exceeds max overhang {max_overhang_deg} deg (nz={unit_nz:.5f})"
            )
        signed_volume += (
            a[0] * (b[1] * c[2] - b[2] * c[1])
            + a[1] * (b[2] * c[0] - b[0] * c[2])
            + a[2] * (b[0] * c[1] - b[1] * c[0])
        ) / 6.0
        for u, v in ((a, b), (b, c), (c, a)):
            edge_counts[(u, v)] = edge_counts.get((u, v), 0) + 1

    assert len(edge_counts) == 3 * tri_count
    for (u, v), count in edge_counts.items():
        assert count == 1 and edge_counts.get((v, u)) == 1
    assert signed_volume > 0.0
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def test_dual_capability_registration_and_page_html(tmp_path: Path) -> None:
    with install_orca_stub(tmp_path) as stub:
        import orca

        import skewshift

        assert stub.permission_requests == []
        page = stub.get_capability(PAGE_NAME)
        pipeline = stub.get_capability(PIPELINE_NAME)

        assert isinstance(page, skewshift.SkewShiftPage)
        assert isinstance(page, orca.pages.PagesPluginCapabilityBase)
        assert ";" not in page.get_name()
        assert ";" not in pipeline.get_name()

        page_html = page.get_ui()
        config_html = pipeline.get_config_ui()
        _assert_offline_bundle_hygiene(page_html, "page.html")
        _assert_offline_bundle_hygiene(config_html, "config.html")


def test_page_get_ui_missing_bundle_raises_actionable_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import skewshift.calibration_page as calibration_page_mod

    class _MissingPath:
        def joinpath(self, *_parts: str) -> _MissingPath:
            return self

        def read_text(self, *, encoding: str = "utf-8") -> str:
            raise FileNotFoundError("no such file")

    monkeypatch.setattr(calibration_page_mod.resources, "files", lambda _pkg: _MissingPath())

    with install_orca_stub(tmp_path) as stub:
        page = stub.get_capability(PAGE_NAME)
        with pytest.raises(FileNotFoundError, match=r"python scripts/dev\.py ui-build"):
            page.get_ui()


def test_page_message_protocol_crud_xss_and_error_handling(tmp_path: Path) -> None:
    with install_orca_stub(tmp_path) as stub:
        page = stub.get_capability(PAGE_NAME)

        # Initial ready returns empty default store
        page.on_message({"type": "ready"})
        msg0 = page.posted_messages[-1]
        assert msg0["type"] == "state_sync"
        assert msg0["profiles"] == {}
        assert msg0["stl_paths"] is None
        assert msg0["global_settings"]["out_of_bounds_policy"] == "error"

        # Save diagonal profile including XSS/quote chars in profile name
        xss_name = 'Printer "<script>alert(1)</script>'
        page.on_message(
            {
                "type": "save_profile",
                "name": xss_name,
                "previous_name": None,
                "profile": {
                    "input_mode": "diagonal",
                    "measurements": {
                        "xy": {"ac": 141.52, "bd": 141.30, "ad": 100.01},
                        "xz": None,
                        "yz": None,
                    },
                },
            }
        )
        msg1 = page.posted_messages[-1]
        assert msg1["type"] == "state_sync"
        assert xss_name in msg1["profiles"]
        assert math.isclose(msg1["profiles"][xss_name]["factors"]["s_xy"], 0.001556, abs_tol=1e-5)

        # Config dropdown picks up saved profile cleanly
        pipeline = stub.get_capability(PIPELINE_NAME)
        config_html = pipeline.get_config_ui()
        assert "\\u003cscript\\u003e" in config_html
        assert "</script><script>" not in config_html

        # Invalid angle (>5.0 deg) emits structured error without overwriting saved profile
        page.on_message(
            {
                "type": "save_profile",
                "name": "BadAngle",
                "previous_name": None,
                "profile": {"input_mode": "angle", "angles_deg": {"xy": 6.2}},
            }
        )
        err_msg = page.posted_messages[-1]
        assert err_msg["type"] == "error"
        assert err_msg["code"] == "validation_error"
        assert err_msg["field"] == "angles_deg"
        assert ProfileStore(tmp_path).list_profile_names() == [xss_name]

        # Rename and save global settings
        page.on_message(
            {
                "type": "save_profile",
                "name": "Renamed-X1C",
                "previous_name": xss_name,
                "profile": {"input_mode": "tangent", "factors": {"s_xy": 0.002}},
            }
        )
        assert page.posted_messages[-1]["type"] == "state_sync"
        assert ProfileStore(tmp_path).list_profile_names() == ["Renamed-X1C"]

        page.on_message(
            {
                "type": "save_global_settings",
                "global_settings": {
                    "arc_tolerance_mm": 0.02,
                    "arc_min_segment_mm": 0.08,
                    "out_of_bounds_policy": "log",
                    "allow_firmware_skew_coexistence": True,
                },
            }
        )
        gs_msg = page.posted_messages[-1]
        assert gs_msg["type"] == "state_sync"
        assert gs_msg["global_settings"]["out_of_bounds_policy"] == "log"
        assert gs_msg["global_settings"]["allow_firmware_skew_coexistence"] is True

        # Delete profile
        page.on_message({"type": "delete_profile", "name": "Renamed-X1C"})
        del_msg = page.posted_messages[-1]
        assert del_msg["type"] == "state_sync"
        assert del_msg["profiles"] == {}

        # Unknown message & non-dict payload
        page.on_message({"type": "bogus_cmd"})
        assert page.posted_messages[-1]["code"] == "unknown_message"
        page.on_message("not-a-dict")
        assert page.posted_messages[-1]["code"] == "invalid_message"


def test_corrupt_store_surfaces_error_without_overwriting(tmp_path: Path) -> None:
    corrupt_path = tmp_path / PROFILES_FILENAME
    corrupt_path.write_text("{broken-json", encoding="utf-8")

    with install_orca_stub(tmp_path) as stub:
        page = stub.get_capability(PAGE_NAME)
        page.on_message({"type": "ready"})
        msg = page.posted_messages[-1]
        assert msg["type"] == "error"
        assert "Corrupt JSON" in msg["message"]
        assert corrupt_path.read_text(encoding="utf-8") == "{broken-json"


def test_export_calibration_stls_and_manifold_geometry(tmp_path: Path) -> None:
    expected_boxes = {
        "xy": ((0.0, 0.0, 0.0), (100.0, 100.0, 4.0)),
        "xyz": ((0.0, 0.0, 0.0), (80.0, 80.0, 80.0)),
    }

    with install_orca_stub(tmp_path) as stub:
        page = stub.get_capability(PAGE_NAME)
        page.on_message({"type": "export_calibration_stls"})
        msg = page.posted_messages[-1]
        assert msg["type"] == "calibration_stls_ready"
        stl_paths = msg["stl_paths"]
        assert set(stl_paths.keys()) == {"xy", "xyz"}

        assets_dir = resources.files("skewshift").joinpath("assets")
        for key, fname in CALIBRATION_STL_FILES.items():
            exported = Path(stl_paths[key])
            assert exported.is_file()
            assert exported.parent == tmp_path / "calibration_stls"
            raw = exported.read_bytes()
            assert raw == assets_dir.joinpath(fname).read_bytes()
            bbox = _parse_and_validate_binary_stl(raw, max_overhang_deg=45.0)
            assert bbox == expected_boxes[key]

        # Subsequent ready message includes already-exported stl_paths
        page.on_message({"type": "ready"})
        assert page.posted_messages[-1]["stl_paths"] == stl_paths


def test_calibration_stls_match_generator_byte_for_byte() -> None:
    from scripts.generate_calibration_stls import build_xy_frame_stl, build_xyz_triad_stl

    assets_dir = resources.files("skewshift").joinpath("assets")
    assert build_xy_frame_stl() == assets_dir.joinpath("calibration_xy_100mm.stl").read_bytes()
    assert build_xyz_triad_stl() == assets_dir.joinpath("calibration_xyz_80mm.stl").read_bytes()


def test_page_rejects_control_characters_in_profile_name(tmp_path: Path) -> None:
    with install_orca_stub(tmp_path) as stub:
        page = stub.get_capability(PAGE_NAME)
        page.on_message(
            {
                "type": "save_profile",
                "name": "printer-a\nM117 INERT_GCODE_MARKER",
                "previous_name": None,
                "profile": {
                    "input_mode": "tangent",
                    "factors": {"s_xy": 0.001, "s_xz": 0.0, "s_yz": 0.0},
                },
            }
        )
        msg = page.posted_messages[-1]
        assert msg["type"] == "error"
        assert msg["code"] == "validation_error"
        assert msg["field"] == "name"
        assert "control characters" in msg["message"]
        assert ProfileStore(tmp_path).list_profile_names() == []


def test_page_rejects_new_profile_collision_when_allow_overwrite_false(tmp_path: Path) -> None:
    with install_orca_stub(tmp_path) as stub:
        page = stub.get_capability(PAGE_NAME)
        page.on_message(
            {
                "type": "save_profile",
                "name": "Existing",
                "previous_name": None,
                "allow_overwrite": False,
                "profile": {
                    "input_mode": "tangent",
                    "factors": {"s_xy": 0.001, "s_xz": 0.0, "s_yz": 0.0},
                },
            }
        )
        assert page.posted_messages[-1]["type"] == "state_sync"

        page.on_message(
            {
                "type": "save_profile",
                "name": "Existing",
                "previous_name": None,
                "allow_overwrite": False,
                "profile": {
                    "input_mode": "tangent",
                    "factors": {"s_xy": 0.004, "s_xz": 0.0, "s_yz": 0.0},
                },
            }
        )
        err = page.posted_messages[-1]
        assert err["type"] == "error"
        assert err["code"] == "validation_error"
        assert err["field"] == "name"
        saved = ProfileStore(tmp_path).get_profile("Existing")
        assert saved is not None
        assert saved["factors"]["s_xy"] == 0.001

        page.on_message(
            {
                "type": "save_profile",
                "name": "Existing",
                "previous_name": None,
                "allow_overwrite": "yes",
                "profile": {
                    "input_mode": "tangent",
                    "factors": {"s_xy": 0.004, "s_xz": 0.0, "s_yz": 0.0},
                },
            }
        )
        err_bool = page.posted_messages[-1]
        assert err_bool["type"] == "error"
        assert err_bool["code"] == "validation_error"
        assert "allow_overwrite must be a boolean" in err_bool["message"]


def test_stl_integrity_check_and_skip_unchanged_rewrite(tmp_path: Path) -> None:
    with install_orca_stub(tmp_path) as stub:
        page = stub.get_capability(PAGE_NAME)
        page.on_message({"type": "export_calibration_stls"})
        stl_paths = page.posted_messages[-1]["stl_paths"]
        xy_path = Path(stl_paths["xy"])
        initial_stat = xy_path.stat()

        # Second export skips rewriting identical STL bytes (inode & mtime preserved).
        page.on_message({"type": "export_calibration_stls"})
        second_stat = xy_path.stat()
        assert second_stat.st_ino == initial_stat.st_ino
        assert second_stat.st_mtime_ns == initial_stat.st_mtime_ns

        # Truncate/corrupt one STL -> ready reports stl_paths=None.
        xy_path.write_bytes(b"corrupt")
        page.on_message({"type": "ready"})
        assert page.posted_messages[-1]["stl_paths"] is None

        # Re-export repairs the corrupted STL back to exact bundled bytes.
        page.on_message({"type": "export_calibration_stls"})
        expected_bytes = (
            resources.files("skewshift")
            .joinpath("assets", CALIBRATION_STL_FILES["xy"])
            .read_bytes()
        )
        assert xy_path.read_bytes() == expected_bytes
        page.on_message({"type": "ready"})
        assert page.posted_messages[-1]["stl_paths"] == stl_paths
