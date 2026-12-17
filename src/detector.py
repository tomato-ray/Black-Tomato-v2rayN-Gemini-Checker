"""
High-Speed Gemini Region Availability Detection Engine (v1.3.0).
Key architectural speedups:
1. Single-wave full concurrency (gemini stream + policies stream + api.ip.sb geoip simultaneously;
   eliminates old serial cloudflare trace blocking wave).
2. HTTP stream early-abort on gemini.google.com/app (~150KB vs 874KB full download) and
   policies.google.com/terms (stops immediately upon matching Country version).
3. Preemptive exit-IP deduplication: if fast geoip returns an already-verified exit IP,
   in-flight Google streams are cancelled immediately to save time & prevent 429s.
4. Three-tier Fast Recommend waterfall (Favorites -> US -> All Others) that stops the
   instant the first passing node is found and kills remaining temp cores immediately.
"""
import asyncio
import json
import random
import re
import time
from datetime import datetime
from typing import Callable, Dict, List, Optional, Set, Tuple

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

_RE_VXMUTD = re.compile(r'"vXmutd"\s*:\s*"%\.@\.\\"([A-Z]{2})\\"')
_RE_RTQCXC = re.compile(r'"rtQCxc"\s*:\s*(-?\d+)')
_RE_POL_TAG = re.compile(r"country version[^<]*<[^>]*>([^<]+)<", re.I)
_RE_POL_PLAIN = re.compile(r"Country version:\s*([^<\n]+)")


def parse_gemini_wiz(html: str) -> Tuple[Optional[str], Optional[int], Optional[str]]:
    # Fast regex path first (works identically on streamed partial HTML or full HTML)
    m_iso = _RE_VXMUTD.search(html)
    m_tz = _RE_RTQCXC.search(html)
    if m_iso:
        return m_iso.group(1), (int(m_tz.group(1)) if m_tz else None), None

    m_wiz = re.search(r"window\.WIZ_global_data\s*=\s*(\{.*?\});", html, re.S)
    if not m_wiz:
        return None, None, "未找到 WIZ_global_data"
    try:
        wiz = json.loads(m_wiz.group(1))
    except Exception as e:
        return None, None, f"WIZ JSON 解析失败: {e}"
    v_raw = wiz.get("vXmutd")
    iso = None
    if isinstance(v_raw, str):
        m_cc = re.search(r'"([A-Z]{2})"', v_raw)
        if m_cc:
            iso = m_cc.group(1)
    tz = wiz.get("rtQCxc")
    return iso, (tz if isinstance(tz, int) else None), None


def parse_policies_country(html: str) -> Tuple[Optional[str], Optional[str]]:
    m = _RE_POL_TAG.search(html) or _RE_POL_PLAIN.search(html)
    if not m:
        return None, None
    name = m.group(1).strip()
    return name, POLICIES_NAME_TO_ISO.get(name.lower())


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
        return CheckStatus.AUTH_FAILED, f"Gemini API Key 身份认证失败: {api_detail or 'API_KEY_INVALID'}", policies_iso or gemini_iso, "身份认证失败不等同于地区受限"
    if gemini_http == 429 or api_status == "RATE_LIMITED":
        return CheckStatus.RATE_LIMITED, "Google 接口返回 HTTP 429（请求频率受限，请降低并发后重试）", policies_iso or gemini_iso, "频率受限不等同于地区受限"
    if gemini_url and ("/sorry/" in gemini_url.lower() or "ipv4.google.com/sorry" in gemini_url.lower()):
        return CheckStatus.ACCESS_RESTRICTED, f"gemini.google.com 触发 Google 人机验证/风控拦截 ({gemini_url})", policies_iso or gemini_iso, "出口 IP 存在风控限制"
    if gemini_http == 403:
        return CheckStatus.ACCESS_RESTRICTED, "gemini.google.com 返回 HTTP 403（访问受限/IP 风控）", policies_iso or gemini_iso, "访问受限"
    if gemini_http is None:
        return CheckStatus.CONNECT_FAILED, "无法完成到 gemini.google.com 的有效网络请求", None, ""
    if gemini_http >= 500:
        return CheckStatus.UNCERTAIN, f"gemini.google.com 返回服务端错误 HTTP {gemini_http}", policies_iso or gemini_iso, "服务端临时异常"

    if gemini_html:
        low = gemini_html.lower()
        if "unusual traffic from your computer network" in low or "/sorry/index" in low:
            return CheckStatus.ACCESS_RESTRICTED, "gemini.google.com 返回异常流量验证页面", policies_iso or gemini_iso, "出口 IP 触发风控验证"
        if "gemini isn't currently supported in your country" in low or "not available in your country" in low:
            return CheckStatus.REGION_RESTRICTED, "gemini.google.com 页面明确提示当前地区不支持", policies_iso or gemini_iso or "RESTRICTED", "Gemini 网页版明确地区受限"

    if policies_iso in HARD_UNSUPPORTED_ISO or gemini_iso in HARD_UNSUPPORTED_ISO:
        eff_iso = policies_iso if policies_iso in HARD_UNSUPPORTED_ISO else gemini_iso
        label = f"{eff_iso} (送中)" if eff_iso == "CN" else str(eff_iso)
        return CheckStatus.REGION_RESTRICTED, f"Google 判定出口 IP 属于受限地区: Gemini={gemini_iso}(tz={gemini_tz}), Policies={policies_country}({policies_iso})", label, "个人 Gemini 网页版、Gemini API / AI Studio、Antigravity 均不支持"

    if api_status == "REGION_RESTRICTED":
        eff_iso = policies_iso or gemini_iso
        return CheckStatus.REGION_RESTRICTED, f"Gemini API 明确返回地区受限; 网页双源: Gemini={gemini_iso}, Policies={policies_country}", f"{eff_iso} (API受限)" if eff_iso else "API受限", "Gemini Developer API 明确拒绝该出口 IP"

    if gemini_iso in HK_MO_ISO or policies_iso in HK_MO_ISO:
        eff_iso = policies_iso if policies_iso in HK_MO_ISO else gemini_iso
        if strict_hk:
            return CheckStatus.REGION_RESTRICTED, f"严格模式：Google 识别为 {policies_country or eff_iso} ({eff_iso})，Gemini API / AI Studio 不支持", f"{eff_iso} (API受限)", "Gemini API / AI Studio 不支持港澳"
        return CheckStatus.PASS, f"Google 识别为 {policies_country or eff_iso} ({eff_iso})，Gemini 网页版与 Antigravity 支持", f"{eff_iso} (仅API受限)", "Gemini 网页版 & Antigravity 可用；注意 Gemini API / AI Studio 不支持港澳"

    if gemini_iso == "ZZ":
        if policies_iso in SUPPORTED_ISO:
            note = "Gemini 网页版 & Antigravity 可用（以 Google Policies 国家归属为准）"
            if api_status == "API_OK":
                note = "Gemini 网页版、Antigravity 与 Gemini API 均验证通过"
            return CheckStatus.PASS, f"Google Policies 明确识别为支持地区 {policies_country} ({policies_iso})，时区偏移={gemini_tz}（注: vXmutd=ZZ）", policies_iso, note
        return CheckStatus.UNCERTAIN, f"Gemini vXmutd=ZZ (tz={gemini_tz}) 且 Google Policies 未返回已知地区 ({policies_country or '无'})", "ZZ", "证据不足"

    if gemini_iso in SUPPORTED_ISO and policies_iso in SUPPORTED_ISO:
        eea_uk = {"DE", "FR", "NL", "BE", "LU", "CH", "AT", "ES", "PT", "IT", "PL", "CZ", "SK", "HU", "RO", "BG", "GR", "HR", "SI", "SE", "NO", "DK", "FI", "IS", "EE", "LV", "LT", "IE", "MT", "CY", "GB"}
        eff = gemini_iso if gemini_iso == policies_iso else f"{gemini_iso}/{policies_iso}"
        note = "Gemini 网页版、Antigravity 与付费 API 支持；欧洲/英国区免费 API 层可能受限" if (gemini_iso in eea_uk or policies_iso in eea_uk) else "Gemini 网页版、Antigravity 与 Gemini API 均支持该地区"
        if api_status == "API_OK":
            note += "（已通过 API Key 实测）"
        return CheckStatus.PASS, f"Google 双源均识别为支持地区: Gemini={gemini_iso}, Policies={policies_country}({policies_iso})", eff, note

    if gemini_iso in SUPPORTED_ISO and not policies_iso:
        return CheckStatus.PASS, f"Gemini 后端识别为支持地区 {gemini_iso}（Policies 未返回: {policies_country or '无'}）", gemini_iso, "Gemini 网页版与 Antigravity 支持（单源确认）"

    if policies_iso in SUPPORTED_ISO and not gemini_iso:
        return CheckStatus.UNCERTAIN, f"仅 Google Policies 识别为 {policies_country}({policies_iso})，未能解析 Gemini WIZ_global_data", policies_iso, "缺少 Gemini 后端特征字段，证据不足"

    return CheckStatus.UNCERTAIN, f"未提取到明确地区判定证据 (HTTP={gemini_http}, Gemini={gemini_iso}, Policies={policies_country})", policies_iso or gemini_iso, "证据不足，归类为无法确定"


class GeminiRegionDetector:
    def __init__(self, settings: AppSettings, api_key: Optional[str] = None) -> None:
        self.settings = settings
        self.api_key = api_key if settings.detect_mode == DetectMode.API_ENHANCED.value else None
        self.paths = locate_v2rayn_paths(settings.v2rayn_dir)
        self.registry = VelocoreProcessRegistry()
        self._cancel_event = asyncio.Event()
        # Completed results indexed by exit_ip for preemptive deduplication
        self._ip_completed: Dict[str, CheckResult] = {}

    def cancel(self) -> None:
        self._cancel_event.set()
        self.registry.kill_all()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    async def _fetch_gem_stream(self, client: httpx.AsyncClient) -> Tuple[Optional[int], Optional[str], Optional[str], Optional[str], Optional[int], Optional[Exception]]:
        """Stream gemini.google.com/app and abort early once vXmutd & rtQCxc are extracted (~150KB vs 874KB)."""
        try:
            async with client.stream("GET", "https://gemini.google.com/app") as r:
                status = r.status_code
                url = str(r.url)
                if status != 200 or "/sorry/" in url.lower():
                    body = ""
                    async for chunk in r.aiter_text(chunk_size=8192):
                        body += chunk
                        if len(body) > 32000:
                            break
                    return status, url, body, None, None, None

                buf = ""
                iso: Optional[str] = None
                tz: Optional[int] = None
                async for chunk in r.aiter_text(chunk_size=16384):
                    buf += chunk
                    if iso is None:
                        m = _RE_VXMUTD.search(buf)
                        if m:
                            iso = m.group(1)
                    if tz is None:
                        m = _RE_RTQCXC.search(buf)
                        if m:
                            tz = int(m.group(1))
                    if iso is not None and tz is not None:
                        break
                    if len(buf) > 280000:
                        break
                if iso is None:
                    iso, tz2, _ = parse_gemini_wiz(buf)
                    if tz is None:
                        tz = tz2
                return status, url, buf[:8000], iso, tz, None
        except asyncio.CancelledError:
            raise
        except Exception as e:
            return None, None, None, None, None, e

    async def _fetch_pol_stream(self, client: httpx.AsyncClient) -> Tuple[Optional[str], Optional[str]]:
        """Stream policies.google.com/terms?hl=en and abort early as soon as Country version appears."""
        try:
            async with client.stream("GET", "https://policies.google.com/terms?hl=en") as r:
                if r.status_code != 200:
                    return None, None
                buf = ""
                async for chunk in r.aiter_text(chunk_size=16384):
                    buf += chunk
                    country, iso = parse_policies_country(buf)
                    if country:
                        return country, iso
                    if len(buf) > 520000:
                        break
                return None, None
        except asyncio.CancelledError:
            raise
        except Exception:
            return None, None

    async def _fetch_geo_fast(self, client: httpx.AsyncClient) -> Dict[str, Optional[str]]:
        """Single fast request for exit IP + US state + city + org (eliminates separate cf_trace round-trip!)."""
        try:
            r = await client.get("https://api.ip.sb/geoip", timeout=3.2)
            if r.status_code == 200:
                d = r.json()
                if d.get("ip"):
                    return {
                        "ip": d.get("ip"),
                        "country": d.get("country_code"),
                        "region_code": d.get("region_code"),
                        "region_name": d.get("region"),
                        "city": d.get("city"),
                        "org": d.get("organization") or d.get("isp"),
                    }
        except asyncio.CancelledError:
            raise
        except Exception:
            pass

        try:
            r = await client.get("https://ipinfo.io/json", timeout=3.0)
            if r.status_code == 200:
                d = r.json()
                if d.get("ip"):
                    return {
                        "ip": d.get("ip"),
                        "country": d.get("country"),
                        "region_code": None,
                        "region_name": d.get("region"),
                        "city": d.get("city"),
                        "org": d.get("org"),
                    }
        except asyncio.CancelledError:
            raise
        except Exception:
            pass

        return {"ip": None, "country": None, "region_code": None, "region_name": None, "city": None, "org": None}

    async def _fetch_api(self, client: httpx.AsyncClient) -> Tuple[Optional[str], Optional[str]]:
        if not self.api_key:
            return None, None
        try:
            r = await client.get(
                "https://generativelanguage.googleapis.com/v1beta/models",
                params={"pageSize": "1"},
                headers={"x-goog-api-key": self.api_key},
                timeout=5.0,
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
        except asyncio.CancelledError:
            raise
        except Exception as e:
            return "API_ERR", f"API 请求异常: {type(e).__name__}"

    async def _probe_one_wave(self, client: httpx.AsyncClient, node_name: str, t0: float) -> CheckResult:
        """
        Single parallel wave: start gemini stream, policies stream, optional API, and geoip AT ONCE!
        If geoip finishes first and its exit_ip is already verified in this batch, preemptively cancel
        the in-flight Google streams to save time & avoid duplicate requests.
        """
        t_gem = asyncio.create_task(self._fetch_gem_stream(client))
        t_pol = asyncio.create_task(self._fetch_pol_stream(client))
        t_geo = asyncio.create_task(self._fetch_geo_fast(client))
        t_api = asyncio.create_task(self._fetch_api(client)) if self.api_key else None

        all_tasks = [t for t in (t_gem, t_pol, t_geo, t_api) if t is not None]
        try:
            # Wait for geoip OR google tasks; check preemptive dedup when geoip resolves!
            geo: Dict[str, Optional[str]] = {"ip": None, "country": None, "region_code": None, "region_name": None, "city": None, "org": None}
            if self.settings.dedup_exit_ip:
                done, _ = await asyncio.wait([t_geo, t_gem], return_when=asyncio.FIRST_COMPLETED)
                if t_geo in done and not t_geo.cancelled():
                    geo = t_geo.result()
                    exit_ip = geo.get("ip")
                    if exit_ip and exit_ip in self._ip_completed:
                        base_res = self._ip_completed[exit_ip]
                        # Preemptively cancel in-flight Google requests!
                        for t in (t_gem, t_pol, t_api):
                            if t is not None and not t.done():
                                t.cancel()
                        await asyncio.gather(*(t for t in (t_gem, t_pol, t_api) if t is not None), return_exceptions=True)
                        now = time.time()
                        cloned = CheckResult.from_dict(base_res.to_dict())
                        cloned.node = node_name
                        cloned.elapsed_ms = int((time.monotonic() - t0) * 1000)
                        cloned.checked_at = datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M:%S")
                        cloned.checked_ts = now
                        cloned.dedup_from = base_res.node
                        cloned.reason = f"[抢占复用同出口 IP {exit_ip}←{base_res.node}] {base_res.reason}"
                        return cloned

            gem_http, gem_url, gem_html, gem_iso, gem_tz, e_gem = await t_gem
            pol_country, pol_iso = await t_pol
            api_status, api_detail = (await t_api) if t_api is not None else (None, None)

            # Never let a slow GeoIP block the result once Google probes are already finished
            if t_geo.done():
                geo = t_geo.result()
            else:
                try:
                    geo = await asyncio.wait_for(t_geo, timeout=0.8)
                except Exception:
                    if not t_geo.done():
                        t_geo.cancel()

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

            google_is_us = status == CheckStatus.PASS and (google_region == "US" or pol_iso == "US" or gem_iso == "US")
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
            res = CheckResult(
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
                exit_ip=geo.get("ip"),
                cf_loc=geo.get("country"),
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

            if (
                self.settings.dedup_exit_ip
                and res.exit_ip
                and res.status not in (CheckStatus.CONNECT_FAILED.value, CheckStatus.RATE_LIMITED.value, CheckStatus.UNTESTED.value)
            ):
                self._ip_completed.setdefault(res.exit_ip, res)
            return res
        finally:
            for t in all_tasks:
                if not t.done():
                    t.cancel()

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
            startup_timeout=min(4.0, self.settings.timeout_seconds),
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
            timeout = httpx.Timeout(self.settings.timeout_seconds, connect=min(5.0, self.settings.timeout_seconds))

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
                        res = await self._probe_one_wave(client, node.name, t0)
                        last_result = res
                        if res.status != CheckStatus.CONNECT_FAILED.value:
                            return res
                except asyncio.CancelledError:
                    return CheckResult(node=node.name, status=CheckStatus.UNTESTED.value, reason="已取消")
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
                    await asyncio.sleep(0.35 * (attempt + 1))

            assert last_result is not None
            return last_result

    async def check_many(
        self,
        nodes: List[NodeInfo],
        on_start: Optional[Callable[[str], None]] = None,
        on_result: Optional[Callable[[CheckResult, int, int], None]] = None,
    ) -> List[CheckResult]:
        self._cancel_event.clear()
        self._ip_completed.clear()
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

    async def fast_recommend(
        self,
        tiers: List[Tuple[str, List[NodeInfo]]],
        exclude_names: Optional[Set[str]] = None,
        on_tier: Optional[Callable[[str, int], None]] = None,
        on_start: Optional[Callable[[str], None]] = None,
        on_result: Optional[Callable[[CheckResult, int, int], None]] = None,
    ) -> Tuple[Optional[str], Optional[CheckResult]]:
        """
        Three-tier waterfall recommendation (Favorites -> US -> All Others).
        Tests each tier in fast concurrent bursts and STOPS IMMEDIATELY upon the first PASS!
        """
        self._cancel_event.clear()
        self._ip_completed.clear()
        seen: Set[str] = set(exclude_names or set())
        burst_size = max(2, min(6, self.settings.max_concurrency))

        # Count total distinct candidates across all tiers for progress display
        dedup_tiers: List[Tuple[str, List[NodeInfo]]] = []
        total_candidates = 0
        for tier_name, tier_nodes in tiers:
            filtered = []
            for n in tier_nodes:
                if n.name not in seen:
                    seen.add(n.name)
                    filtered.append(n)
            if filtered:
                dedup_tiers.append((tier_name, filtered))
                total_candidates += len(filtered)

        done_count = 0
        for tier_name, tier_nodes in dedup_tiers:
            if self.is_cancelled:
                return None, None
            if on_tier:
                on_tier(tier_name, len(tier_nodes))

            # Process this tier in waves of `burst_size`; stop immediately on first PASS!
            for offset in range(0, len(tier_nodes), burst_size):
                if self.is_cancelled:
                    return None, None
                wave = tier_nodes[offset : offset + burst_size]
                tasks: List[asyncio.Task] = []
                for n in wave:
                    if on_start:
                        on_start(n.name)
                    tasks.append(asyncio.create_task(self.check_node(n)))

                winner: Optional[CheckResult] = None
                pending = set(tasks)
                try:
                    while pending and not self.is_cancelled:
                        finished, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                        for t in finished:
                            if t.cancelled():
                                continue
                            res: CheckResult = t.result()
                            if res.status == CheckStatus.UNTESTED.value:
                                continue
                            done_count += 1
                            if on_result:
                                on_result(res, done_count, total_candidates)
                            if res.status == CheckStatus.PASS.value and winner is None:
                                winner = res
                                # Stop immediately! Cancel remaining in-flight tasks & temp cores
                                self.cancel()
                                break
                        if winner is not None:
                            break
                finally:
                    for t in pending:
                        t.cancel()
                    if pending:
                        await asyncio.gather(*pending, return_exceptions=True)

                if winner is not None:
                    return tier_name, winner

        return None, None
