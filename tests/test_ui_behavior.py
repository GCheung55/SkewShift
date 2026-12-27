"""Headless Chromium behavior tests for SkewShift Config UI and Calibration Page."""

from __future__ import annotations

import math
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from skewshift.math_skew import compute_skew_from_angle, compute_skew_from_diagonals
from skewshift.skew_pipeline import render_config_ui_html

pytestmark = pytest.mark.ui

_LOCAL_URL = "https://skewshift.local/index.html"
_DEFAULT_PAGE_HTML = Path(__file__).resolve().parents[1] / "src" / "skewshift" / "ui" / "page.html"


def _calibration_page_path() -> Path:
    override = os.environ.get("SKEWSHIFT_TEST_PAGE_HTML")
    return Path(override) if override else _DEFAULT_PAGE_HTML


def _load_html(ui_page: Any, *, init_script: str, html: str) -> None:
    """Serve `html` over an intercepted local origin so `add_init_script` runs before `<script>`."""
    ui_page.unroute_all(behavior="ignoreErrors")

    def _fulfill(route: Any) -> None:
        route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)

    ui_page.route(_LOCAL_URL, _fulfill)
    ui_page.add_init_script(init_script)
    ui_page.goto(_LOCAL_URL, wait_until="domcontentloaded")


@pytest.fixture(scope="module")
def browser() -> Iterator[Any]:
    sync_api = pytest.importorskip(
        "playwright.sync_api",
        reason="Install optional [ui] dependency to run browser tests",
    )
    with sync_api.sync_playwright() as pw:
        br = pw.chromium.launch(headless=True)
        try:
            yield br
        finally:
            br.close()


@pytest.fixture()
def ui_page(browser: Any) -> Iterator[Any]:
    page = browser.new_page()
    try:
        yield page
    finally:
        page.close()


# ---------------------------------------------------------------------------
# SkewShiftPipeline.get_config_ui() tests (Issue #12 & Config UI contract)
# ---------------------------------------------------------------------------


def test_config_ui_dropdown_change_does_not_autosave_until_button_clicked(
    ui_page: Any,
) -> None:
    _load_html(
        ui_page,
        init_script="""
        window.__savedCalls = [];
        window.orca = {
          getConfig: () => ({ profile: "" }),
          saveConfig: (cfg) => {
            window.__savedCalls.push(cfg);
            return true;
          },
        };
        """,
        html=render_config_ui_html(["Alpha", "Beta"]),
    )

    assert ui_page.locator("#profileSelect").input_value() == ""
    assert ui_page.locator("#statusText").text_content() == ""

    # Changing dropdown updates status only; saveConfig must NOT be called yet.
    ui_page.select_option("#profileSelect", "Alpha")
    assert ui_page.evaluate("window.__savedCalls") == []
    assert "Unsaved changes" in ui_page.locator("#statusText").text_content()

    # Reverting back to the currently saved value clears the unsaved indicator.
    ui_page.select_option("#profileSelect", "")
    assert ui_page.evaluate("window.__savedCalls") == []
    assert ui_page.locator("#statusText").text_content() == ""

    # Choosing Alpha and clicking Save Profile Selection persists once.
    ui_page.select_option("#profileSelect", "Alpha")
    ui_page.click("#saveButton")
    assert ui_page.evaluate("window.__savedCalls") == [{"profile": "Alpha"}]
    assert "Saved profile: Alpha" in ui_page.locator("#statusText").text_content()

    # Switching back to Disabled triggers unsaved notice until Save is clicked again.
    ui_page.select_option("#profileSelect", "")
    assert ui_page.evaluate("window.__savedCalls") == [{"profile": "Alpha"}]
    assert "Unsaved changes" in ui_page.locator("#statusText").text_content()

    ui_page.click("#saveButton")
    assert ui_page.evaluate("window.__savedCalls") == [
        {"profile": "Alpha"},
        {"profile": ""},
    ]
    assert "SkewShift disabled" in ui_page.locator("#statusText").text_content()


def test_config_ui_hydrates_string_config_and_reports_save_failure(
    ui_page: Any,
) -> None:
    _load_html(
        ui_page,
        init_script="""
        window.__savedCalls = [];
        window.orca = {
          getConfig: () => JSON.stringify({ profile: "Beta" }),
          saveConfig: (cfg) => {
            window.__savedCalls.push(cfg);
            return false;
          },
        };
        """,
        html=render_config_ui_html(["Alpha", "Beta"]),
    )

    assert ui_page.locator("#profileSelect").input_value() == "Beta"

    ui_page.select_option("#profileSelect", "Alpha")
    ui_page.click("#saveButton")
    assert ui_page.evaluate("window.__savedCalls") == [{"profile": "Alpha"}]
    assert ui_page.locator("#statusText").text_content() == "Failed to save configuration."

    # Failed save must keep "Beta" as saved baseline.
    ui_page.select_option("#profileSelect", "Beta")
    assert ui_page.locator("#statusText").text_content() == ""


def test_config_ui_missing_profile_warning_and_corrupt_store_error(
    browser: Any, ui_page: Any
) -> None:
    _load_html(
        ui_page,
        init_script="""
        window.orca = {
          getConfig: () => ({ profile: "DeletedPrinter" }),
          saveConfig: (_cfg) => true,
        };
        """,
        html=render_config_ui_html(["Alpha"]),
    )

    alert = ui_page.locator("#alertBox")
    assert alert.is_visible()
    assert "DeletedPrinter" in alert.text_content()
    assert ui_page.locator("#profileSelect").input_value() == "DeletedPrinter"

    # Saving a valid profile clears the missing-profile warning.
    ui_page.select_option("#profileSelect", "Alpha")
    ui_page.click("#saveButton")
    assert not alert.is_visible()

    # Corrupt store error renders visibly on initial load.
    page2 = browser.new_page()
    try:
        _load_html(
            page2,
            init_script="""
            window.orca = {
              getConfig: () => ({ profile: "" }),
              saveConfig: (_cfg) => true,
            };
            """,
            html=render_config_ui_html([], error_message="Corrupt JSON in profiles.json"),
        )
        alert2 = page2.locator("#alertBox")
        assert alert2.is_visible()
        assert "Corrupt JSON in profiles.json" in alert2.text_content()
    finally:
        page2.close()


def test_config_ui_xss_payload_renders_as_inert_text(ui_page: Any) -> None:
    xss_name = 'Evil"</script><script>window.__xss=1</script><img src=x onerror=window.__xss=2>'
    xss_err = '<img src=x onerror="window.__xss=3">'

    _load_html(
        ui_page,
        init_script="""
        window.__savedCalls = [];
        window.orca = {
          getConfig: () => ({ profile: "" }),
          saveConfig: (cfg) => {
            window.__savedCalls.push(cfg);
            return true;
          },
        };
        """,
        html=render_config_ui_html([xss_name], error_message=xss_err),
    )

    assert ui_page.evaluate("window.__xss === undefined")
    assert ui_page.locator("#alertBox").text_content() == xss_err

    option_texts = ui_page.locator("#profileSelect option").all_text_contents()
    assert xss_name in option_texts

    ui_page.select_option("#profileSelect", xss_name)
    ui_page.click("#saveButton")
    assert ui_page.evaluate("window.__savedCalls") == [{"profile": xss_name}]
    assert ui_page.evaluate("window.__xss === undefined")


# ---------------------------------------------------------------------------
# SkewShiftPage (src/skewshift/ui/page.html) tests (Slice 3 / PR #17)
# ---------------------------------------------------------------------------


def _load_calibration_page(ui_page: Any) -> None:
    path = _calibration_page_path()
    if not path.is_file():
        pytest.skip("Slice 3 src/skewshift/ui/page.html is not on this branch yet")
    _load_html(
        ui_page,
        init_script="""
        window.__bridgeLog = [];
        window.__handlers = [];
        window.__clipboard = [];
        window.orca = {
          onMessage: (cb) => {
            window.__bridgeLog.push("onMessage");
            window.__handlers.push(cb);
          },
          postMessage: (msg) => {
            window.__bridgeLog.push(msg);
          },
        };
        window.__deliver = (msg) => {
          for (const cb of window.__handlers) {
            cb(JSON.parse(JSON.stringify(msg)));
          }
        };
        Object.defineProperty(navigator, "clipboard", {
          configurable: true,
          value: {
            writeText: async (text) => {
              window.__clipboard.push(text);
            },
          },
        });
        """,
        html=path.read_text(encoding="utf-8"),
    )


def test_calibration_page_ready_sync_live_preview_and_crud(ui_page: Any) -> None:
    _load_calibration_page(ui_page)

    # Registration order check: onMessage before postMessage({ type: "ready" })
    bridge_log = ui_page.evaluate("window.__bridgeLog")
    assert bridge_log[0] == "onMessage"
    assert bridge_log[1] == {"type": "ready"}

    # Deliver initial state_sync with one existing profile including HTML-special chars
    xss_name = 'X1C <Test> "01"'
    ui_page.evaluate(
        """(payload) => window.__deliver(payload)""",
        {
            "type": "state_sync",
            "global_settings": {
                "arc_tolerance_mm": 0.02,
                "arc_min_segment_mm": 0.08,
                "out_of_bounds_policy": "log",
                "allow_firmware_skew_coexistence": True,
            },
            "profiles": {
                xss_name: {
                    "input_mode": "angle",
                    "measurements": {
                        "xy": {"ac": None, "bd": None, "ad": None},
                        "xz": {"ac": None, "bd": None, "ad": None},
                        "yz": {"ac": None, "bd": None, "ad": None},
                    },
                    "angles_deg": {"xy": 0.15, "xz": None, "yz": None},
                    "factors": {
                        "s_xy": compute_skew_from_angle(0.15),
                        "s_xz": 0.0,
                        "s_yz": 0.0,
                    },
                }
            },
            "stl_paths": None,
        },
    )
    assert ui_page.evaluate("window.__xss === undefined")
    assert ui_page.locator("#profileList .profile-select-btn").all_text_contents() == [xss_name]
    assert ui_page.locator("#arcTolInput").input_value() == "0.02"
    assert ui_page.locator("#oobLog").is_checked()
    assert ui_page.locator("#coexistCheck").is_checked()

    # Load existing profile into form, verify live preview math matches Python
    ui_page.click("#profileList .profile-select-btn")
    assert ui_page.locator("#profileNameInput").input_value() == xss_name
    assert ui_page.locator("#modeAngle").is_checked()
    xy_preview = ui_page.locator(".plane-box").nth(0).locator(".preview-line").text_content()
    expected_s = compute_skew_from_angle(0.15)
    assert f"s_xy = {expected_s:.6f}" in xy_preview

    # Switch to New Profile and verify Diagonal client-side preview + impossible triangle validation
    ui_page.click("#newProfileBtn")
    ui_page.fill("#profileNameInput", "Voron-Diag")
    ui_page.fill("#plane-xy-ac", "141.52")
    ui_page.fill("#plane-xy-bd", "141.30")
    ui_page.fill("#plane-xy-ad", "100.01")
    ui_page.locator("#plane-xy-ad").blur()

    diag_preview = ui_page.locator(".plane-box").nth(0).locator(".preview-line").text_content()
    expected_diag_s = compute_skew_from_diagonals(141.52, 141.30, 100.01)
    assert f"s_xy = {expected_diag_s:.6f}" in diag_preview

    # Out-of-range diagonal blocks submit cleanly before postMessage
    ui_page.fill("#plane-xz-ac", "141.5")
    ui_page.fill("#plane-xz-bd", "14.15")
    ui_page.fill("#plane-xz-ad", "100.0")
    ui_page.locator("#plane-xz-ad").blur()
    before_len = len(ui_page.evaluate("window.__bridgeLog"))
    ui_page.click("#saveProfileBtn")
    assert len(ui_page.evaluate("window.__bridgeLog")) == before_len
    assert ui_page.locator("#errorBanner").is_visible()

    # Clear XZ fields and submit valid Voron-Diag profile
    ui_page.fill("#plane-xz-ac", "")
    ui_page.fill("#plane-xz-bd", "")
    ui_page.fill("#plane-xz-ad", "")
    ui_page.locator("#plane-xz-ad").blur()
    ui_page.click("#saveProfileBtn")

    last_msg = ui_page.evaluate("window.__bridgeLog.at(-1)")
    assert last_msg["type"] == "save_profile"
    assert last_msg["name"] == "Voron-Diag"
    assert last_msg["previous_name"] is None
    assert last_msg["profile"]["input_mode"] == "diagonal"
    assert math.isclose(last_msg["profile"]["measurements"]["xy"]["ac"], 141.52)

    # Inline Delete -> Cancel leaves profile untouched; Delete -> Confirm posts delete_profile
    ui_page.click('#profileList button:has-text("Delete")')
    ui_page.click('#profileList button:has-text("Cancel")')
    assert ui_page.evaluate("window.__bridgeLog.at(-1)")["type"] == "save_profile"

    ui_page.click('#profileList button:has-text("Delete")')
    ui_page.click('#profileList button:has-text("Confirm")')
    assert ui_page.evaluate("window.__bridgeLog.at(-1)") == {
        "type": "delete_profile",
        "name": xss_name,
    }

    # Global settings save
    ui_page.fill("#arcTolInput", "0.015")
    ui_page.check("#oobError")
    ui_page.uncheck("#coexistCheck")
    ui_page.click("#saveSettingsBtn")
    assert ui_page.evaluate("window.__bridgeLog.at(-1)") == {
        "type": "save_global_settings",
        "global_settings": {
            "arc_tolerance_mm": 0.015,
            "arc_min_segment_mm": 0.08,
            "out_of_bounds_policy": "error",
            "allow_firmware_skew_coexistence": False,
        },
    }

    # Export STLs and copy path
    ui_page.click("#exportStlsBtn")
    assert ui_page.evaluate("window.__bridgeLog.at(-1)") == {"type": "export_calibration_stls"}
    ui_page.evaluate(
        """() => window.__deliver({
          type: "calibration_stls_ready",
          stl_paths: {
            xy: "/tmp/calibration_xy_100mm.stl",
            xz: "/tmp/calibration_xz_100mm.stl",
            yz: "/tmp/calibration_yz_100mm.stl",
          },
        })"""
    )
    copy_buttons = ui_page.locator('#stlGrid button:has-text("Copy Path")')
    assert copy_buttons.count() == 3
    copy_buttons.first.click()
    assert ui_page.evaluate("window.__clipboard") == ["/tmp/calibration_xy_100mm.stl"]


def test_calibration_page_failed_rename_retry_preserves_original_selected_profile(
    ui_page: Any,
) -> None:
    _load_calibration_page(ui_page)

    ui_page.evaluate(
        """() => window.__deliver({
          type: "state_sync",
          global_settings: {
            arc_tolerance_mm: 0.01,
            arc_min_segment_mm: 0.05,
            out_of_bounds_policy: "error",
            allow_firmware_skew_coexistence: false,
          },
          profiles: {
            "Printer-A": {
              input_mode: "tangent",
              measurements: { xy: {}, xz: {}, yz: {} },
              angles_deg: { xy: null, xz: null, yz: null },
              factors: { s_xy: 0.001, s_xz: 0.0, s_yz: 0.0 },
            },
            "Printer-B": {
              input_mode: "tangent",
              measurements: { xy: {}, xz: {}, yz: {} },
              angles_deg: { xy: null, xz: null, yz: null },
              factors: { s_xy: 0.002, s_xz: 0.0, s_yz: 0.0 },
            },
          },
          stl_paths: null,
        })"""
    )

    ui_page.click('#profileList button:has-text("Printer-A")')
    ui_page.fill("#profileNameInput", "Printer-B")
    ui_page.click("#saveProfileBtn")

    attempt1 = ui_page.evaluate("window.__bridgeLog.at(-1)")
    assert attempt1["type"] == "save_profile"
    assert attempt1["name"] == "Printer-B"
    assert attempt1["previous_name"] == "Printer-A"

    # Simulate Python rejecting rename onto existing Printer-B.
    ui_page.evaluate(
        """() => window.__deliver({
          type: "error",
          code: "validation_error",
          message: "Profile 'Printer-B' already exists",
          field: "name",
        })"""
    )
    assert ui_page.locator("#profileNameInput").get_attribute("aria-invalid") == "true"
    assert ui_page.evaluate("document.activeElement.id") == "profileNameInput"

    # Retry with a free name: previous_name must STILL be Printer-A (not Printer-B).
    ui_page.fill("#profileNameInput", "Printer-A2")
    ui_page.click("#saveProfileBtn")

    attempt2 = ui_page.evaluate("window.__bridgeLog.at(-1)")
    assert attempt2["type"] == "save_profile"
    assert attempt2["name"] == "Printer-A2"
    assert attempt2["previous_name"] == "Printer-A"


def test_calibration_page_new_profile_collision_blocked_and_settings_validation(
    ui_page: Any,
) -> None:
    _load_calibration_page(ui_page)

    ui_page.evaluate(
        """() => window.__deliver({
          type: "state_sync",
          global_settings: {
            arc_tolerance_mm: 0.01,
            arc_min_segment_mm: 0.05,
            out_of_bounds_policy: "error",
            allow_firmware_skew_coexistence: false,
          },
          profiles: {
            "Printer-B": {
              input_mode: "tangent",
              measurements: { xy: {}, xz: {}, yz: {} },
              angles_deg: { xy: null, xz: null, yz: null },
              factors: { s_xy: 0.002, s_xz: 0.0, s_yz: 0.0 },
            },
          },
          stl_paths: null,
        })"""
    )

    # Creating a new profile with an existing name must be blocked client-side.
    ui_page.click("#newProfileBtn")
    ui_page.fill("#profileNameInput", "Printer-B")
    before_len = len(ui_page.evaluate("window.__bridgeLog"))
    ui_page.click("#saveProfileBtn")
    assert len(ui_page.evaluate("window.__bridgeLog")) == before_len
    assert ui_page.locator("#errorBanner").is_visible()
    assert ui_page.locator("#profileNameInput").get_attribute("aria-invalid") == "true"

    # Empty or out-of-range settings must be blocked before IPC.
    ui_page.fill("#arcTolInput", "")
    ui_page.click("#saveSettingsBtn")
    assert len(ui_page.evaluate("window.__bridgeLog")) == before_len
    assert ui_page.locator("#arcTolInput").get_attribute("aria-invalid") == "true"
    assert ui_page.evaluate("document.activeElement.id") == "arcTolInput"

    ui_page.fill("#arcTolInput", "0.9")
    ui_page.click("#saveSettingsBtn")
    assert len(ui_page.evaluate("window.__bridgeLog")) == before_len
    assert ui_page.locator("#arcTolInput").get_attribute("aria-invalid") == "true"

    ui_page.fill("#arcTolInput", "0.02")
    ui_page.fill("#arcMinSegInput", "0.001")
    ui_page.click("#saveSettingsBtn")
    assert len(ui_page.evaluate("window.__bridgeLog")) == before_len
    assert ui_page.locator("#arcMinSegInput").get_attribute("aria-invalid") == "true"
    assert ui_page.evaluate("document.activeElement.id") == "arcMinSegInput"

    # Server error with field='arc_tolerance_mm' marks input invalid and focuses it.
    ui_page.evaluate(
        """() => window.__deliver({
          type: "error",
          code: "validation_error",
          message: "arc_tolerance_mm out of range",
          field: "arc_tolerance_mm",
        })"""
    )
    assert ui_page.locator("#arcTolInput").get_attribute("aria-invalid") == "true"
    assert ui_page.evaluate("document.activeElement.id") == "arcTolInput"
