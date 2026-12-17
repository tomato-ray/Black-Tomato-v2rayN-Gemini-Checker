"""Comprehensive tests for all 5 v1.3.0 improvements."""
import asyncio
import os
from pathlib import Path
from unittest.mock import AsyncMock

from src.detector import GeminiRegionDetector, evaluate_evidence, parse_gemini_wiz
from src.models import AppSettings, CheckResult, CheckStatus, NodeInfo
from src.purity_checker import score_purity
from src.storage import AppStorage
from src.v2rayn_reader import load_nodes_from_v2rayn
from src.velocore_runner import build_isolated_velocore_config


def test_purity_scoring_tiers():
    # Clean residential AT&T IP, risk=0, no captcha, residential rDNS -> >= 95 极佳(住宅)
    sc, gr, tp, lbl = score_purity(0, "no", "Residential", False, False, False, False, "99-49-252-38.lightspeed.sbcglobal.net")
    assert sc >= 95 and gr == "极佳" and tp == "住宅家宽"

    # AWS Hosting IP, risk=33, hosting=True, captcha=False -> ~65 一般(机房)
    sc2, gr2, tp2, _ = score_purity(33, "no", "Hosting", True, False, False, False, "ec2-18-188.compute.amazonaws.com")
    assert 50 <= sc2 <= 75 and tp2 == "机房(Hosting)"

    # Flagged VPN IP, risk=66, proxy=yes, captcha=True -> < 45 较差(VPN/代理)
    sc3, gr3, tp3, _ = score_purity(66, "yes", "VPN", False, True, False, True, None)
    assert sc3 < 45 and gr3 == "较差" and tp3 == "VPN/代理"


def test_fast_config_omits_country_mmdb():
    cfg = build_isolated_velocore_config("US-01", "US-01 = masque, 198.51.100.1, 443", 40123)
    assert "geoip-db" not in cfg
    assert "FINAL,US-01" in cfg
    assert "mixed-listen = 127.0.0.1:40123" in cfg


def test_stream_regex_parser():
    chunk = '...window.WIZ_global_data = {"abc":1,"rtQCxc":480,"vXmutd":"%.@.\\"US\\",\\"ZZ\\",\\"tok\\"]","more":...'
    iso, tz, err = parse_gemini_wiz(chunk)
    assert err is None
    assert iso == "US"
    assert tz == 480


def test_grouping_us_first_then_others(tmp_path: Path):
    (tmp_path / "binConfigs").mkdir(parents=True)
    (tmp_path / "binConfigs" / "velo-nodes.conf").write_text(
        "[Proxy]\n"
        "日本01 = masque, 1.1.1.1, 443\n"
        "美国02 = masque, 2.2.2.2, 443\n"
        "德国01 = masque, 3.3.3.3, 443\n"
        "美国01 = masque, 4.4.4.4, 443\n",
        encoding="utf-8",
    )
    nodes = load_nodes_from_v2rayn(str(tmp_path))
    names = [n.name for n in nodes]
    # All US nodes grouped first, then all non-US nodes grouped after!
    assert names[:2] == ["美国01", "美国02"]
    assert set(names[2:]) == {"日本01", "德国01"}


def test_fast_recommend_three_tier_waterfall_stops_immediately():
    cfg = AppSettings(v2rayn_dir=".", max_concurrency=4)
    det = GeminiRegionDetector(cfg)

    called = []
    async def fake_check(node: NodeInfo) -> CheckResult:
        called.append(node.name)
        await asyncio.sleep(0.01)
        if node.name == "US-Pass":
            return CheckResult(node=node.name, status=CheckStatus.PASS.value, google_region="US")
        if node.name == "Other-Pass":
            return CheckResult(node=node.name, status=CheckStatus.PASS.value, google_region="JP")
        return CheckResult(node=node.name, status=CheckStatus.REGION_RESTRICTED.value, google_region="CN")

    det.check_node = fake_check  # type: ignore

    tiers = [
        ("常用节点", [NodeInfo("Fav-Blocked", "masque", "")]),
        ("美国节点", [NodeInfo("US-Blocked", "masque", ""), NodeInfo("US-Pass", "masque", "")]),
        ("其他地区", [NodeInfo("Other-Pass", "masque", "")]),
    ]
    tier, winner = asyncio.run(det.fast_recommend(tiers))
    assert tier == "美国节点"
    assert winner is not None and winner.node == "US-Pass"
    # Tier 3 ('Other-Pass') must NEVER be called because Tier 2 already hit PASS!
    assert "Other-Pass" not in called

    # Now test "换一个推荐" excluding US-Pass -> falls through to Tier 3 Other-Pass
    called.clear()
    tier2, winner2 = asyncio.run(det.fast_recommend(tiers, exclude_names={"US-Pass"}))
    assert tier2 == "其他地区"
    assert winner2 is not None and winner2.node == "Other-Pass"


def test_gui_fresh_startup_refresh_reset_tabs_and_usage(tmp_path: Path):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PyQt6.QtWidgets import QApplication
    from src.gui import MainWindow

    (tmp_path / "bin" / "velocore").mkdir(parents=True)
    (tmp_path / "bin" / "velocore" / "velocore.exe").write_bytes(b"")
    (tmp_path / "binConfigs").mkdir(parents=True)
    (tmp_path / "binConfigs" / "velo-nodes.conf").write_text(
        "[Proxy]\n日本01 = masque, 1.1.1.1, 443\n美国01 = masque, 2.2.2.2, 443\n美国02 = masque, 3.3.3.3, 443\n",
        encoding="utf-8",
    )

    storage = AppStorage(data_dir=tmp_path / "appdata")
    cfg = storage.load_settings()
    cfg.v2rayn_dir = str(tmp_path)
    storage.save_settings(cfg)
    # Seed stale cached result from a previous run
    storage.save_results({"美国01": CheckResult(node="美国01", status=CheckStatus.PASS.value, google_region="US", checked_ts=9999999999)})

    # Seed persistent favorite/usage record
    usage = storage.load_usage()
    storage.increment_usage(usage, "美国02", 3)

    app = QApplication.instance() or QApplication([])
    win = MainWindow(storage=storage)

    # 1. Startup must NOT show stale cached result (defaults to UNTESTED!)
    assert win.results["美国01"].status == CheckStatus.UNTESTED.value

    # 2. Simulate tested state, then click Refresh -> resets all statuses to UNTESTED while KEEPING usage!
    win.results["美国01"] = CheckResult(node="美国01", status=CheckStatus.PASS.value, google_region="US")
    win._load_nodes(reset_results=True, is_startup=False)
    assert win.results["美国01"].status == CheckStatus.UNTESTED.value
    assert win.usage["美国02"].use_count == 3  # Usage preserved!

    # 3. Partition tabs: US Only shows 2, Other shows 1, Favorites shows 1
    win._switch_tab(win.TAB_US)
    assert sum(1 for r in range(win.table.rowCount()) if not win.table.isRowHidden(r)) == 2

    win._switch_tab(win.TAB_OTHER)
    assert sum(1 for r in range(win.table.rowCount()) if not win.table.isRowHidden(r)) == 1

    win._switch_tab(win.TAB_FAV)
    assert sum(1 for r in range(win.table.rowCount()) if not win.table.isRowHidden(r)) == 1

    win.close()


def test_purity_and_gemini_preserve_each_other_in_both_orders(tmp_path: Path):
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PyQt6.QtWidgets import QApplication
    from src.gui import MainWindow
    from src.purity_checker import PurityResult

    (tmp_path / "bin" / "velocore").mkdir(parents=True)
    (tmp_path / "bin" / "velocore" / "velocore.exe").write_bytes(b"")
    (tmp_path / "binConfigs").mkdir(parents=True)
    (tmp_path / "binConfigs" / "velo-nodes.conf").write_text(
        "[Proxy]\n美国01 = masque, 2.2.2.2, 443\n美国02 = masque, 3.3.3.3, 443\n",
        encoding="utf-8",
    )

    storage = AppStorage(data_dir=tmp_path / "appdata")
    cfg = storage.load_settings()
    cfg.v2rayn_dir = str(tmp_path)
    storage.save_settings(cfg)

    app = QApplication.instance() or QApplication([])
    win = MainWindow(storage=storage)

    # Order A: Purity FIRST -> Gemini SECOND on 美国01
    win._on_purity_started("美国01")
    pres1 = PurityResult(
        node="美国01",
        ok=True,
        score=95,
        grade="极佳",
        ip_type_zh="住宅家宽",
        compact_label="95 · 极佳(住宅)",
        exit_ip="198.51.100.10",
        isp_org="AT&T Services",
        summary="95分 极佳 | 类型: 住宅家宽 | Google搜索无验证",
    )
    win._on_purity_finished(pres1, 1, 1)

    win._on_node_started("美国01")
    gres1 = CheckResult(
        node="美国01",
        status=CheckStatus.PASS.value,
        google_region="US",
        sub_region_label="🇺🇸 加州 (CA) · Los Angeles",
        exit_ip="198.51.100.10",
    )
    win._on_node_finished(gres1, 1, 1)

    r1 = win.results["美国01"]
    assert r1.status == CheckStatus.PASS.value
    assert r1.google_region == "US"
    assert r1.purity_score == 95
    assert "95" in r1.purity_label and "住宅" in r1.purity_label
    assert r1.purity_summary == pres1.summary
    row1 = win._find_row_by_node("美国01")
    assert win.table.item(row1, win.COL_STATUS).text() == CheckStatus.PASS.value
    assert "95" in win.table.item(row1, win.COL_PURITY).text()

    # Order B: Gemini FIRST -> Purity SECOND on 美国02
    gres2 = CheckResult(
        node="美国02",
        status=CheckStatus.REGION_RESTRICTED.value,
        google_region="CN",
        exit_ip="203.0.113.20",
    )
    win._on_node_finished(gres2, 1, 1)
    pres2 = PurityResult(
        node="美国02",
        ok=True,
        score=62,
        grade="一般",
        ip_type_zh="机房(Hosting)",
        compact_label="62 · 一般(机房)",
        exit_ip="203.0.113.20",
        summary="62分 一般 | 机房",
    )
    win._on_purity_finished(pres2, 1, 1)

    r2 = win.results["美国02"]
    assert r2.status == CheckStatus.REGION_RESTRICTED.value
    assert r2.google_region == "CN"
    assert r2.purity_score == 62
    assert "62" in r2.purity_label

    # Order C: Cancelling a Purity re-test does not overwrite prior purity result
    win._on_purity_started("美国01")
    win._on_purity_batch_finished(cancelled=True)
    assert win.results["美国01"].purity_score == 95
    assert "95" in win.table.item(win._find_row_by_node("美国01"), win.COL_PURITY).text()

    win.close()
