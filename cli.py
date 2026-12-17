"""Standalone CLI for Black Tomato (v2rayN-Gemini-Checker v1.5.1, high-speed streaming + --recommend)."""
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
            print(f"[错误] {msg}", file=sys.stderr)
            return 2

    all_nodes = load_nodes_from_v2rayn(v2_dir)
    storage = AppStorage()
    usage = storage.load_usage()

    settings = AppSettings(
        v2rayn_dir=v2_dir,
        timeout_seconds=args.timeout,
        max_concurrency=args.concurrency,
        retry_count=args.retries,
        detect_mode=args.mode,
        dedup_exit_ip=not args.no_dedup,
    )
    api_key = (os.environ.get("GEMINI_API_KEY") or storage.load_api_key()) if settings.detect_mode == DetectMode.API_ENHANCED.value else None
    detector = GeminiRegionDetector(settings, api_key=api_key)

    if args.recommend:
        favs = [n for n in all_nodes if n.name in usage and usage[n.name].is_favorite]
        favs.sort(key=lambda n: (0 if usage[n.name].pinned else 1, -usage[n.name].use_count, n.v2rayn_delay_ms or 999999))
        us_nodes = [n for n in all_nodes if is_us_node(n)]
        other_nodes = [n for n in all_nodes if not is_us_node(n)]
        tiers = [("常用节点", favs), ("美国节点", us_nodes), ("其他地区节点", other_nodes)]
        t0 = time.monotonic()
        tier_name, winner = await detector.fast_recommend(
            tiers,
            on_tier=lambda tn, cnt: print(f"[快速推荐] 进入层级: {tn} (候选 {cnt} 个)...", flush=True),
            on_result=lambda res, d, t: print(
                f"  已探测 [{d}] {res.status:6s} | {res.node:18s} | {res.google_region or '-'} "
                f"{_console_safe(res.sub_region_label or '')} ({res.elapsed_ms}ms)",
                flush=True,
            ),
        )
        dt = time.monotonic() - t0
        if winner:
            print(f"\n[推荐命中] 层级={tier_name} | 节点={winner.node} | 地区={winner.google_region} | {_console_safe(winner.sub_region_label or '')} | 总耗时 {dt:.2f}s")
            return 0
        print(f"\n[未命中] 未找到可用节点 (总耗时 {dt:.2f}s)")
        return 1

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

    print(f"加载节点: {len(all_nodes)} | 本次检测: {len(selected)} | 并发: {settings.max_concurrency} | IP抢占去重: {settings.dedup_exit_ip}", flush=True)
    t0 = time.monotonic()

    def on_result(res, done_cnt, total):
        dedup_tag = " [复用IP]" if res.dedup_from else ""
        sub_tag = f" | {_console_safe(res.sub_region_label)}" if res.sub_region_label else ""
        print(
            f"[{done_cnt:3d}/{total:3d}] {res.status:8s} | {res.node:20s} | "
            f"Google={str(res.google_region or '-'):12s}{sub_tag} | IP={str(res.exit_ip or '-'):15s} ({res.elapsed_ms}ms){dedup_tag}",
            flush=True,
        )

    results = await detector.check_many(selected, on_result=on_result)
    elapsed = time.monotonic() - t0
    print(f"\n================ 检测汇总 ({len(results)} 节点, 耗时 {elapsed:.2f}s) ================")
    for status, cnt in Counter(r.status for r in results).most_common():
        print(f"  {status:12s}: {cnt}")
    if args.export_csv:
        export_csv(results, Path(args.export_csv))
    if args.export_json:
        export_json(results, Path(args.export_json))
    if args.export_passed:
        export_passed_names(results, Path(args.export_passed))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Black Tomato (v2rayN-Gemini-Checker) 命令行检测工具 v1.5.1")
    parser.add_argument("--v2rayn-dir", default="")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--us-only", action="store_true")
    parser.add_argument("--recommend", action="store_true", help="快速推荐：常用 -> 美国 -> 其他，命中即停")
    parser.add_argument("--nodes", default="")
    parser.add_argument("--filter", default="")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--mode", choices=[m.value for m in DetectMode], default=DetectMode.STANDARD.value)
    parser.add_argument("--concurrency", type=int, default=12)
    parser.add_argument("--timeout", type=float, default=8.0)
    parser.add_argument("--retries", type=int, default=1)
    parser.add_argument("--no-dedup", action="store_true")
    parser.add_argument("--export-csv", default="")
    parser.add_argument("--export-json", default="")
    parser.add_argument("--export-passed", default="")
    args = parser.parse_args()
    return asyncio.run(run_cli(args))


if __name__ == "__main__":
    raise SystemExit(main())
