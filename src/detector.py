"""
Core Gemini Region Availability Detection Engine (v1.2.0).
- Google-native dual-source eligibility verdict (gemini.google.com/app + policies.google.com/terms).
- Auxiliary US State / City / ISP enrichment via api.ip.sb (fallback ipinfo.io),
  cross-checked against Gemini's own rtQCxc timezone offset (NEVER used to decide pass/fail).
- Concurrent exit-IP deduplication + optional Gemini API Key check.
"""
import asyncio
import json
import random
import re
import time
from datetime import datetime
from typing import Callable, Dict, List, Optional, Tuple

import httpx

from .geo_state import build_sub_region_info
from .models import AppSettings, CheckResult, CheckStatus, DetectMode, NodeInfo
from .v2rayn_reader import locate_v2rayn_paths
from .velocore_runner import VelocoreProcessRegistry, run_isolated_velocore

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/134.0.0.0 Safari/537.36"
)

HARD_UNSUPPORTED_ISO = {"CN", "RU", "BY", "IR", "KP", "CU", "SY"}
HK_MO_ISO = {"HK", "MO"}

SUPPORTED_ISO = {
    "US", "CA", "MX", "BR", "AR", "CL", "CO", "PE", "UY", "EC", "CR", "PA", "DO", "GT", "HN", "SV", "NI", "BO", "PY", "VE",
    "GB", "IE", "DE", "FR", "NL", "BE", "LU", "CH", "AT", "ES", "PT", "IT",
    "PL", "CZ", "SK", "HU", "RO", "BG", "GR", "HR", "SI", "SE", "NO", "DK",
    "FI", "IS", "EE", "LV", "LT", "UA", "MD", "RS", "AL", "MK", "BA", "ME", "MT", "CY",
    "JP", "KR", "TW", "SG", "MY", "TH", "VN", "PH", "ID", "IN", "PK", "BD",
    "LK", "NP", "KH", "LA", "MM", "MN", "KZ", "UZ", "GE", "AM", "AZ", "BN", "MV",
    "AU", "NZ", "FJ", "PG",
    "TR", "IL", "AE", "SA", "QA", "KW", "BH", "OM", "JO", "LB", "IQ", "EG", "MA", "TN", "DZ", "ZA", "NG", "KE", "GH",
    "SC", "MU", "TZ", "UG", "ET", "SN", "CI", "CM",
}

POLICIES_NAME_TO_ISO: Dict[str, str] = {
    "china": "CN", "mainland china": "CN", "hong kong": "HK", "macau": "MO", "macao": "MO",
    "taiwan": "TW", "russia": "RU", "belarus": "BY", "iran": "IR", "north korea": "KP",
    "cuba": "CU", "syria": "SY", "united states": "US", "canada": "CA", "mexico": "MX",
    "brazil": "BR", "argentina": "AR", "chile": "CL", "colombia": "CO", "peru": "PE",
    "uruguay": "UY", "united kingdom": "GB", "ireland": "IE", "germany": "DE", "france": "FR",
    "netherlands": "NL", "belgium": "BE", "luxembourg": "LU", "switzerland": "CH",
    "austria": "AT", "spain": "ES", "portugal": "PT", "italy": "IT", "poland": "PL",
    "czechia": "CZ", "czech republic": "CZ", "slovakia": "SK", "hungary": "HU",
    "romania": "RO", "bulgaria": "BG", "greece": "GR", "croatia": "HR", "slovenia": "SI",
    "sweden": "SE", "norway": "NO", "denmark": "DK", "finland": "FI", "iceland": "IS",
    "estonia": "EE", "latvia": "LV", "lithuania": "LT", "ukraine": "UA", "moldova": "MD",
    "serbia": "RS", "cyprus": "CY", "malta": "MT", "japan": "JP", "south korea": "KR",
    "korea": "KR", "singapore": "SG", "malaysia": "MY", "thailand": "TH", "vietnam": "VN",
    "philippines": "PH", "indonesia": "ID", "india": "IN", "pakistan": "PK",
    "bangladesh": "BD", "sri lanka": "LK", "nepal": "NP", "cambodia": "KH", "laos": "LA",
    "myanmar": "MM", "mongolia": "MN", "kazakhstan": "KZ", "uzbekistan": "UZ",
    "georgia": "GE", "armenia": "AM", "azerbaijan": "AZ", "australia": "AU",
    "new zealand": "NZ", "turkey": "TR", "türkiye": "TR", "israel": "IL",
    "united arab emirates": "AE", "saudi arabia": "SA", "qatar": "QA", "kuwait": "KW",
    "bahrain": "BH", "oman": "OM", "jordan": "JO", "egypt": "EG", "morocco": "MA",
    "south africa": "ZA", "nigeria": "NG", "kenya": "KE", "seychelles": "SC", "mauritius": "MU",
}


def parse_gemini_wiz(html: str) -> Tuple[Optional[str], Optional[int], Optional[str]]:
    m_wiz = re.search(r"window\.WIZ_global_data\s*=\s*(\{.*?\});", html, re.S)
    if not m_wiz:
        return None, None, "未找到 WIZ_global_data"
    try:
        wiz = json.loads(m_wiz.group(1))
    except Exception as e:
        return None, None, f"WIZ_global_data JSON 解析失败: {e}"

    v_raw = wiz.get("vXmutd")
    iso = None
    if isinstance(v_raw, str):
        m_cc = re.search(r'"([A-Z]{2})"', v_raw)
        if m_cc:
            iso = m_cc.group(1)

    tz = wiz.get("rtQCxc")
    tz_int = tz if isinstance(tz, int) else None
    return iso, tz_int, None


def parse_policies_country(html: str) -> Tuple[Optional[str], Optional[str]]:
    m = re.search(r"country version[^<]*<[^>]*>([^<]+)<", html, re.I)
    if not m:
        m = re.search(r"Country version:\s*([^<\n]+)", html)
    if not m:
        return None, None
    name = m.group(1).strip()
    iso = POLICIES_NAME_TO_ISO.get(name.lower())
    return name, iso


def evaluate_evidence(
    gemini_http: Optional[int],
    gemini_url: Optional[str],
    gemini_html: Optional[str],
    gemini_iso: Optional[str],
    gemini_tz: Optional[int],
    policies_country: Optional[str],
    policies_iso: Optional[str],
    detect_mode: str = DetectMode.STANDARD.value,
    api_status: Optional[str] = None,
    api_detail: Optional[str] = None,
) -> Tuple[CheckStatus, str, Optional[str], str]:
    strict_hk = detect_mode == DetectMode.STRICT_API.value

    if api_status == "AUTH_FAILED":
        return (
            CheckStatus.AUTH_FAILED,
            f"Gemini API Key 身份认证失败: {api_detail or 'API_KEY_INVALID'}",
            policies_iso or gemini_iso,
            "身份认证失败不等同于地区受限，请检查 API Key 配置",
        )

    if gemini_http == 429 or api_status == "RATE_LIMITED":
        return (
            CheckStatus.RATE_LIMITED,
            "Google 接口返回 HTTP 429（请求频率受限，请降低并发后重试）",
            policies_iso or gemini_iso,
            "频率受限不等同于地区受限",
        )
    if gemini_url and ("/sorry/" in gemini_url.lower() or "ipv4.google.com/sorry" in gemini_url.lower()):
        return (
            CheckStatus.ACCESS_RESTRICTED,
            f"gemini.google.com 触发 Google 人机验证/风控拦截 ({gemini_url})",
            policies_iso or gemini_iso,
            "出口 IP 存在风控限制，无法确认为地区原因",
        )
    if gemini_http == 403:
        return (
            CheckStatus.ACCESS_RESTRICTED,
            "gemini.google.com 返回 HTTP 403（访问受限/IP 风控）",
            policies_iso or gemini_iso,
            "访问受限，无法确认为地区原因",
        )
    if gemini_http is None:
        return CheckStatus.CONNECT_FAILED, "无法完成到 gemini.google.com 的有效网络请求", None, ""
    if gemini_http >= 500:
        return (
            CheckStatus.UNCERTAIN,
            f"gemini.google.com 返回服务端错误 HTTP {gemini_http}",
            policies_iso or gemini_iso,
            "服务端临时异常，建议稍后重试",
        )

    if gemini_html:
        low = gemini_html.lower()
        if "unusual traffic from your computer network" in low or "/sorry/index" in low:
            return (
                CheckStatus.ACCESS_RESTRICTED,
                "gemini.google.com 返回 Google 异常流量验证页面",
                policies_iso or gemini_iso,
                "出口 IP 触发风控验证",
            )
        if "gemini isn't currently supported in your country" in low or "not available in your country" in low:
            return (
                CheckStatus.REGION_RESTRICTED,
                "gemini.google.com 页面明确返回当前国家/地区不支持提示",
                policies_iso or gemini_iso or "RESTRICTED",
                "Gemini 网页版明确地区受限",
            )

    if policies_iso in HARD_UNSUPPORTED_ISO or gemini_iso in HARD_UNSUPPORTED_ISO:
        eff_iso = policies_iso if policies_iso in HARD_UNSUPPORTED_ISO else gemini_iso
        label = f"{eff_iso} (送中)" if eff_iso == "CN" else str(eff_iso)
        return (
            CheckStatus.REGION_RESTRICTED,
            f"Google 判定出口 IP 属于受限地区: Gemini={gemini_iso}(tz={gemini_tz}), Policies={policies_country}({policies_iso})",
            label,
            "个人 Gemini 网页版、Gemini API / AI Studio、Antigravity 均不支持该地区",
        )

    if api_status == "REGION_RESTRICTED":
        eff_iso = policies_iso or gemini_iso
        return (
            CheckStatus.REGION_RESTRICTED,
            f"Gemini API 明确返回地区受限 (User location is not supported); 网页双源: Gemini={gemini_iso}, Policies={policies_country}",
            f"{eff_iso} (API受限)" if eff_iso else "API受限",
            "Gemini Developer API 明确拒绝该出口 IP",
        )

    if gemini_iso in HK_MO_ISO or policies_iso in HK_MO_ISO:
        eff_iso = policies_iso if policies_iso in HK_MO_ISO else gemini_iso
        if strict_hk:
            return (
                CheckStatus.REGION_RESTRICTED,
                f"严格模式：Google 识别为 {policies_country or eff_iso} ({eff_iso})，Gemini API / AI Studio 不支持该地区",
                f"{eff_iso} (API受限)",
                "Gemini 网页版/Antigravity 通常支持，但 Gemini API / AI Studio 明确不支持港澳",
            )
        return (
            CheckStatus.PASS,
            f"Google 识别为 {policies_country or eff_iso} ({eff_iso})，Gemini 网页版与 Antigravity 支持",
            f"{eff_iso} (仅API受限)",
            "Gemini 网页版 & Antigravity 可用；注意 Gemini Developer API / AI Studio 不支持港澳",
        )

    if gemini_iso == "ZZ":
        if policies_iso in SUPPORTED_ISO:
            note = "Gemini 网页版 & Antigravity 可用（以 Google Policies 国家归属为准）"
            if api_status == "API_OK":
                note = "Gemini 网页版、Antigravity 与 Gemini API 均验证通过"
            return (
                CheckStatus.PASS,
                f"Google Policies 明确识别为支持地区 {policies_country} ({policies_iso})，Gemini 时区偏移={gemini_tz}（注: vXmutd=ZZ）",
                policies_iso,
                note,
            )
        return (
            CheckStatus.UNCERTAIN,
            f"Gemini vXmutd=ZZ (tz={gemini_tz}) 且 Google Policies 未返回已知地区 ({policies_country or '无'})，证据不足",
            "ZZ",
            "检测证据不足，请勿直接视为通过或受限",
        )

    if gemini_iso in SUPPORTED_ISO and policies_iso in SUPPORTED_ISO:
        eea_uk = {
            "DE", "FR", "NL", "BE", "LU", "CH", "AT", "ES", "PT", "IT", "PL", "CZ", "SK",
            "HU", "RO", "BG", "GR", "HR", "SI", "SE", "NO", "DK", "FI", "IS", "EE", "LV",
            "LT", "IE", "MT", "CY", "GB",
        }
        eff = gemini_iso if gemini_iso == policies_iso else f"{gemini_iso}/{policies_iso}"
        note = "Gemini 网页版、Antigravity 与 Gemini API 均支持该地区"
        if gemini_iso in eea_uk or policies_iso in eea_uk:
            note = "Gemini 网页版、Antigravity 与付费 API 支持；欧洲/英国区免费 API 层可能受限"
        if api_status == "API_OK":
            note += "（已通过 API Key 实测）"
        return (
            CheckStatus.PASS,
            f"Google 双源均识别为支持地区: Gemini={gemini_iso}, Policies={policies_country}({policies_iso})",
            eff,
            note,
        )

    if gemini_iso in SUPPORTED_ISO and not policies_iso:
        return (
            CheckStatus.PASS,
            f"Gemini 后端识别为支持地区 {gemini_iso}（Policies 未返回具体国家: {policies_country or '无'}）",
            gemini_iso,
            "Gemini 网页版与 Antigravity 支持（单源确认）",
        )

    if policies_iso in SUPPORTED_ISO and not gemini_iso:
        return (
            CheckStatus.UNCERTAIN,
            f"仅 Google Policies 识别为 {policies_country}({policies_iso})，未能解析 Gemini WIZ_global_data",
            policies_iso,
            "缺少 Gemini 后端特征字段，证据不足",
        )

    return (
        CheckStatus.UNCERTAIN,
        f"未提取到明确地区判定证据 (HTTP={gemini_http}, Gemini={gemini_iso}, Policies={policies_country})",
        policies_iso or gemini_iso,
        "证据不足，归类为无法确定",
    )


class GeminiRegionDetector:
    def __init__(self, settings: AppSettings, api_key: Optional[str] = None) -> None:
        self.settings = settings
        self.api_key = api_key if settings.detect_mode == DetectMode.API_ENHANCED.value else None
        self.paths = locate_v2rayn_paths(settings.v2rayn_dir)
        self.registry = VelocoreProcessRegistry()
        self._cancel_event = asyncio.Event()
        self._ip_futures: Dict[str, asyncio.Future] = {}

    def cancel(self) -> None:
        self._cancel_event.set()
        self.registry.kill_all()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    async def _fetch_geo_subregion(self, client: httpx.AsyncClient) -> Dict[str, Optional[str]]:
        try:
            r = await client.get("https://api.ip.sb/geoip", timeout=5.0)
            if r.status_code == 200:
                d = r.json()
                if d.get("country_code") and (d.get("region") or d.get("city")):
                    return {
                        "country": d.get("country_code"),
                        "region_code": d.get("region_code"),
                        "region_name": d.get("region"),
                        "city": d.get("city"),
                        "org": d.get("organization") or d.get("isp"),
                    }
        except Exception:
            pass

        try:
            r = await client.get("https://ipinfo.io/json", timeout=5.0)
            if r.status_code == 200:
                d = r.json()
                if d.get("country"):
                    return {
                        "country": d.get("country"),
                        "region_code": None,
                        "region_name": d.get("region"),
                        "city": d.get("city"),
                        "org": d.get("org"),
                    }
        except Exception:
            pass

        return {"country": None, "region_code": None, "region_name": None, "city": None, "org": None}

    async def _probe_google_endpoints(
        self,
        client: httpx.AsyncClient,
        node_name: str,
        exit_ip: Optional[str],
        cf_loc: Optional[str],
        t0: float,
    ) -> CheckResult:
        async def fetch_gem():
            try:
                return await client.get("https://gemini.google.com/app"), None
            except Exception as e:
                return None, e

        async def fetch_pol():
            try:
                return await client.get("https://policies.google.com/terms?hl=en"), None
            except Exception as e:
                return None, e

        async def fetch_api():
            if not self.api_key:
                return None, None
            try:
                r = await client.get(
                    "https://generativelanguage.googleapis.com/v1beta/models",
                    params={"pageSize": "1"},
                    headers={"x-goog-api-key": self.api_key},
                )
                if r.status_code == 200:
                    return "API_OK", "HTTP 200 (models.list 通过)"
                txt = r.text[:300]
                if "User location is not supported" in txt:
                    return "REGION_RESTRICTED", "HTTP 400 FAILED_PRECONDITION: User location is not supported"
                if "API_KEY_INVALID" in txt or r.status_code == 401:
                    return "AUTH_FAILED", "API Key 无效或未授权"
                if r.status_code == 429:
                    return "RATE_LIMITED", "API 返回 HTTP 429"
                return f"API_HTTP_{r.status_code}", f"API 返回 HTTP {r.status_code}"
            except Exception as e:
                return "API_ERR", f"API 请求异常: {type(e).__name__}"

        (r_gem, e_gem), (r_pol, _), (api_status, api_detail), geo = await asyncio.gather(
            fetch_gem(), fetch_pol(), fetch_api(), self._fetch_geo_subregion(client)
        )

        gem_http = r_gem.status_code if r_gem is not None else None
        gem_url = str(r_gem.url) if r_gem is not None else None
        gem_html = r_gem.text if r_gem is not None else None
        gem_iso, gem_tz, _ = parse_gemini_wiz(gem_html) if gem_html else (None, None, None)

        pol_country, pol_iso = (
            parse_policies_country(r_pol.text) if r_pol is not None and r_pol.status_code == 200 else (None, None)
        )

        status, reason, google_region, surface_note = evaluate_evidence(
            gemini_http=gem_http,
            gemini_url=gem_url,
            gemini_html=gem_html,
            gemini_iso=gem_iso,
            gemini_tz=gem_tz,
            policies_country=pol_country,
            policies_iso=pol_iso,
            detect_mode=self.settings.detect_mode,
            api_status=api_status,
            api_detail=api_detail,
        )

        if status == CheckStatus.CONNECT_FAILED and e_gem is not None:
            reason = f"连接 gemini.google.com 失败: {type(e_gem).__name__}"

        google_is_us = (
            status == CheckStatus.PASS
            and (google_region == "US" or pol_iso == "US" or gem_iso == "US")
        )
        sub = build_sub_region_info(
            google_is_us=google_is_us,
            gemini_tz_offset=gem_tz,
            geo_country=geo.get("country"),
            geo_region_code=geo.get("region_code"),
            geo_region_name=geo.get("region_name"),
            geo_city=geo.get("city"),
            geo_org=geo.get("org"),
        )

        now = time.time()
        return CheckResult(
            node=node_name,
            status=status.value,
            reason=reason,
            detect_mode=self.settings.detect_mode,
            google_region=google_region,
            gemini_iso=gem_iso,
            gemini_tz_offset=gem_tz,
            policies_country=pol_country,
            policies_iso=pol_iso,
            gemini_http_status=gem_http,
            gemini_final_url=gem_url,
            exit_ip=exit_ip,
            cf_loc=cf_loc,
            sub_region_label=sub["sub_region_label"],  # type: ignore
            us_state_key=sub["us_state_key"],          # type: ignore
            us_state_code=sub["us_state_code"],        # type: ignore
            us_state_name=sub["us_state_name"],        # type: ignore
            city=sub["city"],                          # type: ignore
            ip_org=sub["ip_org"],                      # type: ignore
            google_tz_label=sub["google_tz_label"],    # type: ignore
            tz_consistent=sub["tz_consistent"],        # type: ignore
            api_status=api_status,
            api_detail=api_detail,
            surface_note=surface_note,
            elapsed_ms=int((time.monotonic() - t0) * 1000),
            checked_at=datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M:%S"),
            checked_ts=now,
        )

    async def check_node(self, node: NodeInfo) -> CheckResult:
        t0 = time.monotonic()
        if self.is_cancelled:
            return CheckResult(node=node.name, status=CheckStatus.UNTESTED.value, reason="已取消")

        if self.settings.request_jitter_ms > 0:
            await asyncio.sleep(random.uniform(0, self.settings.request_jitter_ms / 1000.0))

        async with run_isolated_velocore(
            velocore_exe=self.paths["velocore_exe"],
            node_name=node.name,
            raw_velo_line=node.raw_velo_line,
            geoip_db=self.paths["geoip_db"],
            startup_timeout=min(6.0, self.settings.timeout_seconds),
            registry=self.registry,
        ) as proxy_url:
            if not proxy_url:
                now = time.time()
                return CheckResult(
                    node=node.name,
                    status=CheckStatus.CONNECT_FAILED.value,
                    reason="临时代理内核启动失败或端口未就绪",
                    detect_mode=self.settings.detect_mode,
                    elapsed_ms=int((time.monotonic() - t0) * 1000),
                    checked_at=datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M:%S"),
                    checked_ts=now,
                )

            headers = {
                "User-Agent": USER_AGENT,
                "Accept-Language": "en-US,en;q=0.9",
                "Accept-Encoding": "gzip, deflate",
            }
            timeout = httpx.Timeout(self.settings.timeout_seconds, connect=min(6.0, self.settings.timeout_seconds))

            last_result: Optional[CheckResult] = None
            for attempt in range(max(0, self.settings.retry_count) + 1):
                if self.is_cancelled:
                    return CheckResult(node=node.name, status=CheckStatus.UNTESTED.value, reason="已取消")

                try:
                    async with httpx.AsyncClient(
                        proxy=proxy_url,
                        headers=headers,
                        timeout=timeout,
                        follow_redirects=True,
                        trust_env=False,
                    ) as client:
                        exit_ip: Optional[str] = None
                        cf_loc: Optional[str] = None
                        try:
                            r_cf = await client.get("https://www.cloudflare.com/cdn-cgi/trace")
                            kv = dict(ln.split("=", 1) for ln in r_cf.text.strip().splitlines() if "=" in ln)
                            exit_ip = kv.get("ip")
                            cf_loc = kv.get("loc")
                        except Exception:
                            pass

                        owner_future: Optional[asyncio.Future] = None
                        if self.settings.dedup_exit_ip and exit_ip:
                            existing = self._ip_futures.get(exit_ip)
                            if existing is not None:
                                try:
                                    base_res: CheckResult = await existing
                                    if base_res.status not in (
                                        CheckStatus.CONNECT_FAILED.value,
                                        CheckStatus.RATE_LIMITED.value,
                                        CheckStatus.UNTESTED.value,
                                    ):
                                        now = time.time()
                                        cloned = CheckResult.from_dict(base_res.to_dict())
                                        cloned.node = node.name
                                        cloned.elapsed_ms = int((time.monotonic() - t0) * 1000)
                                        cloned.checked_at = datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M:%S")
                                        cloned.checked_ts = now
                                        cloned.dedup_from = base_res.node
                                        cloned.reason = f"[复用同出口 IP {exit_ip} 结果<-{base_res.node}] {base_res.reason}"
                                        return cloned
                                except Exception:
                                    pass
                            else:
                                loop = asyncio.get_running_loop()
                                owner_future = loop.create_future()
                                self._ip_futures[exit_ip] = owner_future

                        try:
                            res = await self._probe_google_endpoints(client, node.name, exit_ip, cf_loc, t0)
                            last_result = res
                            if owner_future is not None and not owner_future.done():
                                owner_future.set_result(res)
                            if res.status != CheckStatus.CONNECT_FAILED.value:
                                return res
                        except Exception as e:
                            if owner_future is not None and not owner_future.done():
                                owner_future.set_exception(e)
                            raise
                        finally:
                            if owner_future is not None and not owner_future.done():
                                owner_future.cancel()
                                self._ip_futures.pop(exit_ip or "", None)
                except Exception as e:
                    now = time.time()
                    last_result = CheckResult(
                        node=node.name,
                        status=CheckStatus.CONNECT_FAILED.value,
                        reason=f"请求异常: {type(e).__name__}",
                        detect_mode=self.settings.detect_mode,
                        elapsed_ms=int((time.monotonic() - t0) * 1000),
                        checked_at=datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M:%S"),
                        checked_ts=now,
                    )

                if attempt < self.settings.retry_count and not self.is_cancelled:
                    await asyncio.sleep(0.5 * (attempt + 1))

            assert last_result is not None
            return last_result

    async def check_many(
        self,
        nodes: List[NodeInfo],
        on_start: Optional[Callable[[str], None]] = None,
        on_result: Optional[Callable[[CheckResult, int, int], None]] = None,
    ) -> List[CheckResult]:
        self._cancel_event.clear()
        self._ip_futures.clear()
        total = len(nodes)
        sem = asyncio.Semaphore(max(1, self.settings.max_concurrency))
        done_count = 0

        async def _run_one(node: NodeInfo) -> Optional[CheckResult]:
            nonlocal done_count
            if self.is_cancelled:
                return None
            async with sem:
                if self.is_cancelled:
                    return None
                if on_start:
                    on_start(node.name)
                res = await self.check_node(node)
                if self.is_cancelled and res.status == CheckStatus.UNTESTED.value:
                    return None
                done_count += 1
                if on_result:
                    on_result(res, done_count, total)
                return res

        raw = await asyncio.gather(*(_run_one(n) for n in nodes), return_exceptions=False)
        return [r for r in raw if r is not None]
