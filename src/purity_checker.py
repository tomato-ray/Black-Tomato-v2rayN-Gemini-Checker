"""
On-Demand Node IP Purity & Risk Checker (v1.5.0).
Strictly separated from fast Gemini region availability detection so normal scans
incur ZERO extra latency.

Combines 4 zero-API-key signals per tested node:
1. proxycheck.io v2: proxy/VPN detection, IP type (Residential / Hosting / VPN), 0-100 risk score.
2. ip-api.com: hosting / proxy / mobile flags + reverse DNS.
3. api.ipapi.is: rDNS hostname + company + ASN fallback.
4. Live Google Search anti-abuse probe (through the target node itself): detects HTTP 429 or /sorry/ CAPTCHA.
"""
import asyncio
import time
from dataclasses import dataclass, asdict
from typing import Callable, Dict, List, Optional, Tuple

import httpx

from .models import AppSettings, NodeInfo
from .v2rayn_reader import locate_v2rayn_paths
from .velocore_runner import VelocoreProcessRegistry, run_isolated_velocore

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/134.0.0.0 Safari/537.36"
)

_CLOUD_RDNS_HINTS = (
    "amazonaws.com", "compute-", "googleusercontent.com", "digitalocean",
    "vultr", "linode", "hetzner", "ovh.", "oraclecloud", "azure", "cloudflare",
    "colo", "vps", "server", "hosting", "datacenter",
)


@dataclass
class PurityResult:
    node: str
    ok: bool = False
    exit_ip: Optional[str] = None
    score: int = 0                    # 0..100 (higher = cleaner)
    grade: str = "检测失败"             # 极佳 / 良好 / 一般 / 较差
    ip_type_zh: str = "未知"           # 住宅家宽 / 商业宽带 / 机房 Hosting / VPN代理
    compact_label: str = "-"          # e.g. "95 · 极佳(住宅)"
    proxycheck_risk: Optional[int] = None
    proxycheck_proxy: Optional[str] = None
    proxycheck_type: Optional[str] = None
    ipapi_hosting: Optional[bool] = None
    ipapi_proxy: Optional[bool] = None
    ipapi_mobile: Optional[bool] = None
    google_search_risk: str = "未测"   # 正常(无验证) / 触发人机验证 / 未知
    rdns: Optional[str] = None
    isp_org: Optional[str] = None
    asn: Optional[str] = None
    elapsed_ms: int = 0
    summary: str = ""
    error: str = ""

    def to_dict(self) -> Dict:
        return asdict(self)


def score_purity(
    proxycheck_risk: Optional[int],
    proxycheck_proxy: Optional[str],
    proxycheck_type: Optional[str],
    ipapi_hosting: Optional[bool],
    ipapi_proxy: Optional[bool],
    ipapi_mobile: Optional[bool],
    google_captcha: Optional[bool],
    rdns: Optional[str],
) -> Tuple[int, str, str, str]:
    """
    Pure deterministic scoring function (0..100, higher = cleaner).
    Returns (score, grade, ip_type_zh, compact_label).
    """
    score = 100
    ptype_low = (proxycheck_type or "").lower()

    # 1. ProxyCheck risk score (0..100) weighted up to -50
    if isinstance(proxycheck_risk, int):
        score -= int(round(min(100, max(0, proxycheck_risk)) * 0.5))

    # 2. Explicit proxy/VPN flag
    is_vpn_or_proxy = (proxycheck_proxy == "yes") or bool(ipapi_proxy) or ("vpn" in ptype_low)
    if is_vpn_or_proxy:
        score -= 18

    # 3. Hosting / Datacenter penalty
    is_hosting = ("hosting" in ptype_low) or ("datacenter" in ptype_low) or bool(ipapi_hosting)
    if is_hosting:
        score -= 18

    # 4. Live Google Search CAPTCHA / /sorry/ penalty
    if google_captcha is True:
        score -= 12

    # 5. Cloud rDNS hint
    rdns_low = (rdns or "").lower()
    if rdns_low and any(h in rdns_low for h in _CLOUD_RDNS_HINTS):
        if not is_hosting:
            score -= 8
    elif rdns_low and not is_hosting and not is_vpn_or_proxy:
        # Clean ISP residential rDNS small bonus capped at 100
        score = min(100, score + 3)

    score = max(0, min(100, score))

    # Human-readable IP type
    if ipapi_mobile or "wireless" in ptype_low or "mobile" in ptype_low:
        ip_type_zh = "移动蜂窝"
    elif is_vpn_or_proxy:
        ip_type_zh = "VPN/代理"
    elif is_hosting:
        ip_type_zh = "机房(Hosting)"
    elif "residential" in ptype_low or (proxycheck_type and "business" not in ptype_low and not is_hosting):
        ip_type_zh = "住宅家宽"
    elif "business" in ptype_low:
        ip_type_zh = "商业宽带"
    else:
        ip_type_zh = "普通网络"

    if score >= 85:
        grade = "极佳"
    elif score >= 68:
        grade = "良好"
    elif score >= 45:
        grade = "一般"
    else:
        grade = "较差"

    short_type = {"住宅家宽": "住宅", "机房(Hosting)": "机房", "VPN/代理": "VPN", "商业宽带": "商宽", "移动蜂窝": "移动"}.get(ip_type_zh, ip_type_zh)
    compact = f"{score} · {grade}({short_type})"
    return score, grade, ip_type_zh, compact


class IPPurityChecker:
    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.paths = locate_v2rayn_paths(settings.v2rayn_dir)
        self.registry = VelocoreProcessRegistry()
        self._cancel_event = asyncio.Event()

    def cancel(self) -> None:
        self._cancel_event.set()
        self.registry.kill_all()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    async def check_node_purity(self, node: NodeInfo) -> PurityResult:
        t0 = time.monotonic()
        if self.is_cancelled:
            return PurityResult(node=node.name, error="已取消")

        async with run_isolated_velocore(
            velocore_exe=self.paths["velocore_exe"],
            node_name=node.name,
            raw_velo_line=node.raw_velo_line,
            startup_timeout=4.5,
            registry=self.registry,
        ) as proxy_url:
            if not proxy_url:
                return PurityResult(
                    node=node.name,
                    ok=False,
                    error="临时代理内核启动失败",
                    elapsed_ms=int((time.monotonic() - t0) * 1000),
                )

            headers = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9", "Accept-Encoding": "gzip, deflate"}
            try:
                async with httpx.AsyncClient(
                    proxy=proxy_url,
                    headers=headers,
                    timeout=httpx.Timeout(8.0, connect=5.0),
                    follow_redirects=False,
                    trust_env=False,
                ) as client:
                    # Step 1: Resolve actual exit IP & run live Google Search anti-abuse check in parallel
                    async def fetch_exit_ip() -> Optional[str]:
                        for url, key in [
                            ("https://api.ip.sb/geoip", "ip"),
                            ("https://ipinfo.io/json", "ip"),
                        ]:
                            try:
                                r = await client.get(url, timeout=4.0)
                                if r.status_code == 200:
                                    ip = r.json().get(key)
                                    if ip:
                                        return str(ip)
                            except Exception:
                                continue
                        try:
                            r = await client.get("https://www.cloudflare.com/cdn-cgi/trace", timeout=4.0)
                            for ln in r.text.splitlines():
                                if ln.startswith("ip="):
                                    return ln.split("=", 1)[1].strip()
                        except Exception:
                            pass
                        return None

                    async def fetch_google_search_risk() -> Optional[bool]:
                        """Return True if Google Search triggers /sorry/ or 429, False if clean 200, None if error."""
                        try:
                            r = await client.get("https://www.google.com/search?q=test&hl=en", timeout=5.0)
                            loc = (r.headers.get("location") or "").lower()
                            if r.status_code == 429 or "/sorry/" in loc:
                                return True
                            if r.status_code in (200, 302):
                                return "/sorry/" in r.text[:4000].lower()
                            return None
                        except Exception:
                            return None

                    exit_ip, g_captcha = await asyncio.gather(fetch_exit_ip(), fetch_google_search_risk())
                    if not exit_ip:
                        return PurityResult(
                            node=node.name,
                            ok=False,
                            error="无法获取节点出口 IP",
                            elapsed_ms=int((time.monotonic() - t0) * 1000),
                        )

                    # Step 2: Query 3 free IP intelligence APIs in parallel for exit_ip
                    async def f_proxycheck():
                        try:
                            r = await client.get(f"https://proxycheck.io/v2/{exit_ip}?vpn=1&asn=1&risk=1", timeout=5.0)
                            if r.status_code == 200:
                                return r.json().get(exit_ip) or {}
                        except Exception:
                            pass
                        return {}

                    async def f_ipapi_com():
                        try:
                            r = await client.get(
                                f"http://ip-api.com/json/{exit_ip}?fields=status,mobile,proxy,hosting,isp,org,as,reverse",
                                timeout=4.0,
                            )
                            if r.status_code == 200:
                                d = r.json()
                                if d.get("status") == "success":
                                    return d
                        except Exception:
                            pass
                        return {}

                    async def f_ipapi_is():
                        try:
                            r = await client.get(f"https://api.ipapi.is/?q={exit_ip}", timeout=4.0)
                            if r.status_code == 200:
                                d = r.json()
                                if isinstance(d, dict):
                                    return d
                        except Exception:
                            pass
                        return {}

                    pc, ipapi_c, ipapi_i = await asyncio.gather(f_proxycheck(), f_ipapi_com(), f_ipapi_is())

                    pc_risk = pc.get("risk") if isinstance(pc.get("risk"), int) else None
                    pc_proxy = pc.get("proxy")
                    pc_type = pc.get("type")
                    c_host = ipapi_c.get("hosting") if isinstance(ipapi_c.get("hosting"), bool) else None
                    c_proxy = ipapi_c.get("proxy") if isinstance(ipapi_c.get("proxy"), bool) else None
                    c_mob = ipapi_c.get("mobile") if isinstance(ipapi_c.get("mobile"), bool) else None

                    rdns = ipapi_i.get("hostname") or ipapi_c.get("reverse") or None
                    isp_org = pc.get("provider") or ipapi_c.get("isp") or ipapi_i.get("company") or None
                    asn = pc.get("asn") or ipapi_c.get("as") or ipapi_i.get("asn") or None

                    if pc_risk is None and c_host is None and g_captcha is None:
                        return PurityResult(
                            node=node.name,
                            ok=False,
                            exit_ip=exit_ip,
                            error="纯净度数据源均未返回有效数据",
                            elapsed_ms=int((time.monotonic() - t0) * 1000),
                        )

                    score, grade, ip_type_zh, compact = score_purity(
                        pc_risk, pc_proxy, pc_type, c_host, c_proxy, c_mob, g_captcha, rdns
                    )
                    g_risk_txt = (
                        "触发人机验证 (/sorry/)" if g_captcha is True
                        else ("正常（无验证码）" if g_captcha is False else "未返回")
                    )
                    summary = (
                        f"评分 {score}/100 ({grade}) | 类型: {ip_type_zh} | "
                        f"ProxyCheck 风险={pc_risk if pc_risk is not None else '-'} (proxy={pc_proxy or '-'}) | "
                        f"Google搜索: {g_risk_txt} | rDNS: {rdns or '无'} | 运营商: {isp_org or '-'}"
                    )
                    return PurityResult(
                        node=node.name,
                        ok=True,
                        exit_ip=exit_ip,
                        score=score,
                        grade=grade,
                        ip_type_zh=ip_type_zh,
                        compact_label=compact,
                        proxycheck_risk=pc_risk,
                        proxycheck_proxy=pc_proxy,
                        proxycheck_type=pc_type,
                        ipapi_hosting=c_host,
                        ipapi_proxy=c_proxy,
                        ipapi_mobile=c_mob,
                        google_search_risk=g_risk_txt,
                        rdns=rdns,
                        isp_org=isp_org,
                        asn=str(asn) if asn else None,
                        elapsed_ms=int((time.monotonic() - t0) * 1000),
                        summary=summary,
                    )
            except Exception as e:
                return PurityResult(
                    node=node.name,
                    ok=False,
                    error=f"纯净度检测异常: {type(e).__name__}",
                    elapsed_ms=int((time.monotonic() - t0) * 1000),
                )

    async def check_many_purity(
        self,
        nodes: List[NodeInfo],
        on_start: Optional[Callable[[str], None]] = None,
        on_result: Optional[Callable[[PurityResult, int, int], None]] = None,
    ) -> List[PurityResult]:
        self._cancel_event.clear()
        total = len(nodes)
        # Keep purity concurrency gentle (max 4) so free IP intelligence APIs never rate-limit
        sem = asyncio.Semaphore(min(4, max(1, self.settings.max_concurrency)))
        done_cnt = 0

        async def _one(n: NodeInfo) -> Optional[PurityResult]:
            nonlocal done_cnt
            if self.is_cancelled:
                return None
            async with sem:
                if self.is_cancelled:
                    return None
                if on_start:
                    on_start(n.name)
                res = await self.check_node_purity(n)
                if self.is_cancelled and not res.ok:
                    return None
                done_cnt += 1
                if on_result:
                    on_result(res, done_cnt, total)
                return res

        raw = await asyncio.gather(*(_one(n) for n in nodes), return_exceptions=False)
        return [r for r in raw if r is not None]
