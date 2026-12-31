"""Unit tests for `scripts/preview_ui.py` local browser preview generator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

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


def test_build_preview_html_forwards_profiles_map_and_coexistence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_render(
        profile_names: list[str],
        *,
        profiles_map: dict[str, dict[str, Any]] | None = None,
        allow_firmware_skew_coexistence: bool = False,
    ) -> str:
        captured["profile_names"] = profile_names
        captured["profiles_map"] = profiles_map
        captured["allow_firmware_skew_coexistence"] = allow_firmware_skew_coexistence
        return '<html lang="en"><head><style>.orig{}</style></head><body></body></html>'

    monkeypatch.setattr(preview_ui, "render_config_ui_html", fake_render)

    store = preview_ui.default_demo_store()
    store["global_settings"]["allow_firmware_skew_coexistence"] = True
    store["profiles"]["Minimal"] = {}

    html = preview_ui.build_preview_html(
        view="config",
        theme="dark",
        store_data=store,
        selected="X1C-Demo",
    )

    assert captured["profile_names"] == ["Minimal", "Voron-2.4", "X1C-Demo"]
    assert captured["allow_firmware_skew_coexistence"] is True
    assert captured["profiles_map"] == {
        "Minimal": {
            "factors": {"s_xy": 0.0, "s_xz": 0.0, "s_yz": 0.0},
            "updated_at": "",
        },
        "Voron-2.4": {
            "factors": {"s_xy": 0.002094, "s_xz": -0.000873, "s_yz": 0.0},
            "updated_at": "2026-12-16T00:00:00Z",
        },
        "X1C-Demo": {
            "factors": {"s_xy": 0.001414, "s_xz": 0.0, "s_yz": 0.0},
            "updated_at": "2026-12-16T00:00:00Z",
        },
    }
    assert "<style>.orig{}</style>" in html
    assert '<style id="preview-theme-override">' in html
    assert html.index('<style id="preview-theme-override">') < html.index("</head>")

    store["global_settings"]["allow_firmware_skew_coexistence"] = False
    html_no_theme = preview_ui.build_preview_html(
        view="config",
        theme=None,
        store_data=store,
    )
    assert captured["allow_firmware_skew_coexistence"] is False
    assert "preview-theme-override" not in html_no_theme
    assert "data-orca-theme=" not in html_no_theme
    assert "const configuredTheme = null;" in html_no_theme


def test_build_preview_html_theme_override_and_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValueError, match="Unsupported --scope"):
        preview_ui.build_preview_html(view="config", scope="invalid")

    with pytest.raises(ValueError, match="Unsupported --view"):
        preview_ui.build_preview_html(view="unknown")

    for theme in ("light", "dark"):
        html = preview_ui.build_preview_html(view="config", theme=theme)
        assert f'data-orca-theme="{theme}"' in html
        assert '<style id="preview-theme-override">' in html
        assert html.index('<style id="preview-theme-override">') < html.index("</head>")
        assert f'const configuredTheme = "{theme}";' in html

    monkeypatch.setattr(
        preview_ui,
        "render_config_ui_html",
        lambda *_a, **_kw: '<html lang="en"><body></body></html>',
    )
    with pytest.raises(RuntimeError, match="</head>"):
        preview_ui.build_preview_html(view="config", theme="light")

    monkeypatch.setattr(
        preview_ui,
        "render_config_ui_html",
        lambda *_a, **_kw: "<html><head></head><body></body></html>",
    )
    with pytest.raises(RuntimeError, match='<html lang="en">'):
        preview_ui.build_preview_html(view="config", theme="dark")


def test_build_preview_html_config_nightly_mock_bridge_contract() -> None:
    html = preview_ui.build_preview_html(
        view="config",
        theme="light",
        selected="Voron-2.4",
        scope="preset",
        read_only=True,
        has_preset_override=True,
    )
    for token in (
        "getConfig",
        "getContext",
        "onConfig",
        "onTheme",
        "saveConfig",
        "restoreDefaults",
        "setTimeout",
        "clearTimeout",
        "hasPresetOverride",
        "readOnly",
        "scope",
        "window.__previewSavedConfig",
        "window.__previewRestoredDefaults",
        "return undefined;",
        "matchMedia",
    ):
        assert token in html
    assert '"scope": "preset"' in html
    assert '"readOnly": true' in html
    assert '"hasPresetOverride": true' in html


def test_config_mock_bridge_coalesces_back_to_back_notifications() -> None:
    import re
    import shutil
    import subprocess

    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node not installed")

    html = preview_ui.build_preview_html(
        view="config",
        theme="dark",
        selected="X1C-Demo",
        scope="preset",
        read_only=False,
        has_preset_override=False,
    )
    scripts = re.findall(r"<script>([\s\S]*?)</script>", html)
    bridge_js = next(s for s in scripts if "window.orca" in s and "restoreDefaults" in s)
    harness = f"""
const window = {{ matchMedia: () => ({{ matches: false }}) }};
{bridge_js}
const cfgEvents = [];
const themeEvents = [];
window.orca.onConfig((payload) => cfgEvents.push({{ payload, ctx: window.orca.getContext() }}));
window.orca.onTheme((t) => themeEvents.push(t));
if (cfgEvents.length !== 1 || JSON.parse(cfgEvents[0].payload).profile !== "X1C-Demo") {{
  throw new Error("Expected synchronous initial onConfig");
}}
if (themeEvents.length !== 1 || themeEvents[0] !== "dark") {{
  throw new Error("Expected synchronous initial onTheme");
}}
const r1 = window.orca.saveConfig({{ profile: "Voron-2.4" }});
if (window.orca.getContext().hasPresetOverride !== true) {{
  throw new Error("Expected saveConfig to set hasPresetOverride=true");
}}
const r2 = window.orca.restoreDefaults();
if (window.orca.getContext().hasPresetOverride !== false) {{
  throw new Error("Expected restoreDefaults to clear hasPresetOverride=false");
}}
if (cfgEvents.length !== 1) {{
  throw new Error("Expected async notification, got synchronous count " + cfgEvents.length);
}}
if (r1 !== undefined || r2 !== undefined) {{
  throw new Error("Expected undefined fire-and-forget returns");
}}
setTimeout(() => {{
  if (cfgEvents.length !== 2) {{
    throw new Error("Expected coalesced single async notification, got " + cfgEvents.length);
  }}
  if (JSON.parse(cfgEvents[1].payload).profile !== "") {{
    throw new Error("Expected final restored profile '', got " + cfgEvents[1].payload);
  }}
  if (cfgEvents[1].ctx.hasPresetOverride !== false) {{
    throw new Error("Expected hasPresetOverride=false matching final state");
  }}
  console.log("COALESCE_OK");
}}, 20);
"""
    proc = subprocess.run([node_bin, "-e", harness], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert "COALESCE_OK" in proc.stdout


def test_main_cli_scope_read_only_and_preset_override_flags(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out_cfg = tmp_path / "preset.html"
    rc = preview_ui.main(
        [
            "--view",
            "config",
            "--scope",
            "preset",
            "--read-only",
            "--has-preset-override",
            "--selected",
            "X1C-Demo",
            "--no-open",
            "--out",
            str(out_cfg),
        ]
    )
    assert rc == 0
    assert str(out_cfg) in capsys.readouterr().out
    html = out_cfg.read_text(encoding="utf-8")
    assert '"scope": "preset"' in html
    assert '"readOnly": true' in html
    assert '"hasPresetOverride": true' in html
    assert '"X1C-Demo"' in html

    assert preview_ui.main(["--view", "config", "--scope", "bad", "--no-open"]) == 2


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
