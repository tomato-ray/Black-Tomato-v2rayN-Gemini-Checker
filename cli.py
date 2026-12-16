"""Standalone CLI Verification Tool for v2rayN Gemini Region Availability (v1.2.0)."""
import argparse
import asyncio
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

from src.detector import GeminiRegionDetector
from src.exporter import export_csv, export_json, export_passed_names
from src.models import AppSettings, CheckStatus, DetectMode
from src.storage import AppStorage
from src.v2rayn_reader import auto_detect_v2rayn_dir, is_us_node, load_nodes_from_v2rayn, validate_v2rayn_dir


def _console_safe(text: str) -> str:
    return text.replace("✓", "OK").replace("⚠", "!")


async def run_cli(args: argparse.Namespace) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(errors="replace")
            sys.stderr.reconfigure(errors="replace")
        except Exception:
            pass

    v2_dir = args.v2rayn_dir
    ok, msg = validate_v2rayn_dir(v2_dir)
    if not ok:
        detected = auto_detect_v2rayn_dir(v2_dir)
        if detected:
            v2_dir = detected
            print(f"[自动定位] 使用本机 v2rayN 目录: {v2_dir}", flush=True)
        else:
            print(f"[错误] {msg}，请使用 --v2rayn-dir 指定安装目录。", file=sys.stderr)
            return 2

    all_nodes = load_nodes_from_v2rayn(v2_dir)
    if args.nodes:
        wanted = {x.strip() for x in args.nodes.split(",") if x.strip()}
        selected = [n for n in all_nodes if n.name in wanted]
    elif args.us_only:
        selected = [n for n in all_nodes if is_us_node(n)]
    elif args.filter:
        pat = re.compile(args.filter, re.I)
        selected = [n for n in all_nodes if pat.search(n.name)]
    else:
        selected = all_nodes

    if args.limit and args.limit > 0:
        selected = selected[: args.limit]

    if not selected:
        print("[提示] 未匹配到任何节点。")
        return 1

    settings = AppSettings(
        v2rayn_dir=v2_dir,
        timeout_seconds=args.timeout,
        max_concurrency=args.concurrency,
        retry_count=args.retries,
        detect_mode=args.mode,
        dedup_exit_ip=not args.no_dedup,
    )

    api_key = None
    if settings.detect_mode == DetectMode.API_ENHANCED.value:
        api_key = os.environ.get("GEMINI_API_KEY") or AppStorage().load_api_key()
        if not api_key:
            print("[警告] 已选择 api_enhanced 模式但未提供 GEMINI_API_KEY，将仅执行免认证双源检测。")

    print(
        f"加载节点: {len(all_nodes)} | 本次检测: {len(selected)} | 模式: {settings.detect_mode} "
        f"| 并发: {settings.max_concurrency} | IP去重: {settings.dedup_exit_ip}",
        flush=True,
    )

    detector = GeminiRegionDetector(settings, api_key=api_key)
    t0 = time.monotonic()

    def on_result(res, done_cnt, total):
        dedup_tag = " [复用IP]" if res.dedup_from else ""
        sub_tag = f" | {_console_safe(res.sub_region_label)}" if res.sub_region_label else ""
        print(
            f"[{done_cnt:3d}/{total:3d}] {res.status:8s} | {res.node:20s} | "
            f"Google={str(res.google_region or '-'):12s}{sub_tag} | "
            f"IP={str(res.exit_ip or '-'):15s} ({res.elapsed_ms}ms){dedup_tag}",
            flush=True,
        )

    try:
        results = await detector.check_many(selected, on_result=on_result)
    except KeyboardInterrupt:
        detector.cancel()
        print("\n[已中断] 已清理全部临时代理进程。", file=sys.stderr)
        return 130

    elapsed = time.monotonic() - t0
    print(f"\n================ 检测汇总 ({len(results)} 节点, 耗时 {elapsed:.1f}s) ================")
    for status, cnt in Counter(r.status for r in results).most_common():
        print(f"  {status:12s}: {cnt}")

    us_states = Counter(
        r.us_state_key for r in results if r.status == CheckStatus.PASS.value and r.us_state_key
    )
    if us_states:
        print("\n  [准入通过的美国节点按州分布]")
        for st, cnt in us_states.most_common():
            print(f"    {st:16s}: {cnt} 个")

    if args.export_csv:
        n = export_csv(results, Path(args.export_csv))
        print(f"已导出 CSV ({n} 条): {args.export_csv}")
    if args.export_json:
        n = export_json(results, Path(args.export_json))
        print(f"已导出 JSON ({n} 条): {args.export_json}")
    if args.export_passed:
        n = export_passed_names(results, Path(args.export_passed))
        print(f"已导出准入通过节点名 ({n} 条): {args.export_passed}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="v2rayN Gemini 地区可用性独立检测工具 (CLI)")
    parser.add_argument("--v2rayn-dir", default="", help="v2rayN 安装目录（留空则自动检测）")
    parser.add_argument("--all", action="store_true", help="检测全部节点")
    parser.add_argument("--us-only", action="store_true", help="一键仅检测美国节点（名称含 美国/US/USA）")
    parser.add_argument("--nodes", default="", help="指定节点名称（逗号分隔）")
    parser.add_argument("--filter", default="", help="按正则表达式筛选节点名称")
    parser.add_argument("--limit", type=int, default=0, help="限制最大检测节点数")
    parser.add_argument("--mode", choices=[m.value for m in DetectMode], default=DetectMode.STANDARD.value)
    parser.add_argument("--concurrency", type=int, default=6)
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--retries", type=int, default=1)
    parser.add_argument("--no-dedup", action="store_true")
    parser.add_argument("--export-csv", default="")
    parser.add_argument("--export-json", default="")
    parser.add_argument("--export-passed", default="")
    args = parser.parse_args()
    return asyncio.run(run_cli(args))


if __name__ == "__main__":
    raise SystemExit(main())
