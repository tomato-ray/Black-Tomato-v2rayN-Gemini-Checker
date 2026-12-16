"""Automated unit and GUI smoke tests using synthetic fixtures only."""
import json
import os
import time
from pathlib import Path

from src.detector import evaluate_evidence, parse_gemini_wiz, parse_policies_country
from src.exporter import export_csv, export_json, export_passed_names
from src.geo_state import build_sub_region_info, normalize_us_state
from src.models import AppSettings, CheckResult, CheckStatus, DetectMode, NodeInfo
from src.storage import AppStorage
from src.v2rayn_reader import auto_detect_v2rayn_dir, is_us_node, load_nodes_from_v2rayn
from src.velocore_runner import build_isolated_velocore_config


def test_parse_gemini_wiz_and_policies():
    html = '<script>window.WIZ_global_data = {"vXmutd":"%.@.\\"US\\",\\"ZZ\\",\\"tok\\"]","rtQCxc":300};</script>'
    assert parse_gemini_wiz(html) == ("US", 300, None)
    assert parse_gemini_wiz("<html></html>")[0] is None
    assert parse_policies_country('<div>Country version: <span>China</span></div>') == ("China", "CN")
    assert parse_policies_country('<div>Country version: <span>United States</span></div>') == ("United States", "US")


def test_evaluate_evidence_rules():
    # HTTP 200 without region signals must never pass
    assert evaluate_evidence(200, "https://gemini.google.com/app", "", None, None, None, None)[0] == CheckStatus.UNCERTAIN
    # China geo-classified exit IP (both ZZ+CN and US+CN)
    assert evaluate_evidence(200, "https://gemini.google.com/app", "", "ZZ", -480, "China", "CN")[0] == CheckStatus.REGION_RESTRICTED
    assert evaluate_evidence(200, "https://gemini.google.com/app", "", "US", -480, "China", "CN")[0] == CheckStatus.REGION_RESTRICTED
    # ZZ with Policies=US passes
    assert evaluate_evidence(200, "https://gemini.google.com/app", "", "ZZ", 480, "United States", "US")[0] == CheckStatus.PASS
    # HK differs by standard vs strict_api mode
    assert evaluate_evidence(200, "https://gemini.google.com/app", "", "HK", -480, "Hong Kong", "HK", DetectMode.STANDARD.value)[0] == CheckStatus.PASS
    assert evaluate_evidence(200, "https://gemini.google.com/app", "", "HK", -480, "Hong Kong", "HK", DetectMode.STRICT_API.value)[0] == CheckStatus.REGION_RESTRICTED
    # Rate limit, risk block, and auth failure are never misclassified as region restriction
    assert evaluate_evidence(429, "https://gemini.google.com/app", "", None, None, None, None)[0] == CheckStatus.RATE_LIMITED
    assert evaluate_evidence(403, "https://gemini.google.com/app", "", None, None, None, None)[0] == CheckStatus.ACCESS_RESTRICTED
    assert evaluate_evidence(200, "https://www.google.com/sorry/index", "", None, None, None, None)[0] == CheckStatus.ACCESS_RESTRICTED
    assert evaluate_evidence(200, "https://gemini.google.com/app", "", "US", 300, "United States", "US", DetectMode.API_ENHANCED.value, api_status="AUTH_FAILED")[0] == CheckStatus.AUTH_FAILED


def test_us_state_and_timezone_crosscheck():
    assert normalize_us_state("CA", None) == ("CA", "California", "加州")
    assert normalize_us_state(None, "Virginia") == ("VA", "Virginia", "弗吉尼亚")

    ok_info = build_sub_region_info(True, 480, "US", "CA", "California", "Los Angeles", "Example ISP")
    assert ok_info["us_state_key"] == "加州 (CA)"
    assert ok_info["tz_consistent"] is True

    mis_info = build_sub_region_info(True, 300, "US", "CA", "California", "Los Angeles", "Example ISP")
    assert mis_info["tz_consistent"] is False
    assert "⚠Google:美东" in str(mis_info["sub_region_label"])


def test_us_node_matcher_and_config_builder():
    def _n(name: str) -> NodeInfo:
        return NodeInfo(name=name, protocol="masque", raw_velo_line=f"{name} = masque, 198.51.100.1, 443")

    assert is_us_node(_n("美国-01"))
    assert is_us_node(_n("US-West-02"))
    assert is_us_node(_n("🇺🇸 LA"))
    assert not is_us_node(_n("澳大利亚-01"))
    assert not is_us_node(_n("南美-01"))

    cfg = build_isolated_velocore_config("US-01", "US-01 = masque, 198.51.100.1, 443", 39000)
    assert "mixed-listen = 127.0.0.1:39000" in cfg
    assert "FINAL,US-01" in cfg
    assert "[Tun]" not in cfg


def test_storage_ttl_dpapi_and_exporters(tmp_path: Path):
    st = AppStorage(data_dir=tmp_path / "data")
    cfg = AppSettings(v2rayn_dir="", max_concurrency=8, detect_mode=DetectMode.STRICT_API.value)
    st.save_settings(cfg)
    assert st.load_settings() == cfg

    now = time.time()
    fresh = CheckResult(node="US-01", status=CheckStatus.PASS.value, google_region="US", us_state_key="加州 (CA)", exit_ip="198.51.100.10", checked_ts=now - 30)
    stale = CheckResult(node="US-Old", status=CheckStatus.REGION_RESTRICTED.value, checked_ts=now - 3600 * 48)
    st.save_results({"US-01": fresh, "US-Old": stale})
    assert "US-01" in st.load_results(ttl_hours=24)
    assert "US-Old" not in st.load_results(ttl_hours=24)

    fake_secret = "TEST_FAKE_SECRET_VALUE_987654321"
    st.save_api_key(fake_secret)
    assert fake_secret not in st.secret_path.read_text(encoding="ascii")
    assert st.load_api_key() == fake_secret
    st.delete_api_key()

    p_csv = tmp_path / "out.csv"
    p_json = tmp_path / "out.json"
    p_txt = tmp_path / "passed.txt"
    assert export_csv([fresh, stale], p_csv) == 2
    assert export_json([fresh, stale], p_json) == 2
    assert export_passed_names([fresh, stale], p_txt) == 1
    assert len(json.loads(p_json.read_text(encoding="utf-8"))) == 2


def test_gui_headless_smoke(tmp_path: Path):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PyQt6.QtWidgets import QApplication
    from src.gui import MainWindow

    (tmp_path / "bin" / "velocore").mkdir(parents=True)
    (tmp_path / "bin" / "velocore" / "velocore.exe").write_bytes(b"")
    (tmp_path / "binConfigs").mkdir(parents=True)
    (tmp_path / "binConfigs" / "velo-nodes.conf").write_text(
        "[Proxy]\n美国-01 = masque, 198.51.100.1, 443\n日本-01 = masque, 203.0.113.1, 443\n",
        encoding="utf-8",
    )
    assert auto_detect_v2rayn_dir(str(tmp_path)) is not None
    assert len(load_nodes_from_v2rayn(str(tmp_path))) == 2

    storage = AppStorage(data_dir=tmp_path / "appdata")
    cfg = storage.load_settings()
    cfg.v2rayn_dir = str(tmp_path)
    storage.save_settings(cfg)

    app = QApplication.instance() or QApplication([])
    win = MainWindow(storage=storage)
    assert win.table.rowCount() == 2
    assert "(1)" in win.btn_test_us.text()
    win.close()
