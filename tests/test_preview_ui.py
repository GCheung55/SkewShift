"""Unit tests for `scripts/preview_ui.py` local browser preview generator."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts import preview_ui


def test_load_preview_profiles_handles_inline_file_and_errors(tmp_path: Path) -> None:
    inline = preview_ui.load_preview_profiles(
        json.dumps({"Printer-A": {"factors": {"s_xy": 0.001, "s_xz": 0.0, "s_yz": 0.0}}})
    )
    assert "Printer-A" in inline["profiles"]
    assert inline["global_settings"]["arc_tolerance_mm"] == 0.01

    cfg_file = tmp_path / "profiles.json"
    cfg_file.write_text(
        json.dumps(
            {
                "global_settings": {"out_of_bounds_policy": "log"},
                "profiles": {"Printer-B": {"factors": {"s_xy": 0.0, "s_xz": 0.0, "s_yz": 0.0}}},
            }
        ),
        encoding="utf-8-sig",
    )
    loaded = preview_ui.load_preview_profiles(str(cfg_file))
    assert loaded["global_settings"]["out_of_bounds_policy"] == "log"
    assert "Printer-B" in loaded["profiles"]

    with pytest.raises(ValueError, match="valid JSON"):
        preview_ui.load_preview_profiles("{bad json")

    with pytest.raises(ValueError, match="top-level object"):
        preview_ui.load_preview_profiles("[1, 2, 3]")


def test_build_preview_html_config_page_themes_and_script_escaping() -> None:
    store = preview_ui.default_demo_store()
    store["profiles"]['bad"</script><img src=x>'] = {
        "input_mode": "tangent",
        "measurements": {},
        "angles_deg": {},
        "factors": {"s_xy": 0.0, "s_xz": 0.0, "s_yz": 0.0},
    }

    cfg_html = preview_ui.build_preview_html(
        view="config",
        theme="dark",
        store_data=store,
        selected="X1C-Demo",
    )
    assert 'data-orca-theme="dark"' in cfg_html
    assert "window.orca" in cfg_html
    assert "saveConfig" in cfg_html
    assert "</script><img src=x>" not in cfg_html
    assert "\\u003c/script\\u003e" in cfg_html

    page_html = preview_ui.build_preview_html(
        view="page",
        theme="light",
        store_data=store,
    )
    assert 'data-orca-theme="light"' in page_html
    assert "export_calibration_stls" in page_html
    assert "window.orca" in page_html


def test_main_cli_writes_output_no_open_and_rejects_bad_profiles(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out_cfg = tmp_path / "cfg.html"
    rc_cfg = preview_ui.main(
        ["--view", "config", "--theme", "dark", "--no-open", "--out", str(out_cfg)]
    )
    assert rc_cfg == 0
    assert out_cfg.is_file()
    assert str(out_cfg) in capsys.readouterr().out

    out_page = tmp_path / "page.html"
    rc_page = preview_ui.main(
        ["--view", "page", "--theme", "light", "--no-open", "--out", str(out_page)]
    )
    assert rc_page == 0
    assert out_page.is_file()

    assert preview_ui.main(["--profiles", "{invalid", "--no-open"]) == 1
    assert "preview_ui error:" in capsys.readouterr().err


def test_preview_mock_bridge_script_computes_factors() -> None:
    html = preview_ui.build_preview_html(view="page", theme="dark")
    assert "computeMockFactors" in html
    assert "Math.tan" in html
    assert "cosAlpha" in html


@pytest.mark.ui
def test_preview_page_save_profile_computes_diagonal_and_angle_factors() -> None:
    sync_api = pytest.importorskip(
        "playwright.sync_api",
        reason="Install optional [ui] dependency to run browser tests",
    )
    html = preview_ui.build_preview_html(view="page", theme="dark")
    with sync_api.sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.route(
                "https://skewshift.local/preview.html",
                lambda route: route.fulfill(
                    status=200,
                    content_type="text/html; charset=utf-8",
                    body=html,
                ),
            )
            page.goto("https://skewshift.local/preview.html", wait_until="domcontentloaded")
            page.wait_for_selector('#profileList button:has-text("X1C-Demo")')

            # Save a diagonal profile and verify tangent factor is computed (not 0).
            page.click("#newProfileBtn")
            page.fill("#profileNameInput", "Diag-Calc")
            page.fill("#plane-xy-ac", "141.52")
            page.fill("#plane-xy-bd", "141.30")
            page.fill("#plane-xy-ad", "100.01")
            page.click("#saveProfileBtn")
            page.wait_for_selector('#profileList button:has-text("Diag-Calc")')
            page.click("#modeTangent")
            xy_tangent = float(page.locator("#plane-xy-tangent").input_value())
            assert xy_tangent == pytest.approx(0.001556, abs=1e-5)

            # Save an angle profile and verify tangent factor is computed.
            page.click("#newProfileBtn")
            page.fill("#profileNameInput", "Angle-Calc")
            page.click("#modeAngle")
            page.fill("#plane-xy-angle", "0.25")
            page.click("#saveProfileBtn")
            page.wait_for_selector('#profileList button:has-text("Angle-Calc")')
            page.click("#modeTangent")
            angle_tangent = float(page.locator("#plane-xy-tangent").input_value())
            assert angle_tangent == pytest.approx(0.004363, abs=1e-5)
        finally:
            browser.close()
