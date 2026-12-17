"""Export utilities for CSV, JSON, and passed-only node lists."""
import csv
import json
from pathlib import Path
from typing import Iterable, List

from .models import CheckResult, CheckStatus

EXPORT_COLUMNS = [
    ("node", "节点名称"),
    ("status", "Gemini 地区准入"),
    ("google_region", "Google 识别地区"),
    ("sub_region_label", "细分地区(美国州/城市)"),
    ("purity_label", "IP 纯净度"),
    ("purity_score", "纯净度评分"),
    ("us_state_key", "美国州"),
    ("city", "城市"),
    ("ip_org", "运营商/组织"),
    ("google_tz_label", "Google 后端时区"),
    ("tz_consistent", "州与Google时区一致"),
    ("gemini_iso", "Gemini vXmutd"),
    ("gemini_tz_offset", "Gemini 时区偏移"),
    ("policies_country", "Google Policies 国家"),
    ("policies_iso", "Policies 代码"),
    ("exit_ip", "出口 IP(参考)"),
    ("cf_loc", "IP 库地区(参考)"),
    ("gemini_http_status", "HTTP 状态码"),
    ("api_status", "API 校验结果"),
    ("elapsed_ms", "检测耗时(ms)"),
    ("checked_at", "检测时间"),
    ("dedup_from", "IP 去重复用来源"),
    ("surface_note", "服务差异说明"),
    ("reason", "判定依据与详情"),
]


def export_csv(results: Iterable[CheckResult], output_path: Path) -> int:
    rows: List[CheckResult] = list(results)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([label for _, label in EXPORT_COLUMNS])
        for r in rows:
            d = r.to_dict()
            writer.writerow([d.get(field, "") for field, _ in EXPORT_COLUMNS])
    return len(rows)


def export_json(results: Iterable[CheckResult], output_path: Path) -> int:
    rows: List[CheckResult] = list(results)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump([r.to_dict() for r in rows], f, ensure_ascii=False, indent=2)
    return len(rows)


def export_passed_names(results: Iterable[CheckResult], output_path: Path) -> int:
    passed = [r.node for r in results if r.status == CheckStatus.PASS.value]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        for name in passed:
            f.write(name + "\n")
    return len(passed)
