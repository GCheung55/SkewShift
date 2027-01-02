"""Headless Chromium E2E tests for SkewShift CUJs 1-5."""

from __future__ import annotations

import json
import math
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from skewshift.math_skew import compute_skew_from_angle, compute_skew_from_diagonals
from skewshift.skew_pipeline import render_config_ui_html

pytestmark = pytest.mark.ui

_LOCAL_URL = "https://skewshift.local/index.html"
_DEFAULT_PAGE_HTML = Path(__file__).resolve().parents[1] / "src" / "skewshift" / "ui" / "page.html"

_SAMPLE_PROFILES_MAP: dict[str, dict[str, Any]] = {
    "Alpha": {
        "factors": {"s_xy": 0.001556, "s_xz": 0.0, "s_yz": 0.0},
        "updated_at": "2026-12-16T00:00:00Z",
    },
    "Beta": {
        "factors": {"s_xy": 0.002, "s_xz": -0.001, "s_yz": 0.0005},
        "updated_at": "2026-12-16T00:00:00Z",
    },
}

_PAGE_INIT_SCRIPT = """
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
"""

_DEFAULT_SETTINGS: dict[str, Any] = {
    "arc_tolerance_mm": 0.01,
    "arc_min_segment_mm": 0.05,
    "out_of_bounds_policy": "error",
    "allow_firmware_skew_coexistence": False,
}


def _expect(target: Any) -> Any:
    from playwright.sync_api import expect

    return expect(target)


def _calibration_page_path() -> Path:
    override = os.environ.get("SKEWSHIFT_TEST_PAGE_HTML")
    return Path(override) if override else _DEFAULT_PAGE_HTML


def _read_page_html() -> str:
    path = _calibration_page_path()
    if not path.is_file():
        pytest.skip("Compiled src/skewshift/ui/page.html is not present")
    return path.read_text(encoding="utf-8")


def _apply_theme(html: str, theme: str) -> str:
    target = '<html lang="en">'
    assert target in html
    return html.replace(target, f'<html lang="en" data-orca-theme="{theme}">', 1)


def _load_html(ui_page: Any, *, init_script: str, html: str) -> None:
    """Serve `html` over local origin, aborting all outbound requests."""
    ui_page.unroute_all(behavior="ignoreErrors")

    def _route_handler(route: Any) -> None:
        if route.request.url == _LOCAL_URL:
            route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)
        else:
            route.abort()

    ui_page.route("**/*", _route_handler)
    ui_page.add_init_script(init_script)
    ui_page.goto(_LOCAL_URL, wait_until="domcontentloaded")


def _load_calibration_page(ui_page: Any) -> None:
    _load_html(ui_page, init_script=_PAGE_INIT_SCRIPT, html=_read_page_html())


def _deliver_state_sync(
    ui_page: Any,
    profiles: dict[str, dict[str, Any]],
    global_settings: dict[str, Any] | None = None,
    stl_paths: dict[str, str] | None = None,
) -> None:
    ui_page.evaluate(
        "(payload) => window.__deliver(payload)",
        {
            "type": "state_sync",
            "global_settings": global_settings or _DEFAULT_SETTINGS,
            "profiles": profiles,
            "stl_paths": stl_paths,
        },
    )


def _select_radix_option(ui_page: Any, trigger: Any, option_text: str) -> None:
    trigger.click()
    content = ui_page.locator('[data-slot="select-content"]')
    content.wait_for(state="visible")
    content.get_by_role("option", name=option_text, exact=True).click()
    content.wait_for(state="hidden")


def _make_config_async_init_script(
    *,
    profile: str,
    scope: str,
    read_only: bool = False,
    has_preset_override: bool = False,
) -> str:
    cfg_json = json.dumps({"profile": profile})
    ctx_json = json.dumps(
        {
            "scope": scope,
            "readOnly": read_only,
            "hasPresetOverride": has_preset_override,
        }
    )
    return f"""
    window.__cfg = {cfg_json};
    window.__ctx = {ctx_json};
    window.__savedCalls = [];
    window.__restoreCalls = 0;
    window.__configListeners = [];
    window.__emitConfig = (cfg, nextCtx) => {{
      window.__cfg = cfg;
      if (nextCtx) {{
        window.__ctx = nextCtx;
      }}
      for (const cb of window.__configListeners) {{
        cb(window.__cfg);
      }}
    }};
    window.orca = {{
      getConfig: () => window.__cfg,
      getContext: () => ({{ ...window.__ctx }}),
      onConfig: (cb) => {{
        window.__configListeners.push(cb);
      }},
      saveConfig: (cfg) => {{
        window.__savedCalls.push(cfg);
        return undefined;
      }},
      restoreDefaults: () => {{
        window.__restoreCalls += 1;
        return undefined;
      }},
    }};
    """


def _make_tangent_profile(
    s_xy: float = 0.0, s_xz: float = 0.0, s_yz: float = 0.0
) -> dict[str, Any]:
    return {
        "input_mode": "tangent",
        "measurements": {
            "xy": {"ac": None, "bd": None, "ad": None},
            "xz": {"ac": None, "bd": None, "ad": None},
            "yz": {"ac": None, "bd": None, "ad": None},
        },
        "angles_deg": {"xy": None, "xz": None, "yz": None},
        "factors": {"s_xy": s_xy, "s_xz": s_xz, "s_yz": s_yz},
        "updated_at": "2026-12-16T00:00:00Z",
    }


@contextmanager
def _tracked_page(
    browser: Any,
    *,
    viewport: dict[str, int] | None = None,
) -> Iterator[Any]:
    kwargs: dict[str, Any] = {}
    if viewport is not None:
        kwargs["viewport"] = viewport
    page = browser.new_page(**kwargs)
    page_errors: list[str] = []
    console_errors: list[str] = []
    page.on("pageerror", lambda err: page_errors.append(str(err)))
    page.on(
        "console",
        lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
    )
    try:
        yield page
    finally:
        page.close()
    assert page_errors == [], f"Unexpected pageerror(s): {page_errors}"
    assert console_errors == [], f"Unexpected console error(s): {console_errors}"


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
    with _tracked_page(browser) as page:
        yield page


# ---------------------------------------------------------------------------
# CUJ 1: Calibration & Model Selection + Guide Jump
# ---------------------------------------------------------------------------


def test_cuj1_calibration_models_stl_paths_preview_save_and_guide_jump(ui_page: Any) -> None:
    _load_calibration_page(ui_page)

    # Registration order: onMessage registered strictly BEFORE postMessage({ type: "ready" }).
    bridge_log = ui_page.evaluate("window.__bridgeLog")
    assert bridge_log[0] == "onMessage"
    assert bridge_log[1] == {"type": "ready"}

    _deliver_state_sync(ui_page, profiles={})

    # 4 horizontal tab triggers and zero <aside> sidebar on Calibrate tab.
    tabs = ui_page.get_by_role("tab")
    assert tabs.all_text_contents() == [
        "Calibrate & Models",
        "Profiles",
        "Firmware Commands",
        "Guide / How-To",
    ]
    assert ui_page.locator("aside").count() == 0

    # Switching calibration models toggles visible plane inputs while preserving hidden values.
    assert ui_page.get_by_test_id("plane-inputs-xy").is_visible()
    assert ui_page.get_by_test_id("plane-inputs-xz").count() == 0
    assert ui_page.get_by_test_id("plane-inputs-yz").count() == 0

    ui_page.fill("#calibrate-xy-ac", "141.52")
    ui_page.fill("#calibrate-xy-bd", "141.30")
    ui_page.fill("#calibrate-xy-ad", "100.01")

    ui_page.locator('button[data-model-id="xz_yz_guides"]').click()
    assert ui_page.get_by_test_id("plane-inputs-xy").count() == 0
    assert ui_page.get_by_test_id("plane-inputs-xz").is_visible()
    assert ui_page.get_by_test_id("plane-inputs-yz").is_visible()
    ui_page.fill("#calibrate-xz-ac", "141.5")
    ui_page.fill("#calibrate-xz-bd", "14.15")
    ui_page.fill("#calibrate-xz-ad", "100.0")

    ui_page.locator('button[data-model-id="full_3plane_block"]').click()
    assert ui_page.get_by_test_id("plane-inputs-xy").is_visible()
    assert ui_page.get_by_test_id("plane-inputs-xz").is_visible()
    assert ui_page.get_by_test_id("plane-inputs-yz").is_visible()
    assert ui_page.locator("#calibrate-xy-ac").input_value() == "141.52"
    assert ui_page.locator("#calibrate-xy-bd").input_value() == "141.30"
    assert ui_page.locator("#calibrate-xy-ad").input_value() == "100.01"
    assert ui_page.locator("#calibrate-xz-ac").input_value() == "141.5"

    # Invalid triangle blocks submit cleanly before postMessage.
    ui_page.fill("#calibrate-name", "Cal-Test")
    before_len = len(ui_page.evaluate("window.__bridgeLog"))
    ui_page.get_by_role("button", name="Save Profile").click()
    assert len(ui_page.evaluate("window.__bridgeLog")) == before_len
    assert ui_page.locator("#calibrate-xz-ac").get_attribute("aria-invalid") == "true"

    # Prepare STL paths and assert stl-path-row shows ONLY model.stlKeys.
    ui_page.get_by_role("button", name="Prepare STL Paths").click()
    assert ui_page.evaluate("window.__bridgeLog.at(-1)") == {"type": "export_calibration_stls"}
    stl_paths = {
        "xy": "/tmp/calibration_xy_100mm.stl",
        "xz": "/tmp/calibration_xz_100mm.stl",
        "yz": "/tmp/calibration_yz_100mm.stl",
    }
    ui_page.evaluate(
        "(paths) => window.__deliver({ type: 'calibration_stls_ready', stl_paths: paths })",
        stl_paths,
    )
    rows = ui_page.get_by_test_id("stl-path-row")
    _expect(rows).to_have_count(3)

    ui_page.locator('button[data-model-id="xz_yz_guides"]').click()
    _expect(rows).to_have_count(2)
    assert "calibration_xz_100mm.stl" in (rows.nth(0).locator("input").input_value())
    assert "calibration_yz_100mm.stl" in (rows.nth(1).locator("input").input_value())

    ui_page.locator('button[data-model-id="xy_frame"]').click()
    _expect(rows).to_have_count(1)
    assert rows.first.locator("input").input_value() == stl_paths["xy"]
    rows.first.get_by_role("button", name="Copy Path").click()
    ui_page.wait_for_function("window.__clipboard.length === 1")
    assert ui_page.evaluate("window.__clipboard") == [stl_paths["xy"]]

    # Diagonal live math preview matches Python compute_skew_from_diagonals.
    expected_s = compute_skew_from_diagonals(141.52, 141.30, 100.01)
    preview_text = ui_page.get_by_test_id("skew-preview-bar").text_content() or ""
    assert f"s_xy = {expected_s:+.6f}" in preview_text

    # Valid save sends ONLY enabled plane values (hidden invalid XZ is excluded).
    ui_page.get_by_role("button", name="Save Profile").click()
    save_msg = ui_page.evaluate("window.__bridgeLog.at(-1)")
    assert save_msg["type"] == "save_profile"
    assert save_msg["name"] == "Cal-Test"
    assert save_msg["previous_name"] is None
    assert save_msg["allow_overwrite"] is False
    assert save_msg["profile"]["input_mode"] == "diagonal"
    assert math.isclose(save_msg["profile"]["measurements"]["xy"]["ac"], 141.52)
    assert save_msg["profile"]["measurements"]["xz"] == {"ac": None, "bd": None, "ad": None}
    assert save_msg["profile"]["measurements"]["yz"] == {"ac": None, "bd": None, "ad": None}
    assert save_msg["profile"]["factors"]["s_xz"] == 0
    assert save_msg["profile"]["factors"]["s_yz"] == 0

    # Acknowledge save so draft resets to clean, then verify clean View guide jump.
    _deliver_state_sync(ui_page, profiles={"Cal-Test": save_msg["profile"]}, stl_paths=stl_paths)
    ui_page.locator('button[data-model-id="xz_yz_guides"]').click()
    ui_page.get_by_role("button", name="View guide").click()
    assert (
        ui_page.get_by_role("tab", name="Guide / How-To").get_attribute("aria-selected") == "true"
    )
    assert ui_page.locator("#calibrate-xz-yz button").first.get_attribute("aria-expanded") == "true"

    # Dirty View guide jump opens alertdialog; cancel keeps draft, confirm discards & opens target.
    ui_page.get_by_role("tab", name="Calibrate & Models").click()
    ui_page.locator('button[data-model-id="full_3plane_block"]').click()
    ui_page.fill("#calibrate-name", "Dirty-Draft")
    ui_page.get_by_role("button", name="View guide").click()

    dialog = ui_page.get_by_role("alertdialog")
    assert dialog.is_visible()
    dialog.get_by_role("button", name="Keep Editing").click()
    assert dialog.count() == 0
    assert (
        ui_page.get_by_role("tab", name="Calibrate & Models").get_attribute("aria-selected")
        == "true"
    )
    assert ui_page.locator("#calibrate-name").input_value() == "Dirty-Draft"

    ui_page.get_by_role("button", name="View guide").click()
    dialog = ui_page.get_by_role("alertdialog")
    assert dialog.is_visible()
    dialog.get_by_role("button", name="Discard & Switch").click()
    assert (
        ui_page.get_by_role("tab", name="Guide / How-To").get_attribute("aria-selected") == "true"
    )
    assert (
        ui_page.locator("#calibrate-3plane button").first.get_attribute("aria-expanded") == "true"
    )


# ---------------------------------------------------------------------------
# CUJ 2: Profiles CRUD, Dirty-State Dialogs, Sync Non-Clobbering, & Settings
# ---------------------------------------------------------------------------


def test_cuj2_profiles_crud_retry_dirty_dialogs_sync_and_settings(ui_page: Any) -> None:
    _load_calibration_page(ui_page)
    profiles = {
        "Printer-A": _make_tangent_profile(s_xy=0.001),
        "Printer-B": _make_tangent_profile(s_xy=0.002),
    }
    _deliver_state_sync(ui_page, profiles=profiles)

    ui_page.get_by_role("tab", name="Profiles").click()
    ui_page.locator('[role="option"][data-profile-name="Printer-A"]').click()
    assert ui_page.locator("#profiles-name").input_value() == "Printer-A"

    # Save as New Copy uses deterministic " (Copy)" suffix and never overwrites.
    ui_page.get_by_role("button", name="Save as New Copy").click()
    copy_msg = ui_page.evaluate("window.__bridgeLog.at(-1)")
    assert copy_msg["type"] == "save_profile"
    assert copy_msg["name"] == "Printer-A (Copy)"
    assert copy_msg["previous_name"] is None
    assert copy_msg["allow_overwrite"] is False
    profiles_with_copy = {**profiles, "Printer-A (Copy)": copy_msg["profile"]}
    _deliver_state_sync(ui_page, profiles=profiles_with_copy)

    # Duplicate name on + New Profile is blocked client-side before postMessage.
    ui_page.get_by_role("button", name="+ New Profile").click()
    ui_page.fill("#profiles-name", "Printer-B")
    before_len = len(ui_page.evaluate("window.__bridgeLog"))
    ui_page.get_by_role("button", name="Save Changes (Overwrite)").click()
    assert len(ui_page.evaluate("window.__bridgeLog")) == before_len
    assert ui_page.locator("#profiles-name").get_attribute("aria-invalid") == "true"

    # Select Printer-A (confirm discard of dirty new-profile draft).
    ui_page.locator('[role="option"][data-profile-name="Printer-A"]').click()
    ui_page.get_by_role("alertdialog").get_by_role("button", name="Discard Changes").click()

    # Failed server rename keeps aria-invalid, focuses name input, and preserves previous_name.
    ui_page.fill("#profiles-name", "Printer-ServerReject")
    ui_page.get_by_role("button", name="Save Changes (Overwrite)").click()
    attempt1 = ui_page.evaluate("window.__bridgeLog.at(-1)")
    assert attempt1["type"] == "save_profile"
    assert attempt1["name"] == "Printer-ServerReject"
    assert attempt1["previous_name"] == "Printer-A"
    assert attempt1["allow_overwrite"] is True

    ui_page.evaluate(
        """() => window.__deliver({
          type: "error",
          code: "validation_error",
          message: "Profile name rejected by server",
          field: "name",
        })"""
    )
    _expect(ui_page.locator("#profiles-name")).to_have_attribute("aria-invalid", "true")
    _expect(ui_page.locator("#profiles-name")).to_be_focused()

    ui_page.fill("#profiles-name", "Printer-A2")
    ui_page.get_by_role("button", name="Save Changes (Overwrite)").click()
    attempt2 = ui_page.evaluate("window.__bridgeLog.at(-1)")
    assert attempt2["type"] == "save_profile"
    assert attempt2["name"] == "Printer-A2"
    assert attempt2["previous_name"] == "Printer-A"
    assert attempt2["allow_overwrite"] is True
    profiles_after_rename = {
        "Printer-A2": attempt2["profile"],
        "Printer-B": profiles["Printer-B"],
    }
    _deliver_state_sync(ui_page, profiles=profiles_after_rename)
    _expect(ui_page.locator("#profiles-name")).to_have_value("Printer-A2")
    _expect(ui_page.get_by_role("button", name="Cancel (Reset)")).to_be_disabled()

    # Dirty-state AlertDialog on Cancel (Reset): cancel keeps draft, confirm restores.
    ui_page.fill("#profiles-name", "Dirty-Reset")
    _expect(ui_page.get_by_role("button", name="Cancel (Reset)")).to_be_enabled()
    ui_page.get_by_role("button", name="Cancel (Reset)").click()
    ui_page.get_by_role("alertdialog").get_by_role("button", name="Keep Editing").click()
    assert ui_page.locator("#profiles-name").input_value() == "Dirty-Reset"
    ui_page.get_by_role("button", name="Cancel (Reset)").click()
    ui_page.get_by_role("alertdialog").get_by_role("button", name="Discard Changes").click()
    assert ui_page.locator("#profiles-name").input_value() == "Printer-A2"

    # Dirty-state AlertDialog on profile switch: cancel keeps draft, confirm switches.
    ui_page.fill("#profiles-name", "Dirty-Switch")
    ui_page.locator('[role="option"][data-profile-name="Printer-B"]').click()
    ui_page.get_by_role("alertdialog").get_by_role("button", name="Keep Editing").click()
    assert ui_page.locator("#profiles-name").input_value() == "Dirty-Switch"
    ui_page.locator('[role="option"][data-profile-name="Printer-B"]').click()
    ui_page.get_by_role("alertdialog").get_by_role("button", name="Discard Changes").click()
    assert ui_page.locator("#profiles-name").input_value() == "Printer-B"

    # Dirty-state AlertDialog on tab switch: cancel keeps draft, confirm switches & discards.
    ui_page.fill("#profiles-name", "Dirty-Tab")
    ui_page.get_by_role("tab", name="Calibrate & Models").click()
    ui_page.get_by_role("alertdialog").get_by_role("button", name="Keep Editing").click()
    assert ui_page.get_by_role("tab", name="Profiles").get_attribute("aria-selected") == "true"
    assert ui_page.locator("#profiles-name").input_value() == "Dirty-Tab"

    # AdvancedGlobalSettingsAccordion is collapsed by default.
    accordion = ui_page.get_by_test_id("advanced-global-settings-accordion")
    acc_trigger = accordion.locator('[data-slot="accordion-trigger"]')
    assert acc_trigger.get_attribute("aria-expanded") == "false"

    # Expand and dirty global settings alongside dirty profile draft; sync must not clobber either.
    acc_trigger.click()
    _expect(acc_trigger).to_have_attribute("aria-expanded", "true")
    tol_input = accordion.get_by_role("spinbutton", name="arc_tolerance_mm")
    seg_input = accordion.get_by_role("spinbutton", name="arc_min_segment_mm")
    tol_input.fill("0.035")

    _deliver_state_sync(
        ui_page,
        profiles={**profiles_after_rename, "Printer-C": _make_tangent_profile(s_xy=0.003)},
        global_settings={**_DEFAULT_SETTINGS, "arc_tolerance_mm": 0.04},
    )
    _expect(ui_page.locator('[role="option"][data-profile-name="Printer-C"]')).to_be_visible()
    _expect(ui_page.locator("#profiles-name")).to_have_value("Dirty-Tab")
    _expect(tol_input).to_have_value("0.035")

    # Client-side validation for AdvancedGlobalSettingsAccordion bounds.
    before_len = len(ui_page.evaluate("window.__bridgeLog"))
    tol_input.fill("")
    accordion.get_by_role("button", name="Save Global Settings").click()
    assert len(ui_page.evaluate("window.__bridgeLog")) == before_len
    assert tol_input.get_attribute("aria-invalid") == "true"
    assert tol_input.evaluate("el => document.activeElement === el") is True

    tol_input.fill("0.9")
    accordion.get_by_role("button", name="Save Global Settings").click()
    assert len(ui_page.evaluate("window.__bridgeLog")) == before_len
    assert tol_input.get_attribute("aria-invalid") == "true"

    tol_input.fill("0.02")
    seg_input.fill("0.001")
    accordion.get_by_role("button", name="Save Global Settings").click()
    assert len(ui_page.evaluate("window.__bridgeLog")) == before_len
    assert seg_input.get_attribute("aria-invalid") == "true"
    assert seg_input.evaluate("el => document.activeElement === el") is True

    # Valid global settings save.
    seg_input.fill("0.08")
    _select_radix_option(
        ui_page, accordion.get_by_role("combobox", name="out_of_bounds_policy"), "log"
    )
    accordion.get_by_role("checkbox", name="allow_firmware_skew_coexistence").check()
    accordion.get_by_role("button", name="Save Global Settings").click()
    assert ui_page.evaluate("window.__bridgeLog.at(-1)") == {
        "type": "save_global_settings",
        "global_settings": {
            "arc_tolerance_mm": 0.02,
            "arc_min_segment_mm": 0.08,
            "out_of_bounds_policy": "log",
            "allow_firmware_skew_coexistence": True,
        },
    }

    # Collapse accordion, then server error with field='arc_tolerance_mm' auto-expands and focuses.
    acc_trigger.click()
    assert acc_trigger.get_attribute("aria-expanded") == "false"
    ui_page.evaluate(
        """() => window.__deliver({
          type: "error",
          code: "validation_error",
          message: "arc_tolerance_mm out of range",
          field: "arc_tolerance_mm",
        })"""
    )
    _expect(acc_trigger).to_have_attribute("aria-expanded", "true")
    _expect(tol_input).to_have_attribute("aria-invalid", "true")
    _expect(tol_input).to_be_focused()

    # Delete confirmation AlertDialog: cancel leaves untouched, confirm sends delete_profile.
    before_del_len = len(ui_page.evaluate("window.__bridgeLog"))
    ui_page.get_by_role("button", name="Delete").click()
    del_dialog = ui_page.get_by_role("alertdialog")
    assert del_dialog.is_visible()
    del_dialog.get_by_role("button", name="Cancel").click()
    assert len(ui_page.evaluate("window.__bridgeLog")) == before_del_len
    assert ui_page.locator('[role="option"][data-profile-name="Printer-B"]').is_visible()

    ui_page.get_by_role("button", name="Delete").click()
    ui_page.get_by_role("alertdialog").get_by_role("button", name="Delete Permanently").click()
    assert ui_page.evaluate("window.__bridgeLog.at(-1)") == {
        "type": "delete_profile",
        "name": "Printer-B",
    }

    # Confirm tab discard navigation works after making draft dirty again.
    ui_page.fill("#profiles-name", "Leave-Dirty")
    ui_page.get_by_role("tab", name="Calibrate & Models").click()
    ui_page.get_by_role("alertdialog").get_by_role("button", name="Discard & Switch").click()
    assert (
        ui_page.get_by_role("tab", name="Calibrate & Models").get_attribute("aria-selected")
        == "true"
    )


# ---------------------------------------------------------------------------
# CUJ 3: Firmware Commands & Guide / How-To
# ---------------------------------------------------------------------------


def test_cuj3_firmware_commands_and_guide_offline_contract(ui_page: Any) -> None:
    _load_calibration_page(ui_page)
    _deliver_state_sync(
        ui_page,
        profiles={
            "Angle-Rig": {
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
                "updated_at": "2026-12-16T00:00:00Z",
            }
        },
    )

    ui_page.get_by_role("tab", name="Firmware Commands").click()
    disclaimer = ui_page.get_by_test_id("firmware-risk-disclaimer")

    target_checks = [
        ("Klipper", "firmware-command-block", "SET_SKEW"),
        ("RepRapFirmware", "firmware-command-block", "M556"),
        ("Marlin", "firmware-command-block", "M852"),
        ("Bambu Lab", "firmware-manual-only-note", "M1005"),
    ]
    for target_name, test_id, expected_token in target_checks:
        ui_page.get_by_role("button", name=target_name, exact=True).click()
        assert disclaimer.is_visible()
        assert disclaimer.locator("button").count() == 0
        assert expected_token in (ui_page.get_by_test_id(test_id).text_content() or "")

    # Zero anchor/external links and read-only CopyableUrlRow on Firmware Commands.
    assert ui_page.locator("a").count() == 0
    assert ui_page.locator('[target="_blank"]').count() == 0
    fw_url_row = ui_page.locator('[data-slot="copyable-url-row"]').first
    fw_url_input = fw_url_row.locator("input[readonly]")
    assert fw_url_input.is_visible()
    expected_url = fw_url_input.input_value()
    fw_url_row.get_by_role("button", name="Copy URL").click()
    ui_page.wait_for_function("window.__clipboard.length === 1")
    assert ui_page.evaluate("window.__clipboard") == [expected_url]

    # Guide / How-To tab: zero anchor links, expected accordion sections, read-only docs rows.
    ui_page.get_by_role("tab", name="Guide / How-To").click()
    assert ui_page.locator("a").count() == 0
    assert ui_page.locator('[target="_blank"]').count() == 0

    for section_id, title_fragment in [
        ("calibrate-xy", "XY Frame"),
        ("calibrate-xz-yz", "XZ / YZ Guides"),
        ("calibrate-3plane", "Full 3-Plane Block"),
        ("profile-crud", "Profiles, Naming & Collision Rules"),
        ("preset-activation", "Activating SkewShift in Global & Preset Config"),
        ("double-compensation", "Double-Compensation Warning"),
        ("official-docs", "Official Firmware Documentation"),
    ]:
        trigger = ui_page.locator(f"#{section_id} button").first
        assert title_fragment in (trigger.text_content() or "")

    ui_page.locator("#official-docs button").first.click()
    assert ui_page.locator("#official-docs input[readonly]").count() >= 4


# ---------------------------------------------------------------------------
# CUJ 4: config.html Global, Preset, Read-Only, Missing, Corrupt, XSS, Fallback
# ---------------------------------------------------------------------------


def test_cuj4_config_global_async_save_and_coexistence(browser: Any, ui_page: Any) -> None:
    _load_html(
        ui_page,
        init_script=_make_config_async_init_script(profile="", scope="global"),
        html=render_config_ui_html(["Alpha", "Beta"], profiles_map=_SAMPLE_PROFILES_MAP),
    )

    trigger = ui_page.locator("#skewshift-profile-select")
    save_btn = ui_page.get_by_test_id("save-config-btn")
    assert ui_page.get_by_test_id("scope-badge").text_content() == "Global Configuration"

    # Dropdown change must NOT autosave until Save is clicked.
    _select_radix_option(ui_page, trigger, "Alpha")
    assert ui_page.evaluate("window.__savedCalls") == []
    assert ui_page.get_by_test_id("unsaved-badge").is_visible()
    assert "XY" in (ui_page.locator('[data-slot="plane-badges"]').text_content() or "")
    warning = ui_page.get_by_test_id("conflict-warning-alert")
    assert warning.is_visible()
    assert warning.locator("button").count() == 0
    assert "Disable Firmware Skew Compensation" in (warning.text_content() or "")

    # Reverting back to None clears unsaved indicator.
    _select_radix_option(ui_page, trigger, "None (Disabled)")
    assert ui_page.get_by_test_id("unsaved-badge").count() == 0
    assert ui_page.get_by_test_id("conflict-warning-alert").count() == 0

    # Nightly async saveConfig returning undefined tracks pending state until onConfig echo.
    _select_radix_option(ui_page, trigger, "Alpha")
    save_btn.click()
    assert ui_page.evaluate("window.__savedCalls") == [{"profile": "Alpha"}]
    assert save_btn.is_disabled()
    assert save_btn.text_content() == "Saving..."

    ui_page.evaluate("() => window.__emitConfig({ profile: 'Alpha' })")
    _expect(save_btn).to_have_text("Save")
    _expect(ui_page.get_by_test_id("unsaved-badge")).to_have_count(0)
    _expect(ui_page.locator('footer [role="status"]')).to_contain_text(
        "Configuration saved globally"
    )

    # Coexistence copy adapts when allow_firmware_skew_coexistence=True.
    with _tracked_page(browser) as page2:
        _load_html(
            page2,
            init_script=_make_config_async_init_script(profile="Alpha", scope="global"),
            html=render_config_ui_html(
                ["Alpha"],
                profiles_map=_SAMPLE_PROFILES_MAP,
                allow_firmware_skew_coexistence=True,
            ),
        )
        coexist_alert = page2.get_by_test_id("conflict-warning-alert")
        assert coexist_alert.is_visible()
        assert "Firmware Skew Coexistence Enabled" in (coexist_alert.text_content() or "")


def test_cuj4_config_preset_inherited_override_and_readonly(browser: Any) -> None:
    # Inheriting preset (hasPresetOverride=False): Reset disabled, warning visible.
    with _tracked_page(browser) as inherited_page:
        _load_html(
            inherited_page,
            init_script=_make_config_async_init_script(
                profile="Alpha",
                scope="preset",
                has_preset_override=False,
            ),
            html=render_config_ui_html(["Alpha", "Beta"], profiles_map=_SAMPLE_PROFILES_MAP),
        )
        assert "Global default: Alpha" in (
            inherited_page.locator("#skewshift-profile-select").text_content() or ""
        )
        assert inherited_page.get_by_test_id("reset-preset-override").is_disabled()
        assert inherited_page.get_by_test_id("conflict-warning-alert").is_visible()
        assert "XY" in (inherited_page.locator('[data-slot="plane-badges"]').text_content() or "")

    # Overridden preset (hasPresetOverride=True): Reset enabled and calls restoreDefaults().
    with _tracked_page(browser) as override_page:
        _load_html(
            override_page,
            init_script=_make_config_async_init_script(
                profile="Beta",
                scope="preset",
                has_preset_override=True,
            ),
            html=render_config_ui_html(["Alpha", "Beta"], profiles_map=_SAMPLE_PROFILES_MAP),
        )
        reset_btn = override_page.get_by_test_id("reset-preset-override")
        assert reset_btn.is_enabled()

        override_page.locator("#skewshift-profile-select").click()
        content = override_page.locator('[data-slot="select-content"]')
        content.wait_for(state="visible")
        assert content.get_by_role(
            "option",
            name="Inherit global default (reset preset override)",
            exact=True,
        ).is_visible()
        override_page.keyboard.press("Escape")
        content.wait_for(state="hidden")

        reset_btn.click()
        assert override_page.evaluate("window.__restoreCalls") == 1
        override_page.evaluate(
            """() => window.__emitConfig(
              { profile: "" },
              { scope: "preset", readOnly: false, hasPresetOverride: false }
            )"""
        )
        _expect(reset_btn).to_be_disabled()
        _expect(override_page.locator('footer [role="status"]')).to_contain_text(
            "Preset override reset to global default."
        )

    # Read-only preset: controls disabled, PlaneBadges and conflict warning remain visible.
    with _tracked_page(browser) as ro_page:
        _load_html(
            ro_page,
            init_script=_make_config_async_init_script(
                profile="Alpha",
                scope="preset",
                read_only=True,
                has_preset_override=True,
            ),
            html=render_config_ui_html(["Alpha", "Beta"], profiles_map=_SAMPLE_PROFILES_MAP),
        )
        assert ro_page.get_by_test_id("readonly-notice").is_visible()
        assert ro_page.locator("#skewshift-profile-select").is_disabled()
        assert ro_page.get_by_test_id("save-config-btn").is_disabled()
        assert ro_page.get_by_test_id("reset-preset-override").is_disabled()
        assert "XY" in (ro_page.locator('[data-slot="plane-badges"]').text_content() or "")
        assert ro_page.get_by_test_id("conflict-warning-alert").is_visible()


def test_cuj4_config_missing_corrupt_xss_and_fallback(browser: Any) -> None:
    # Missing/deleted profile marks dirty until saved and clears warning on save.
    with _tracked_page(browser) as missing_page:
        _load_html(
            missing_page,
            init_script="""
            window.__savedCalls = [];
            window.orca = {
              getConfig: () => ({ profile: "DeletedPrinter" }),
              getContext: () => ({ scope: "global", readOnly: false, hasPresetOverride: false }),
              saveConfig: (cfg) => {
                window.__savedCalls.push(cfg);
                return true;
              },
            };
            """,
            html=render_config_ui_html(["Alpha"], profiles_map=_SAMPLE_PROFILES_MAP),
        )
        alert = missing_page.get_by_test_id("missing-profile-alert")
        assert alert.is_visible()
        assert "DeletedPrinter" in (alert.text_content() or "")
        assert missing_page.get_by_test_id("unsaved-badge").is_visible()
        _select_radix_option(
            missing_page, missing_page.locator("#skewshift-profile-select"), "Alpha"
        )
        missing_page.get_by_test_id("save-config-btn").click()
        assert missing_page.evaluate("window.__savedCalls") == [{"profile": "Alpha"}]
        assert alert.count() == 0

    # Corrupt profiles.json displays alert and still allows saving None ({ profile: "" }).
    with _tracked_page(browser) as corrupt_page:
        _load_html(
            corrupt_page,
            init_script="""
            window.__savedCalls = [];
            window.orca = {
              getConfig: () => ({ profile: "" }),
              getContext: () => ({ scope: "global", readOnly: false, hasPresetOverride: false }),
              saveConfig: (cfg) => {
                window.__savedCalls.push(cfg);
                return true;
              },
            };
            """,
            html=render_config_ui_html([], error_message="Corrupt JSON in profiles.json"),
        )
        err_alert = corrupt_page.get_by_test_id("snapshot-error-alert")
        assert err_alert.is_visible()
        assert "Corrupt JSON in profiles.json" in (err_alert.text_content() or "")
        save_btn = corrupt_page.get_by_test_id("save-config-btn")
        assert save_btn.is_enabled()
        save_btn.click()
        assert corrupt_page.evaluate("window.__savedCalls") == [{"profile": ""}]

    # XSS payloads in profile name and error render strictly as inert text.
    xss_name = 'Evil"</script><script>window.__xss=1</script><img src=x onerror=window.__xss=2>'
    xss_err = '<img src=x onerror="window.__xss=3">'
    with _tracked_page(browser) as xss_page:
        _load_html(
            xss_page,
            init_script="""
            window.__savedCalls = [];
            window.orca = {
              getConfig: () => ({ profile: "" }),
              getContext: () => ({ scope: "global", readOnly: false, hasPresetOverride: false }),
              saveConfig: (cfg) => {
                window.__savedCalls.push(cfg);
                return true;
              },
            };
            """,
            html=render_config_ui_html([xss_name], error_message=xss_err),
        )
        assert xss_page.evaluate("window.__xss === undefined")
        assert xss_err in (xss_page.get_by_test_id("snapshot-error-alert").text_content() or "")
        _select_radix_option(xss_page, xss_page.locator("#skewshift-profile-select"), xss_name)
        xss_page.get_by_test_id("save-config-btn").click()
        assert xss_page.evaluate("window.__savedCalls") == [{"profile": xss_name}]
        assert xss_page.evaluate("window.__xss === undefined")

    # Scope-neutral fallback when window.orca.getContext is absent.
    with _tracked_page(browser) as fallback_page:
        _load_html(
            fallback_page,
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
            html=render_config_ui_html(["Alpha"], profiles_map=_SAMPLE_PROFILES_MAP),
        )
        assert fallback_page.get_by_test_id("scope-badge").text_content() == "SkewShift Profile"
        assert fallback_page.get_by_test_id("reset-preset-override").count() == 0
        footer_text = fallback_page.locator('footer [role="status"]').text_content() or ""
        assert "inherit" not in footer_text.lower()
        fallback_page.locator("#skewshift-profile-select").click()
        options_text = (
            fallback_page.locator('[data-slot="select-content"]')
            .get_by_role("option")
            .all_text_contents()
        )
        assert "None (Disabled)" in options_text
        assert all("Global default" not in text and "Inherit" not in text for text in options_text)


# ---------------------------------------------------------------------------
# CUJ 5: Light & Dark Theme Parity + 320px Narrow Viewport
# ---------------------------------------------------------------------------


def test_cuj5_theme_parity_and_narrow_viewport_overflow(browser: Any) -> None:
    page_html = _read_page_html()
    config_html = render_config_ui_html(
        ["Alpha", "Beta"],
        profiles_map=_SAMPLE_PROFILES_MAP,
    )

    page_backgrounds: dict[str, str] = {}
    config_backgrounds: dict[str, str] = {}
    for theme in ("light", "dark"):
        with _tracked_page(browser) as p_page:
            _load_html(p_page, init_script=_PAGE_INIT_SCRIPT, html=_apply_theme(page_html, theme))
            _deliver_state_sync(p_page, profiles={})
            page_backgrounds[theme] = p_page.evaluate(
                "getComputedStyle(document.body).backgroundColor"
            )

        with _tracked_page(browser) as c_page:
            _load_html(
                c_page,
                init_script=_make_config_async_init_script(profile="Beta", scope="preset"),
                html=_apply_theme(config_html, theme),
            )
            config_backgrounds[theme] = c_page.evaluate(
                "getComputedStyle(document.body).backgroundColor"
            )

    assert page_backgrounds["light"] != page_backgrounds["dark"]
    assert config_backgrounds["light"] != config_backgrounds["dark"]

    # Zero horizontal overflow at 320x640 viewport width on config.html.
    with _tracked_page(browser, viewport={"width": 320, "height": 640}) as narrow_page:
        _load_html(
            narrow_page,
            init_script=_make_config_async_init_script(
                profile="Beta",
                scope="preset",
                has_preset_override=True,
            ),
            html=_apply_theme(config_html, "dark"),
        )
        assert narrow_page.get_by_test_id("conflict-warning-alert").is_visible()
        no_overflow = narrow_page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        )
        assert no_overflow is True


def test_host_orca_plugin_defaults_disabled_without_breaking_theme_vars(browser: Any) -> None:
    theme_vars_style = (
        '<style id="orca-host-theme-vars">'
        ":root{"
        "--orca-bg:#1c1917;"
        "--orca-fg:#fafaf9;"
        "--orca-muted:#a8a29e;"
        "--orca-border:rgba(255,255,255,0.12);"
        "--orca-accent:#009688;"
        "--orca-accent-fg:#ffffff;"
        "--orca-font:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;"
        "}"
        ':root[data-orca-theme="dark"]{color-scheme:dark;}'
        ':root[data-orca-theme="light"]{color-scheme:light;}'
        "</style>\n"
    )
    plugin_defaults_style = (
        '<style id="orca-plugin-defaults">'
        "html,body{background:var(--orca-bg);color:var(--orca-fg);"
        "font-family:var(--orca-font);font-size:13px;}"
        "body{margin:0;}"
        "h1,h2,h3,h4,h5,h6{color:var(--orca-fg);font-weight:600;}"
        "a{color:var(--orca-accent);}"
        "hr{border:0;border-top:1px solid var(--orca-border);}"
        "button{font:inherit;color:var(--orca-accent-fg);background:var(--orca-accent);"
        "border:1px solid var(--orca-accent);border-radius:4px;padding:5px 14px;cursor:pointer;}"
        "button:hover{filter:brightness(1.1);}"
        "button:disabled{opacity:.5;cursor:default;}"
        "input,select,textarea{font:inherit;color:var(--orca-fg);"
        "background:var(--orca-bg);border:1px solid var(--orca-border);"
        "border-radius:4px;padding:4px 8px;}"
        "input:focus,select:focus,textarea:focus{outline:none;border-color:var(--orca-accent);}"
        "table{border-collapse:collapse;}"
        "th,td{text-align:left;padding:6px 10px;border-bottom:1px solid var(--orca-border);}"
        "th{color:var(--orca-muted);font-weight:600;}"
        "</style>\n"
    )

    def _inject_into_head(html: str, snippet: str) -> str:
        assert "</head>" in html
        return html.replace("</head>", snippet + "</head>", 1)

    def _styles(locator: Any, props: list[str]) -> dict[str, str]:
        return locator.evaluate(
            "(el, ps) => { const cs = getComputedStyle(el);"
            " return Object.fromEntries(ps.map(p => [p, cs[p]])); }",
            props,
        )

    teal = "rgb(0, 150, 136)"
    base_page_html = _apply_theme(_read_page_html(), "dark")

    # 1. Pre-present #orca-plugin-defaults injected into <head> before load.
    pre_page_html = _inject_into_head(base_page_html, theme_vars_style + plugin_defaults_style)
    with _tracked_page(browser) as p_page:
        _load_html(p_page, init_script=_PAGE_INIT_SCRIPT, html=pre_page_html)
        _deliver_state_sync(p_page, profiles={})

        tab_profiles = p_page.get_by_role("tab", name="Profiles")
        tab_calibrate = p_page.get_by_role("tab", name="Calibrate & Models")
        _expect(tab_profiles).to_be_visible()

        defaults_state = p_page.evaluate(
            """() => {
              const def = document.getElementById("orca-plugin-defaults");
              const vars = document.getElementById("orca-host-theme-vars");
              return {
                hasDefaults: def !== null,
                defaultsDisabled: def ? def.disabled : null,
                defaultsText: def ? def.textContent : null,
                varsDisabled: vars ? vars.disabled : null,
                accent: getComputedStyle(document.documentElement)
                  .getPropertyValue("--orca-accent").trim(),
              };
            }"""
        )
        assert defaults_state == {
            "hasDefaults": True,
            "defaultsDisabled": True,
            "defaultsText": "",
            "varsDisabled": False,
            "accent": "#009688",
        }

        assert _styles(tab_profiles, ["backgroundColor"])["backgroundColor"] == "rgba(0, 0, 0, 0)"
        cal_tab_styles = _styles(tab_calibrate, ["backgroundColor", "borderBottomWidth"])
        assert cal_tab_styles["backgroundColor"] == "rgba(0, 0, 0, 0)"
        assert cal_tab_styles["borderBottomWidth"] == "2px"

        for locator in (
            p_page.locator('button[data-model-id="xz_yz_guides"]'),
            p_page.get_by_role("button", name="Clear"),
            p_page.get_by_role("button", name="View guide"),
            p_page.get_by_role("button", name="Prepare STL Paths"),
        ):
            bg = _styles(locator, ["backgroundColor"])["backgroundColor"]
            assert bg != teal, f"Host CSS leaked onto {locator}: backgroundColor={bg}"

        selected_card = p_page.locator('button[data-model-id="xy_frame"]')
        assert _styles(selected_card, ["borderTopWidth"])["borderTopWidth"] == "2px"

        name_styles = _styles(p_page.locator("#calibrate-name"), ["borderTopWidth"])
        assert name_styles["borderTopWidth"] == "1px"

        ac_styles = _styles(
            p_page.locator("#calibrate-xy-ac"),
            ["borderTopWidth", "borderRightWidth", "borderTopRightRadius"],
        )
        assert ac_styles["borderTopWidth"] == "1px"
        assert ac_styles["borderRightWidth"] == "0px"
        assert ac_styles["borderTopRightRadius"] == "0px"

        # Guide / How-To AccordionTrigger must remain transparent with 0px border.
        p_page.get_by_role("tab", name="Guide / How-To").click()
        acc_trigger = p_page.locator("#calibrate-xy button").first
        _expect(acc_trigger).to_be_visible()
        acc_styles = _styles(acc_trigger, ["backgroundColor", "borderTopWidth"])
        assert acc_styles["backgroundColor"] == "rgba(0, 0, 0, 0)"
        assert acc_styles["borderTopWidth"] == "0px"

    # 2. Late-injected #orca-plugin-defaults inserted after initial load.
    late_page_html = _inject_into_head(base_page_html, theme_vars_style)
    with _tracked_page(browser) as late_page:
        _load_html(late_page, init_script=_PAGE_INIT_SCRIPT, html=late_page_html)
        _deliver_state_sync(late_page, profiles={})
        _expect(late_page.get_by_role("tab", name="Profiles")).to_be_visible()

        late_page.evaluate(
            "(css) => document.head.insertAdjacentHTML('beforeend', css)",
            plugin_defaults_style,
        )
        late_page.wait_for_function(
            """() => {
              const el = document.getElementById("orca-plugin-defaults");
              return el !== null && el.disabled === true && el.textContent === "";
            }"""
        )

        assert (
            _styles(late_page.get_by_role("tab", name="Profiles"), ["backgroundColor"])[
                "backgroundColor"
            ]
            == "rgba(0, 0, 0, 0)"
        )
        clear_bg = _styles(late_page.get_by_role("button", name="Clear"), ["backgroundColor"])[
            "backgroundColor"
        ]
        assert clear_bg != teal

    # 3. config.html receives only #orca-host-theme-vars (matching plugin-config-ui.js).
    config_html = _inject_into_head(
        _apply_theme(
            render_config_ui_html(["Alpha", "Beta"], profiles_map=_SAMPLE_PROFILES_MAP),
            "dark",
        ),
        theme_vars_style,
    )
    with _tracked_page(browser) as c_page:
        _load_html(
            c_page,
            init_script=_make_config_async_init_script(profile="Alpha", scope="global"),
            html=config_html,
        )
        trigger = c_page.locator("#skewshift-profile-select")
        _expect(trigger).to_be_visible()
        bg = trigger.evaluate("el => getComputedStyle(el).backgroundColor")
        assert bg != teal, f"Host CSS leaked onto select trigger: {bg}"
