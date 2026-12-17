"""Data models, status definitions, usage stats, and settings schema (v1.3.0)."""
from dataclasses import dataclass, asdict
from enum import Enum
from typing import Dict, Optional, Any


class CheckStatus(str, Enum):
    PASS = "准入通过"
    REGION_RESTRICTED = "地区受限"
    ACCESS_RESTRICTED = "访问受限"
    RATE_LIMITED = "请求受限"
    AUTH_FAILED = "身份认证失败"
    CONNECT_FAILED = "连接失败"
    UNCERTAIN = "无法确定"
    UNTESTED = "未测试"
    TESTING = "检测中"


STATUS_STYLE: Dict[str, tuple] = {
    CheckStatus.PASS.value: ("#146C2E", "#E6F6EC", 1),
    CheckStatus.TESTING.value: ("#1565C0", "#E8F1FD", 2),
    CheckStatus.REGION_RESTRICTED.value: ("#C62828", "#FDECEC", 3),
    CheckStatus.ACCESS_RESTRICTED.value: ("#C84B00", "#FFF0E5", 4),
    CheckStatus.RATE_LIMITED.value: ("#9A6700", "#FFF8DC", 5),
    CheckStatus.AUTH_FAILED.value: ("#AD1457", "#FCE4EC", 6),
    CheckStatus.CONNECT_FAILED.value: ("#6A3E7A", "#F4ECF7", 7),
    CheckStatus.UNCERTAIN.value: ("#455A64", "#ECEFF1", 8),
    CheckStatus.UNTESTED.value: ("#757575", "#FFFFFF", 9),
}


class DetectMode(str, Enum):
    STANDARD = "standard"
    STRICT_API = "strict_api"
    API_ENHANCED = "api_enhanced"


DETECT_MODE_LABELS: Dict[str, str] = {
    DetectMode.STANDARD.value: "标准模式（Gemini 网页版 / Antigravity，免认证）",
    DetectMode.STRICT_API.value: "严格模式（含 Gemini API / AI Studio，免认证，港澳记为受限）",
    DetectMode.API_ENHANCED.value: "API 增强模式（双源免认证 + 可选 Gemini API Key 校验）",
}


@dataclass
class NodeInfo:
    name: str
    protocol: str
    raw_velo_line: str
    v2rayn_delay_ms: Optional[int] = None
    v2rayn_ip_info: Optional[str] = None
    is_active_in_v2rayn: bool = False
    is_us: bool = False


@dataclass
class NodeUsage:
    use_count: int = 0
    pinned: bool = False
    last_used_at: str = ""

    @property
    def is_favorite(self) -> bool:
        return self.pinned or self.use_count > 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "NodeUsage":
        return cls(
            use_count=int(data.get("use_count", 0) or 0),
            pinned=bool(data.get("pinned", False)),
            last_used_at=str(data.get("last_used_at", "") or ""),
        )


@dataclass
class CheckResult:
    node: str
    status: str = CheckStatus.UNTESTED.value
    reason: str = ""
    detect_mode: str = DetectMode.STANDARD.value
    google_region: Optional[str] = None
    gemini_iso: Optional[str] = None
    gemini_tz_offset: Optional[int] = None
    policies_country: Optional[str] = None
    policies_iso: Optional[str] = None
    gemini_http_status: Optional[int] = None
    gemini_final_url: Optional[str] = None
    exit_ip: Optional[str] = None
    cf_loc: Optional[str] = None
    sub_region_label: Optional[str] = None
    us_state_key: Optional[str] = None
    us_state_code: Optional[str] = None
    us_state_name: Optional[str] = None
    city: Optional[str] = None
    ip_org: Optional[str] = None
    google_tz_label: Optional[str] = None
    tz_consistent: Optional[bool] = None
    # v1.5.0: Optional on-demand IP Purity fields (never populated during fast Gemini scan)
    purity_score: Optional[int] = None
    purity_label: Optional[str] = None        # e.g. "95 · 极佳(住宅)"
    purity_summary: str = ""
    api_status: Optional[str] = None
    api_detail: Optional[str] = None
    surface_note: str = ""
    elapsed_ms: int = 0
    checked_at: str = ""
    checked_ts: float = 0.0
    dedup_from: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CheckResult":
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered)


@dataclass
class AppSettings:
    v2rayn_dir: str = ""  # Auto-detected on startup
    timeout_seconds: float = 8.0
    max_concurrency: int = 12
    retry_count: int = 1
    result_ttl_hours: int = 24
    detect_mode: str = DetectMode.STANDARD.value
    dedup_exit_ip: bool = True
    request_jitter_ms: int = 25
    restore_last_results_on_startup: bool = False  # Default False: fresh state on startup/refresh!
    auto_launch_v2rayn: bool = True                # Auto-start v2rayN in background if not running
    auto_hide_v2rayn_window: bool = True           # Hide v2rayN taskbar window to background/tray automatically

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AppSettings":
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered)
