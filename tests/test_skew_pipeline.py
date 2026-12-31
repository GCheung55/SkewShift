"""Integration tests for OrcaSlicer plugin entrypoint and SkewShiftPipeline."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from skewshift.gcode_processor import BedBounds
from skewshift.profile_store import PROFILES_FILENAME, ProfileStore
from skewshift.skew_pipeline import (
    PIPELINE_NAME,
    parse_printable_area,
    render_config_ui_html,
)
from tests.fakes.orca_stub import (
    PluginResult,
    SlicingPipelineContext,
    Step,
    install_orca_stub,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"
STANDARD_AREA = ["0,0", "256,0", "256,256", "0,256"]


def _seed_profile(
    storage_dir: Path,
    name: str = "Workshop-X1C",
    *,
    s_xy: float = 0.002,
    s_xz: float = 0.0,
    s_yz: float = 0.0,
    out_of_bounds_policy: str = "error",
    allow_firmware_skew_coexistence: bool = False,
) -> ProfileStore:
    store = ProfileStore(storage_dir)
    store.upsert_profile(
        name,
        {
            "input_mode": "tangent",
            "factors": {"s_xy": s_xy, "s_xz": s_xz, "s_yz": s_yz},
        },
    )
    store.save_global_settings(
        {
            "arc_tolerance_mm": 0.01,
            "arc_min_segment_mm": 0.05,
            "out_of_bounds_policy": out_of_bounds_policy,
            "allow_firmware_skew_coexistence": allow_firmware_skew_coexistence,
        }
    )
    return store


def test_plugin_registration_and_zero_permission_requests(tmp_path: Path) -> None:
    with install_orca_stub(tmp_path) as stub:
        import orca

        import skewshift

        assert stub.plugin_class is skewshift.SkewShiftPlugin
        assert issubclass(skewshift.SkewShiftPlugin, orca.base)
        assert stub.permission_requests == []

        cap = stub.get_capability(PIPELINE_NAME)
        assert isinstance(cap, skewshift.SkewShiftPipeline)
        assert isinstance(cap, orca.slicing.SlicingPipelineCapabilityBase)
        assert ";" not in cap.get_name()
        assert cap.get_default_config() == {"profile": ""}
        assert cap.has_config_ui() is True


def test_parse_printable_area_corner_center_and_invalid_formats() -> None:
    assert parse_printable_area(STANDARD_AREA) == BedBounds(0.0, 256.0, 0.0, 256.0)
    assert parse_printable_area(["0x0", "256x0", "256x256", "0x256"]) == BedBounds(
        0.0, 256.0, 0.0, 256.0
    )
    assert parse_printable_area("0x0,256x0,256x256,0x256") == BedBounds(0.0, 256.0, 0.0, 256.0)
    delta = parse_printable_area(["-110,-110", "110,-110", "110,110", "-110,110"])
    assert delta == BedBounds(-110.0, 110.0, -110.0, 110.0)
    assert delta.center_xy == (0.0, 0.0)

    assert parse_printable_area([(0, 0), (200, 0), (200, 200), (0, 200)]) == BedBounds(
        0.0, 200.0, 0.0, 200.0
    )

    for bad in (None, "", ["0,0", "10,0"], ["0,0", "0,0", "0,10"], ["nan,0", "10,0", "10,10"]):
        with pytest.raises(ValueError):
            parse_printable_area(bad)


def _extract_initial_config(html: str) -> dict[str, object]:
    match = re.search(
        r'<script type="application/json" id="skewshift-initial-config">(.*?)</script>',
        html,
        re.DOTALL,
    )
    assert match is not None, "Missing skewshift-initial-config JSON script tag"
    decoded = json.loads(match.group(1))
    assert isinstance(decoded, dict)
    return decoded


def test_get_config_ui_escapes_names_and_handles_corrupt_store(tmp_path: Path) -> None:
    xss_name = 'Printer"</script><script>alert(1)</script>'
    _seed_profile(tmp_path, xss_name, s_xy=0.003, allow_firmware_skew_coexistence=True)
    _seed_profile(tmp_path, "Alpha", s_xy=0.001, allow_firmware_skew_coexistence=True)

    with install_orca_stub(tmp_path) as stub:
        cap = stub.get_capability(PIPELINE_NAME)
        html = cap.get_config_ui()

        assert "</script><script>" not in html
        assert "\\u003c/script\\u003e" in html
        assert "var(--orca-" in html

        snapshot = _extract_initial_config(html)
        assert snapshot["error"] is None
        assert snapshot["allow_firmware_skew_coexistence"] is True
        profiles = snapshot["profiles"]
        assert isinstance(profiles, dict)
        assert list(profiles.keys()) == ["Alpha", xss_name]
        assert profiles["Alpha"]["factors"] == {"s_xy": 0.001, "s_xz": 0.0, "s_yz": 0.0}
        assert isinstance(profiles["Alpha"]["updated_at"], str)
        assert profiles[xss_name]["factors"] == {"s_xy": 0.003, "s_xz": 0.0, "s_yz": 0.0}

        # Corrupt store yields inline error payload cleanly instead of crashing UI.
        (tmp_path / PROFILES_FILENAME).write_text("{corrupt", encoding="utf-8")
        err_html = cap.get_config_ui()
        err_snapshot = _extract_initial_config(err_html)
        assert "Corrupt JSON" in str(err_snapshot["error"])
        assert err_snapshot["profiles"] == {}
        assert err_snapshot["allow_firmware_skew_coexistence"] is False

    # Direct helper check matches as well.
    direct = render_config_ui_html(["One"], error_message="Test <warn>")
    assert "\\u003cwarn\\u003e" in direct
    direct_snapshot = _extract_initial_config(direct)
    assert direct_snapshot == {
        "profiles": {
            "One": {
                "factors": {"s_xy": 0.0, "s_xz": 0.0, "s_yz": 0.0},
                "updated_at": "",
            }
        },
        "allow_firmware_skew_coexistence": False,
        "error": "Test <warn>",
    }


def test_config_ui_missing_bundle_and_placeholder_raise(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import skewshift.skew_pipeline as skew_pipeline_mod

    class _FakeTemplate:
        def __init__(self, text: str | None) -> None:
            self._text = text

        def joinpath(self, *_parts: str) -> _FakeTemplate:
            return self

        def read_text(self, *, encoding: str = "utf-8") -> str:
            if self._text is None:
                raise FileNotFoundError("no such file")
            return self._text

    monkeypatch.setattr(skew_pipeline_mod.resources, "files", lambda _pkg: _FakeTemplate(None))
    with pytest.raises(FileNotFoundError, match=r"python scripts/dev\.py ui-build"):
        render_config_ui_html(["Demo"])

    # get_config_ui() must propagate missing config.html instead of swallowing it.
    with install_orca_stub(tmp_path) as stub:
        cap = stub.get_capability(PIPELINE_NAME)
        with pytest.raises(FileNotFoundError, match=r"python scripts/dev\.py ui-build"):
            cap.get_config_ui()

    monkeypatch.setattr(
        skew_pipeline_mod.resources,
        "files",
        lambda _pkg: _FakeTemplate("<html><body>no placeholder</body></html>"),
    )
    with pytest.raises(RuntimeError, match="__SKEWSHIFT_INITIAL_CONFIG__"):
        render_config_ui_html(["Demo"])


def test_skip_gates_and_missing_or_corrupt_profile_errors(tmp_path: Path) -> None:
    _seed_profile(tmp_path, "ZeroSkew", s_xy=0.0, s_xz=0.0, s_yz=0.0)
    gcode = tmp_path / "part.gcode"
    gcode.write_text("; LAYER_CHANGE\nG1 X10 Y10 E1\n", encoding="utf-8")

    with install_orca_stub(tmp_path) as stub:
        cap = stub.get_capability(PIPELINE_NAME)

        # Wrong slicing step skips cleanly.
        res_step = cap.execute(
            SlicingPipelineContext(
                step=Step.posSlice,
                gcode_path=gcode,
                config_values={"printable_area": STANDARD_AREA},
            )
        )
        assert res_step.status == PluginResult.Skipped

        # Empty profile config skips cleanly.
        assert cap.save_config(json.dumps({"profile": ""}))
        res_empty = cap.execute(
            SlicingPipelineContext(
                gcode_path=gcode, config_values={"printable_area": STANDARD_AREA}
            )
        )
        assert res_empty.status == PluginResult.Skipped
        assert "No SkewShift profile" in res_empty.message

        # Zero-factor profile skips cleanly without modifying file.
        assert cap.save_config(json.dumps({"profile": "ZeroSkew"}))
        before = gcode.read_text(encoding="utf-8")
        res_zero = cap.execute(
            SlicingPipelineContext(
                gcode_path=gcode, config_values={"printable_area": STANDARD_AREA}
            )
        )
        assert res_zero.status == PluginResult.Skipped
        assert gcode.read_text(encoding="utf-8") == before

        # Missing configured profile raises RecoverableError naming profile.
        assert cap.save_config(json.dumps({"profile": "DeletedPrinter"}))
        res_missing = cap.execute(
            SlicingPipelineContext(
                gcode_path=gcode, config_values={"printable_area": STANDARD_AREA}
            )
        )
        assert res_missing.status == PluginResult.RecoverableError
        assert "DeletedPrinter" in res_missing.message

        # Corrupt profiles.json fails loudly and preserves corrupt file.
        raw_corrupt = "{not-valid-json"
        (tmp_path / PROFILES_FILENAME).write_text(raw_corrupt, encoding="utf-8")
        res_corrupt = cap.execute(
            SlicingPipelineContext(
                gcode_path=gcode, config_values={"printable_area": STANDARD_AREA}
            )
        )
        assert res_corrupt.status == PluginResult.RecoverableError
        assert (tmp_path / PROFILES_FILENAME).read_text(encoding="utf-8") == raw_corrupt


def test_bgcode_magic_triggers_recoverable_error(tmp_path: Path) -> None:
    _seed_profile(tmp_path, "X1C")
    bgcode = tmp_path / "model.gcode"
    bgcode.write_bytes(b"GCDE\x01\x00\x00\x00binary-payload")

    with install_orca_stub(tmp_path) as stub:
        cap = stub.get_capability(PIPELINE_NAME)
        cap.save_config(json.dumps({"profile": "X1C"}))
        res = cap.execute(
            SlicingPipelineContext(
                gcode_path=bgcode, config_values={"printable_area": STANDARD_AREA}
            )
        )
        assert res.status == PluginResult.RecoverableError
        assert "Binary G-code" in res.message
        assert bgcode.read_bytes().startswith(b"GCDE")


@pytest.mark.parametrize(
    ("fixture_name", "area"),
    [
        ("bambu_x1c.gcode", STANDARD_AREA),
        ("klipper.gcode", STANDARD_AREA),
        ("marlin.gcode", STANDARD_AREA),
    ],
)
def test_pipeline_end_to_end_real_fixtures_and_large_idempotency(
    tmp_path: Path, fixture_name: str, area: list[str]
) -> None:
    _seed_profile(tmp_path, "Workshop-X1C", s_xy=0.002, s_xz=-0.001, s_yz=0.001)
    src_text = (FIXTURES_DIR / fixture_name).read_text(encoding="utf-8")
    # Pad header comments past 4 KB to ensure line-1 marker beats 4 KB limit.
    pad_block = "".join(f"; filler metadata line {i:03d} {'x' * 80}\n" for i in range(60))
    input_lines = (pad_block + src_text).splitlines(keepends=True)
    work_gcode = tmp_path / fixture_name
    work_gcode.write_text("".join(input_lines), encoding="utf-8")

    with install_orca_stub(tmp_path) as stub:
        cap = stub.get_capability(PIPELINE_NAME)
        cap.save_config(json.dumps({"profile": "Workshop-X1C"}))
        ctx = SlicingPipelineContext(
            gcode_path=work_gcode,
            config_values={"printable_area": area},
            host=stub.module.host,
        )

        res1 = cap.execute(ctx)
        assert res1.status == PluginResult.Success

        out_lines = work_gcode.read_text(encoding="utf-8").splitlines(keepends=True)
        assert out_lines[0].startswith('; SKEWSHIFT_APPLIED profile="Workshop-X1C"')

        # Line 1 marker + verbatim preamble before first ; LAYER_CHANGE.
        in_body_start = next(
            i for i, line in enumerate(input_lines) if line.startswith("; LAYER_CHANGE")
        )
        out_body_start = next(
            i for i, line in enumerate(out_lines) if line.startswith("; LAYER_CHANGE")
        )
        assert out_lines[1:out_body_start] == input_lines[:in_body_start]

        # Verbatim epilogue from end marker through EOF.
        epilogue_prefixes = (
            "; EXECUTABLE_BLOCK_END",
            "; MACHINE_END_GCODE",
            "; END_GCODE",
        )
        in_epi_start = next(
            i for i, line in enumerate(input_lines) if line.startswith(epilogue_prefixes)
        )
        out_epi_start = next(
            i for i, line in enumerate(out_lines) if line.startswith(epilogue_prefixes)
        )
        assert out_lines[out_epi_start:] == input_lines[in_epi_start:]

        # Verbatim AMS / CP TOOLCHANGE pause block in bambu_x1c.gcode.
        if fixture_name == "bambu_x1c.gcode":
            in_tc_start = next(
                i for i, line in enumerate(input_lines) if line.startswith("; CP TOOLCHANGE START")
            )
            in_tc_end = next(
                i for i, line in enumerate(input_lines) if line.startswith("; CP TOOLCHANGE END")
            )
            out_tc_start = next(
                i for i, line in enumerate(out_lines) if line.startswith("; CP TOOLCHANGE START")
            )
            out_tc_end = next(
                i for i, line in enumerate(out_lines) if line.startswith("; CP TOOLCHANGE END")
            )
            assert (
                out_lines[out_tc_start : out_tc_end + 1] == input_lines[in_tc_start : in_tc_end + 1]
            )

        # Zero G2/G3 arcs may remain inside active printable BODY.
        for line in out_lines[out_body_start:out_epi_start]:
            code_only = line.split(";", 1)[0]
            assert not re.search(r"\bG0*[23]\b", code_only, re.IGNORECASE)

        # Re-running must detect `; SKEWSHIFT_APPLIED` within first 4 KB and skip cleanly.
        after_first_bytes = work_gcode.read_bytes()
        res2 = cap.execute(ctx)
        assert res2.status == PluginResult.Skipped
        assert "Already skew-compensated" in res2.message
        assert work_gcode.read_bytes() == after_first_bytes
        assert not (tmp_path / f"{fixture_name}.skew.tmp").exists()


def test_center_origin_bed_pivots_around_zero(tmp_path: Path) -> None:
    _seed_profile(tmp_path, "Delta", s_xy=0.01)
    gcode = tmp_path / "delta.gcode"
    gcode.write_text(
        "; EXECUTABLE_BLOCK_START\n; LAYER_CHANGE\n"
        "G1 X50 Y0 Z0.2 E1.0\nG1 X0 Y50 E1.0\n; EXECUTABLE_BLOCK_END\n",
        encoding="utf-8",
    )

    with install_orca_stub(tmp_path) as stub:
        cap = stub.get_capability(PIPELINE_NAME)
        cap.save_config(json.dumps({"profile": "Delta"}))
        res = cap.execute(
            SlicingPipelineContext(
                gcode_path=gcode,
                config_values={"printable_area": ["-110,-110", "110,-110", "110,110", "-110,110"]},
            )
        )
        assert res.status == PluginResult.Success
        out_lines = gcode.read_text(encoding="utf-8").splitlines()
        # Pivot is (0, 0): at (50, 0) X'=50.0000; at (0, 50) X'=-0.5000.
        assert "G1 X50.0000 Y0.0000 Z0.2 E1.00000" in out_lines
        assert "G1 X-0.5000 Y50.0000 E1.00000" in out_lines


def test_firmware_double_skew_guardrail_and_coexistence(tmp_path: Path) -> None:
    gcode = tmp_path / "klipper_fw.gcode"
    base_gcode = (
        "; EXECUTABLE_BLOCK_START\n"
        "SET_SKEW XY=141.5,141.3,100.0\n"
        "; LAYER_CHANGE\n"
        "G1 X50 Y50 E1.0\n"
        "; EXECUTABLE_BLOCK_END\n"
    )
    gcode.write_text(base_gcode, encoding="utf-8")
    store = _seed_profile(tmp_path, "X1C", allow_firmware_skew_coexistence=False)

    with install_orca_stub(tmp_path) as stub:
        cap = stub.get_capability(PIPELINE_NAME)
        cap.save_config(json.dumps({"profile": "X1C"}))
        ctx = SlicingPipelineContext(
            gcode_path=gcode,
            config_values={"printable_area": STANDARD_AREA},
        )

        # Reject double-skew by default and leave input file intact.
        res_block = cap.execute(ctx)
        assert res_block.status == PluginResult.RecoverableError
        assert "SET_SKEW" in res_block.message
        assert gcode.read_text(encoding="utf-8") == base_gcode

        # SET_SKEW CLEAR=1 is allowed cleanly.
        gcode.write_text(
            base_gcode.replace("SET_SKEW XY=141.5,141.3,100.0", "SET_SKEW CLEAR=1"),
            encoding="utf-8",
        )
        res_clear = cap.execute(ctx)
        assert res_clear.status == PluginResult.Success

        # Coexistence opt-in allows active SET_SKEW with a diagnostic note.
        gcode.write_text(base_gcode, encoding="utf-8")
        store.save_global_settings({"allow_firmware_skew_coexistence": True})
        res_coexist = cap.execute(ctx)
        assert res_coexist.status == PluginResult.Success
        assert "SET_SKEW" in res_coexist.message


def test_out_of_bounds_error_vs_log_policy(tmp_path: Path) -> None:
    gcode_src = (
        "; EXECUTABLE_BLOCK_START\n"
        "; LAYER_CHANGE\n"
        "G1 X255.9 Y255.0 Z0.2 E1.0\n"
        "; EXECUTABLE_BLOCK_END\n"
    )
    gcode = tmp_path / "edge.gcode"
    gcode.write_text(gcode_src, encoding="utf-8")
    store = _seed_profile(tmp_path, "EdgeSkew", s_xy=-0.02, out_of_bounds_policy="error")

    with install_orca_stub(tmp_path) as stub:
        cap = stub.get_capability(PIPELINE_NAME)
        cap.save_config(json.dumps({"profile": "EdgeSkew"}))
        ctx = SlicingPipelineContext(
            gcode_path=gcode,
            config_values={"printable_area": STANDARD_AREA},
        )

        res_err = cap.execute(ctx)
        assert res_err.status == PluginResult.RecoverableError
        assert "bed bounds" in res_err.message
        assert gcode.read_text(encoding="utf-8") == gcode_src
        assert not (tmp_path / "edge.gcode.skew.tmp").exists()

        store.save_global_settings({"out_of_bounds_policy": "log"})
        res_log = cap.execute(ctx)
        assert res_log.status == PluginResult.Success
        assert "exceeded bed bounds" in res_log.message


def test_mid_stream_cancellation_cleans_up_temp_file(tmp_path: Path) -> None:
    _seed_profile(tmp_path, "CancelProf", s_xy=0.002)
    lines = ["; EXECUTABLE_BLOCK_START\n", "; LAYER_CHANGE\n"]
    lines.extend("G1 X100 Y100 E0.01\n" for _ in range(50_010))
    lines.append("; EXECUTABLE_BLOCK_END\n")
    raw_gcode = "".join(lines)
    gcode = tmp_path / "big_cancel.gcode"
    gcode.write_text(raw_gcode, encoding="utf-8")

    calls = 0

    def cancel_after_first_poll() -> bool:
        nonlocal calls
        calls += 1
        # call 1: pre-stream check (False); call 2: line 50,000 poll (True)
        return calls >= 2

    with install_orca_stub(tmp_path) as stub:
        cap = stub.get_capability(PIPELINE_NAME)
        cap.save_config(json.dumps({"profile": "CancelProf"}))
        res = cap.execute(
            SlicingPipelineContext(
                gcode_path=gcode,
                config_values={"printable_area": STANDARD_AREA},
                cancel_fn=cancel_after_first_poll,
            )
        )
        assert res.status == PluginResult.Skipped
        assert "Cancelled" in res.message
        assert not (tmp_path / "big_cancel.gcode.skew.tmp").exists()
        assert gcode.read_text(encoding="utf-8") == raw_gcode


def test_real_orcaslicer_bambu_export_pipeline(tmp_path: Path) -> None:
    _seed_profile(tmp_path, "Test-Printer", s_xy=0.002)
    bambu_gcode = (
        "; HEADER_BLOCK_START\n"
        "; generated by OrcaSlicer 2.3.2\n"
        "; HEADER_BLOCK_END\n"
        "; EXECUTABLE_BLOCK_START\n"
        "M1002 gcode_claim_action : 2\n"
        "; FEATURE: Custom\n"
        "G1 X0 Y256 F12000\n"
        "; CHANGE_LAYER\n"
        "; Z_HEIGHT: 0.2\n"
        "; LAYER_HEIGHT: 0.2\n"
        "; FEATURE: Outer wall\n"
        "G1 X100 Y100 F6000\n"
        "G2 X150 Y100 I25 J0 E1.5\n"
        "; FEATURE: Custom\n"
        "G1 X0 Y256 F12000\n"
        "; EXECUTABLE_BLOCK_END\n"
    )
    gcode = tmp_path / "bambu_real.gcode"
    gcode.write_text(bambu_gcode, encoding="utf-8")

    with install_orca_stub(tmp_path) as stub:
        cap = stub.get_capability(PIPELINE_NAME)
        cap.save_config(json.dumps({"profile": "Test-Printer"}))
        res = cap.execute(
            SlicingPipelineContext(
                gcode_path=gcode,
                config_values={"printable_area": STANDARD_AREA},
            )
        )
        assert res.status == PluginResult.Success
        out_lines = gcode.read_text(encoding="utf-8").splitlines()
        assert out_lines[0].startswith('; SKEWSHIFT_APPLIED profile="Test-Printer"')
        assert out_lines.count("G1 X0 Y256 F12000") == 2
        assert not any(
            re.search(r"(?:^|\s)G0*[23](?![\d.])", line.split(";", 1)[0], re.IGNORECASE)
            for line in out_lines
        )


def test_pipeline_rejects_control_characters_in_config_and_profiles_json(tmp_path: Path) -> None:
    _seed_profile(tmp_path, "Good-Printer", s_xy=0.002)
    gcode = tmp_path / "part.gcode"
    original_gcode = "; LAYER_CHANGE\nG1 X100 Y100 Z0.2\n"
    gcode.write_text(original_gcode, encoding="utf-8")

    with install_orca_stub(tmp_path) as stub:
        cap = stub.get_capability(PIPELINE_NAME)

        # Crafted profile name in capability config JSON -> RecoverableError.
        cap.save_config(json.dumps({"profile": "printer-a\nM117 INERT_GCODE_MARKER"}))
        res_cfg = cap.execute(
            SlicingPipelineContext(
                gcode_path=gcode,
                config_values={"printable_area": STANDARD_AREA},
            )
        )
        assert res_cfg.status == PluginResult.RecoverableError
        assert "control characters" in res_cfg.message
        assert gcode.read_text(encoding="utf-8") == original_gcode

        # Crafted profile name inside profiles.json on disk -> RecoverableError, file preserved.
        crafted_json = json.dumps(
            {
                "schema_version": 1,
                "global_settings": {
                    "arc_tolerance_mm": 0.01,
                    "arc_min_segment_mm": 0.05,
                    "out_of_bounds_policy": "error",
                    "allow_firmware_skew_coexistence": False,
                },
                "profiles": {
                    "printer-a\nM117 INERT_GCODE_MARKER": {
                        "input_mode": "tangent",
                        "factors": {"s_xy": 0.001, "s_xz": 0.0, "s_yz": 0.0},
                    }
                },
            }
        )
        profiles_path = tmp_path / PROFILES_FILENAME
        profiles_path.write_text(crafted_json, encoding="utf-8")

        cap.save_config(json.dumps({"profile": "Good-Printer"}))
        res_store = cap.execute(
            SlicingPipelineContext(
                gcode_path=gcode,
                config_values={"printable_area": STANDARD_AREA},
            )
        )
        assert res_store.status == PluginResult.RecoverableError
        assert "control characters" in res_store.message
        assert profiles_path.read_text(encoding="utf-8") == crafted_json
        assert gcode.read_text(encoding="utf-8") == original_gcode


def test_pipeline_ignores_predictable_skew_tmp_symlink(tmp_path: Path) -> None:
    storage_dir = tmp_path / "storage"
    work_dir = tmp_path / "work"
    outside_dir = tmp_path / "outside"
    work_dir.mkdir()
    outside_dir.mkdir()

    _seed_profile(storage_dir, "Workshop-X1C", s_xy=0.002)

    canary = outside_dir / "canary.txt"
    canary.write_text("CANARY_UNMODIFIED\n", encoding="utf-8")

    gcode_path = work_dir / "model.gcode"
    gcode_path.write_text(
        "; EXECUTABLE_BLOCK_START\n; LAYER_CHANGE\n"
        "G1 X100 Y100 Z0.2 E1.0\n; EXECUTABLE_BLOCK_END\n",
        encoding="utf-8",
    )

    predictable_tmp = work_dir / "model.gcode.skew.tmp"
    predictable_tmp.symlink_to(canary)

    with install_orca_stub(storage_dir) as stub:
        cap = stub.get_capability(PIPELINE_NAME)
        cap.save_config(json.dumps({"profile": "Workshop-X1C"}))
        result = cap.execute(
            SlicingPipelineContext(
                gcode_path=gcode_path,
                config_values={"printable_area": STANDARD_AREA},
            )
        )
        assert result.status == PluginResult.Success
        assert canary.read_text(encoding="utf-8") == "CANARY_UNMODIFIED\n"
        assert not gcode_path.is_symlink()
        assert gcode_path.read_text(encoding="utf-8").startswith(
            '; SKEWSHIFT_APPLIED profile="Workshop-X1C"'
        )
        assert list(work_dir.glob(".*.skew.tmp")) == []


def test_pipeline_cleans_up_exclusive_temp_files_on_error_and_creation_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage_dir = tmp_path / "storage"
    work_dir = tmp_path / "work"
    work_dir.mkdir()

    _seed_profile(storage_dir, "EdgeSkew", s_xy=-0.02, out_of_bounds_policy="error")

    gcode_src = (
        "; EXECUTABLE_BLOCK_START\n; LAYER_CHANGE\n"
        "G1 X255.9 Y255.0 Z0.2 E1.0\n; EXECUTABLE_BLOCK_END\n"
    )
    gcode_path = work_dir / "edge.gcode"
    gcode_path.write_text(gcode_src, encoding="utf-8")

    with install_orca_stub(storage_dir) as stub:
        cap = stub.get_capability(PIPELINE_NAME)
        cap.save_config(json.dumps({"profile": "EdgeSkew"}))
        ctx = SlicingPipelineContext(
            gcode_path=gcode_path,
            config_values={"printable_area": STANDARD_AREA},
        )

        # Processing failure cleans up any exclusive temp file.
        res_err = cap.execute(ctx)
        assert res_err.status == PluginResult.RecoverableError
        assert list(work_dir.glob("*.skew.tmp")) == []
        assert list(work_dir.glob(".*.skew.tmp")) == []
        assert gcode_path.read_text(encoding="utf-8") == gcode_src

        # Temp file creation failure before NamedTemporaryFile returns is handled cleanly.
        import skewshift.skew_pipeline as skew_pipeline_mod

        def _fail_named_temp(*_args: object, **_kwargs: object) -> object:
            raise OSError("disk full")

        monkeypatch.setattr(skew_pipeline_mod.tempfile, "NamedTemporaryFile", _fail_named_temp)
        res_create_err = cap.execute(ctx)
        assert res_create_err.status == PluginResult.RecoverableError
        assert "disk full" in res_create_err.message
        assert list(work_dir.glob(".*.skew.tmp")) == []
        assert gcode_path.read_text(encoding="utf-8") == gcode_src


def test_pipeline_preserves_mode_handles_bom_and_anchors_marker(tmp_path: Path) -> None:
    import stat
    import sys

    _seed_profile(tmp_path, "Workshop-X1C", s_xy=0.002)

    with install_orca_stub(tmp_path) as stub:
        cap = stub.get_capability(PIPELINE_NAME)
        cap.save_config(json.dumps({"profile": "Workshop-X1C"}))

        # Preserve POSIX 0644 mode & do not falsely skip mid-comment marker mention.
        gcode_path = tmp_path / "mode_test.gcode"
        gcode_path.write_text(
            "; header note about ; SKEWSHIFT_APPLIED\n"
            "; EXECUTABLE_BLOCK_START\n; LAYER_CHANGE\n"
            "G1 X100 Y100 Z0.2 E1.0\n; EXECUTABLE_BLOCK_END\n",
            encoding="utf-8",
        )
        if sys.platform != "win32":
            gcode_path.chmod(0o644)

        res = cap.execute(
            SlicingPipelineContext(
                gcode_path=gcode_path,
                config_values={"printable_area": STANDARD_AREA},
            )
        )
        assert res.status == PluginResult.Success
        if sys.platform != "win32":
            assert stat.S_IMODE(gcode_path.stat().st_mode) == 0o644

        # BOM-prefixed SET_SKEW on line 1 triggers RecoverableError.
        bom_fw = tmp_path / "bom_fw.gcode"
        bom_fw.write_bytes(
            b"\xef\xbb\xbfSET_SKEW XY=141.5,141.3,100\n; LAYER_CHANGE\nG1 X100 Y100 Z0.2\n"
        )
        res_fw = cap.execute(
            SlicingPipelineContext(
                gcode_path=bom_fw,
                config_values={"printable_area": STANDARD_AREA},
            )
        )
        assert res_fw.status == PluginResult.RecoverableError
        assert "SET_SKEW" in res_fw.message

        # BOM-prefixed line-1 applied marker is skipped cleanly.
        bom_done = tmp_path / "bom_done.gcode"
        bom_done.write_bytes(b'\xef\xbb\xbf; SKEWSHIFT_APPLIED profile="x"\n')
        res_done = cap.execute(
            SlicingPipelineContext(
                gcode_path=bom_done,
                config_values={"printable_area": STANDARD_AREA},
            )
        )
        assert res_done.status == PluginResult.Skipped


def test_parse_printable_area_rejects_bool_object_attributes() -> None:
    from types import SimpleNamespace

    pts = [
        SimpleNamespace(x=0, y=0),
        SimpleNamespace(x=256, y=0),
        SimpleNamespace(x=256, y=256),
        SimpleNamespace(x=0, y=256),
    ]
    assert parse_printable_area(pts) == BedBounds(0.0, 256.0, 0.0, 256.0)

    bad_pts = [
        SimpleNamespace(x=True, y=0),
        SimpleNamespace(x=256, y=0),
        SimpleNamespace(x=256, y=256),
    ]
    with pytest.raises(ValueError, match="Boolean"):
        parse_printable_area(bad_pts)


def test_execute_casefold_fallback_and_ignores_extra_plugin_config_keys(tmp_path: Path) -> None:
    _seed_profile(tmp_path, "Workshop-X1C", s_xy=0.002)
    gcode = tmp_path / "casefold.gcode"
    gcode.write_text("; LAYER_CHANGE\nG1 X10 Y10 E1\n", encoding="utf-8")

    with install_orca_stub(tmp_path) as stub:
        cap = stub.get_capability(PIPELINE_NAME)
        assert cap.save_config(json.dumps({"profile": "workshop-x1c", "unexpected_extra": True}))
        res = cap.execute(
            SlicingPipelineContext(
                gcode_path=gcode,
                config_values={"printable_area": STANDARD_AREA},
            )
        )
        assert res.status == PluginResult.Success
        assert "Applied SkewShift" in res.message

    # Backward-compatible keyword arguments accepted by render_config_ui_html.
    html = render_config_ui_html(
        ["Workshop-X1C", "FallbackOnly"],
        profiles_map={
            "Workshop-X1C": {
                "factors": {"s_xy": 0.002, "s_xz": 0.0, "s_yz": 0.0},
                "updated_at": "2026-12-31T00:00:00Z",
            }
        },
        allow_firmware_skew_coexistence=True,
    )
    assert "Workshop-X1C" in html
