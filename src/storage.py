"""Persistent storage with portable mode, cache TTL, and Windows DPAPI secret encryption."""
import base64
import json
import os
import sys
import time
from pathlib import Path
from typing import Dict, Optional

from .models import AppSettings, CheckResult, CheckStatus

try:
    import win32crypt  # type: ignore
except Exception:
    win32crypt = None


def app_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def is_portable_mode() -> bool:
    return (app_base_dir() / "portable.flag").is_file()


def default_data_dir() -> Path:
    if is_portable_mode():
        return app_base_dir() / "data"
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        return Path(local_app) / "v2rayN-Gemini-Checker"
    return Path.home() / ".v2rayn-gemini-checker"


class AppStorage:
    def __init__(self, data_dir: Optional[Path] = None) -> None:
        self.data_dir = Path(data_dir) if data_dir else default_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.settings_path = self.data_dir / "settings.json"
        self.results_path = self.data_dir / "results_cache.json"
        self.secret_path = self.data_dir / "api_key.dpapi"

    def load_settings(self) -> AppSettings:
        if not self.settings_path.is_file():
            return AppSettings()
        try:
            with open(self.settings_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return AppSettings.from_dict(data)
        except Exception:
            return AppSettings()

    def save_settings(self, settings: AppSettings) -> None:
        tmp = self.settings_path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(settings.to_dict(), f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.settings_path)

    def load_results(self, ttl_hours: int = 24) -> Dict[str, CheckResult]:
        if not self.results_path.is_file():
            return {}
        try:
            with open(self.results_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except Exception:
            return {}

        now = time.time()
        ttl_seconds = max(0, ttl_hours) * 3600
        valid: Dict[str, CheckResult] = {}
        for node_name, item in raw.items():
            try:
                res = CheckResult.from_dict(item)
                if res.status == CheckStatus.TESTING.value:
                    res.status = CheckStatus.UNTESTED.value
                if ttl_seconds > 0 and res.checked_ts > 0 and (now - res.checked_ts) > ttl_seconds:
                    continue
                valid[node_name] = res
            except Exception:
                continue
        return valid

    def save_results(self, results: Dict[str, CheckResult]) -> None:
        payload = {
            name: res.to_dict()
            for name, res in results.items()
            if res.status not in (CheckStatus.UNTESTED.value, CheckStatus.TESTING.value)
        }
        tmp = self.results_path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.results_path)

    def clear_results(self) -> None:
        if self.results_path.is_file():
            self.results_path.unlink()

    def has_api_key(self) -> bool:
        return self.secret_path.is_file() and self.secret_path.stat().st_size > 0

    def save_api_key(self, api_key: str) -> None:
        key = api_key.strip()
        if not key:
            self.delete_api_key()
            return
        if win32crypt is None:
            raise RuntimeError("当前环境缺少 Windows DPAPI (win32crypt)，拒绝明文保存敏感凭据")
        blob = win32crypt.CryptProtectData(
            key.encode("utf-8"),
            "v2rayN-Gemini-Checker API Key",
            None,
            None,
            None,
            0,
        )
        encoded = base64.b64encode(blob).decode("ascii")
        tmp = self.secret_path.with_suffix(".tmp")
        with open(tmp, "w", encoding="ascii") as f:
            f.write(encoded)
        os.replace(tmp, self.secret_path)

    def load_api_key(self) -> Optional[str]:
        if not self.has_api_key() or win32crypt is None:
            return None
        try:
            encoded = self.secret_path.read_text(encoding="ascii").strip()
            blob = base64.b64decode(encoded)
            _, plaintext = win32crypt.CryptUnprotectData(blob, None, None, None, 0)
            return plaintext.decode("utf-8").strip() or None
        except Exception:
            return None

    def delete_api_key(self) -> None:
        if self.secret_path.is_file():
            self.secret_path.unlink()
