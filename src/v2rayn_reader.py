"""
Read-only loader for local v2rayN (velocore edition) node list and metadata.
Strictly NEVER modifies guiNDB.db, guiNConfig.json, or velo-nodes.conf.
"""
import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .models import NodeInfo

_US_NAME_RE = re.compile(r"(?<![A-Za-z])(US|USA|United\s*States)(?![A-Za-z])", re.I)


def is_us_node(node: NodeInfo) -> bool:
    name = node.name or ""
    if "美国" in name or "🇺🇸" in name:
        return True
    if _US_NAME_RE.search(name):
        return True
    return False


def locate_v2rayn_paths(v2rayn_dir: str) -> Dict[str, Path]:
    base = Path(v2rayn_dir)
    return {
        "base": base,
        "velocore_exe": base / "bin" / "velocore" / "velocore.exe",
        "geoip_db": base / "bin" / "Country.mmdb",
        "velo_nodes_conf": base / "binConfigs" / "velo-nodes.conf",
        "db_path": base / "guiConfigs" / "guiNDB.db",
        "gui_config": base / "guiConfigs" / "guiNConfig.json",
    }


def validate_v2rayn_dir(v2rayn_dir: str) -> Tuple[bool, str]:
    if not v2rayn_dir or not v2rayn_dir.strip():
        return False, "尚未配置 v2rayN 安装目录"
    paths = locate_v2rayn_paths(v2rayn_dir)
    if not paths["velocore_exe"].is_file():
        return False, f"未找到代理内核: {paths['velocore_exe']}"
    if not paths["velo_nodes_conf"].is_file():
        return False, f"未找到节点配置文件: {paths['velo_nodes_conf']}"
    return True, "就绪"


def _find_running_v2rayn_dirs() -> List[Path]:
    if os.name != "nt":
        return []
    found: List[Path] = []
    try:
        import win32api  # type: ignore
        import win32con  # type: ignore
        import win32process  # type: ignore

        for pid in win32process.EnumProcesses():
            if not pid:
                continue
            handle = None
            try:
                handle = win32api.OpenProcess(
                    win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, pid
                )
                exe_path = win32process.GetModuleFileNameEx(handle, 0)
                p = Path(exe_path)
                low = p.name.lower()
                if low == "v2rayn.exe":
                    found.append(p.parent)
                elif low == "velocore.exe" and p.parent.parent.name.lower() == "bin":
                    found.append(p.parent.parent.parent)
            except Exception:
                continue
            finally:
                if handle is not None:
                    try:
                        win32api.CloseHandle(handle)
                    except Exception:
                        pass
    except Exception:
        pass
    return found


def auto_detect_v2rayn_dir(preferred_dir: Optional[str] = None) -> Optional[str]:
    candidates: List[Path] = []
    if preferred_dir and preferred_dir.strip():
        candidates.append(Path(preferred_dir))

    candidates.extend(_find_running_v2rayn_dirs())

    app_dir = (
        Path(sys.executable).resolve().parent
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parent.parent
    )
    candidates.extend(
        [
            app_dir,
            app_dir.parent,
            app_dir / "v2rayN",
            app_dir.parent / "v2rayN",
            app_dir.parent / "vpn",
        ]
    )

    for drive in ("C:", "D:", "E:", "F:"):
        candidates.append(Path(f"{drive}\\v2rayN"))
        candidates.append(Path(f"{drive}\\vpn"))
        candidates.append(Path(f"{drive}\\Tools\\v2rayN"))
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        candidates.append(Path(local_app) / "Programs" / "v2rayN")
    user_profile = os.environ.get("USERPROFILE")
    if user_profile:
        candidates.append(Path(user_profile) / "Desktop" / "v2rayN")
        candidates.append(Path(user_profile) / "Downloads" / "v2rayN")

    seen = set()
    for c in candidates:
        try:
            norm = str(c.resolve()) if c.exists() else str(c)
        except Exception:
            norm = str(c)
        key = norm.lower()
        if key in seen:
            continue
        seen.add(key)
        ok, _ = validate_v2rayn_dir(norm)
        if ok:
            return norm
    return None


def _read_db_metadata(db_path: Path, gui_config_path: Path) -> Tuple[Dict[str, Tuple[Optional[int], Optional[str]]], Optional[str]]:
    meta: Dict[str, Tuple[Optional[int], Optional[str]]] = {}
    active_remarks: Optional[str] = None

    active_index_id: Optional[str] = None
    if gui_config_path.is_file():
        try:
            with open(gui_config_path, "r", encoding="utf-8", errors="replace") as f:
                cfg = json.load(f)
            active_index_id = cfg.get("IndexId")
        except Exception:
            pass

    if not db_path.is_file():
        return meta, active_remarks

    try:
        uri = f"file:{db_path.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=3.0)
        cur = conn.cursor()
        rows = cur.execute(
            """
            SELECT p.IndexId, p.Remarks, e.Delay, e.IpInfo
            FROM ProfileItem p
            LEFT JOIN ProfileExItem e ON p.IndexId = e.IndexId
            """
        ).fetchall()
        for idx_id, remarks, delay, ip_info in rows:
            if remarks:
                delay_val = delay if isinstance(delay, int) and delay > 0 else None
                ip_val = ip_info if ip_info and str(ip_info).lower() != "none" else None
                meta[remarks.strip()] = (delay_val, ip_val)
                if active_index_id and idx_id == active_index_id:
                    active_remarks = remarks.strip()
        conn.close()
    except Exception:
        pass

    return meta, active_remarks


def load_nodes_from_v2rayn(v2rayn_dir: str) -> List[NodeInfo]:
    paths = locate_v2rayn_paths(v2rayn_dir)
    conf_path = paths["velo_nodes_conf"]
    if not conf_path.is_file():
        raise FileNotFoundError(f"节点配置文件不存在: {conf_path}")

    meta, active_remarks = _read_db_metadata(paths["db_path"], paths["gui_config"])

    nodes: List[NodeInfo] = []
    in_proxy = False
    with open(conf_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#") or s.startswith(";"):
                continue
            if s.startswith("["):
                in_proxy = s.lower() == "[proxy]"
                continue
            if in_proxy and "=" in s:
                name_part, rest = s.split("=", 1)
                name = name_part.strip()
                proto = rest.strip().split(",", 1)[0].strip() if rest.strip() else "unknown"
                delay_ms, ip_info = meta.get(name, (None, None))
                nodes.append(
                    NodeInfo(
                        name=name,
                        protocol=proto,
                        raw_velo_line=s,
                        v2rayn_delay_ms=delay_ms,
                        v2rayn_ip_info=ip_info,
                        is_active_in_v2rayn=(name == active_remarks),
                    )
                )
    return nodes
