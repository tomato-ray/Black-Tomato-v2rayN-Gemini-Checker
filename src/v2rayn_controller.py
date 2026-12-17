"""
Live v2rayN / velocore controller (v1.5.0).
- Reads api-listen dynamically from binConfigs/config.json.
- Hot-switches active node in <5ms via PUT /proxies/proxy.
- Launches v2rayN.exe silently in background when offline.
- Safely hides v2rayN's main window from the Windows taskbar (ShowWindow SW_HIDE) while keeping
  v2rayN.exe, its system tray icon (H.NotifyIcon), and velocore.exe running undisturbed.
"""
import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Set, Tuple

import httpx


@dataclass
class LiveProxyState:
    online: bool = False
    current_node: Optional[str] = None
    mode: Optional[str] = None
    mixed_port: Optional[int] = None
    api_addr: str = "127.0.0.1:30813"
    available_count: int = 0
    error: str = ""


def parse_api_and_mixed(v2rayn_dir: str) -> Tuple[str, Optional[int]]:
    api_addr = "127.0.0.1:30813"
    mixed_port: Optional[int] = 30808
    cfg_path = Path(v2rayn_dir) / "binConfigs" / "config.json"
    if not cfg_path.is_file():
        return api_addr, mixed_port
    try:
        txt = cfg_path.read_text(encoding="utf-8", errors="replace")
        m_api = re.search(r"^\s*api-listen\s*=\s*([^\s#;]+)", txt, re.M | re.I)
        if m_api:
            api_addr = m_api.group(1).strip().strip('"')
        m_mix = re.search(r"^\s*mixed-listen\s*=\s*[^:\s#;]+:(\d+)", txt, re.M | re.I)
        if m_mix:
            mixed_port = int(m_mix.group(1))
    except Exception:
        pass
    return api_addr, mixed_port


def get_live_status(v2rayn_dir: str, timeout: float = 0.8) -> LiveProxyState:
    api_addr, mixed_port = parse_api_and_mixed(v2rayn_dir)
    base = f"http://{api_addr}"
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as c:
            r = c.get(f"{base}/proxies/proxy")
            if r.status_code != 200:
                return LiveProxyState(online=False, api_addr=api_addr, mixed_port=mixed_port, error=f"HTTP {r.status_code}")
            d = r.json()
            now_node = d.get("now")
            all_list = d.get("all") or []
            mode = None
            try:
                rc = c.get(f"{base}/configs")
                if rc.status_code == 200:
                    cd = rc.json()
                    mode = cd.get("mode")
                    if cd.get("mixed-port"):
                        mixed_port = int(cd["mixed-port"])
            except Exception:
                pass
            return LiveProxyState(
                online=True,
                current_node=now_node,
                mode=mode,
                mixed_port=mixed_port,
                api_addr=api_addr,
                available_count=len(all_list),
            )
    except Exception as e:
        return LiveProxyState(online=False, api_addr=api_addr, mixed_port=mixed_port, error=type(e).__name__)


def switch_live_node(v2rayn_dir: str, node_name: str, timeout: float = 2.5) -> Tuple[bool, str]:
    api_addr, _ = parse_api_and_mixed(v2rayn_dir)
    base = f"http://{api_addr}"
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as c:
            r = c.put(f"{base}/proxies/proxy", json={"name": node_name})
            if r.status_code in (200, 204):
                chk = c.get(f"{base}/proxies/proxy")
                if chk.status_code == 200:
                    actual = chk.json().get("now")
                    if actual == node_name:
                        return True, f"已成功切换并连接到：{node_name}"
                    return False, f"切换未生效（当前仍为：{actual}）"
                return True, f"已切换到：{node_name}"
            return False, f"节点切换失败（HTTP {r.status_code}: {r.text[:120]}）"
    except httpx.ConnectError:
        return False, "v2rayN 后台核心未运行，请先点击顶部「启动 v2rayN 后台」"
    except Exception as e:
        return False, f"切换异常：{type(e).__name__}: {e}"


def _find_v2rayn_pids() -> Set[int]:
    pids: Set[int] = set()
    if os.name != "nt":
        return pids
    try:
        import win32api, win32con, win32process  # type: ignore

        for pid in win32process.EnumProcesses():
            if not pid:
                continue
            handle = None
            try:
                handle = win32api.OpenProcess(win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
                exe = win32process.GetModuleFileNameEx(handle, 0)
                if Path(exe).name.lower() == "v2rayn.exe":
                    pids.add(pid)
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
    return pids


def is_v2rayn_running() -> bool:
    return bool(_find_v2rayn_pids())


def _find_v2rayn_main_hwnds() -> List[int]:
    """Find main application window handles belonging to v2rayN.exe (excluding tray & helper windows)."""
    hwnds: List[int] = []
    if os.name != "nt":
        return hwnds
    pids = _find_v2rayn_pids()
    if not pids:
        return hwnds
    try:
        import win32gui, win32process  # type: ignore

        def _enum_cb(hwnd, _):
            try:
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                if pid not in pids:
                    return
                title = win32gui.GetWindowText(hwnd) or ""
                cls = win32gui.GetClassName(hwnd) or ""
                # Match the real WPF/Avalonia main window (title starts with v2rayN), never H.NotifyIcon!
                if title.lower().startswith("v2rayn") and "notifyicon" not in cls.lower():
                    hwnds.append(hwnd)
            except Exception:
                pass

        win32gui.EnumWindows(_enum_cb, None)
    except Exception:
        pass
    return hwnds


def hide_v2rayn_window() -> int:
    """
    Hide v2rayN's main window from the taskbar into background/tray using ShowWindow(SW_HIDE).
    Safe & reversible: never terminates v2rayN.exe or disconnects velocore.exe.
    Returns number of windows hidden.
    """
    if os.name != "nt":
        return 0
    hidden = 0
    try:
        import win32con, win32gui  # type: ignore

        for hwnd in _find_v2rayn_main_hwnds():
            if win32gui.IsWindowVisible(hwnd):
                win32gui.ShowWindow(hwnd, win32con.SW_HIDE)
                hidden += 1
    except Exception:
        pass
    return hidden


def show_v2rayn_window() -> bool:
    """Restore v2rayN's hidden main window if user wants to access v2rayN settings/subscriptions."""
    if os.name != "nt":
        return False
    try:
        import win32con, win32gui  # type: ignore

        hwnds = _find_v2rayn_main_hwnds()
        if not hwnds:
            return False
        for hwnd in hwnds:
            win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            try:
                win32gui.SetForegroundWindow(hwnd)
            except Exception:
                pass
        return True
    except Exception:
        return False


def launch_v2rayn_background(
    v2rayn_dir: str,
    wait_timeout: float = 12.0,
    hide_window: bool = True,
) -> Tuple[bool, str, LiveProxyState]:
    """
    Launch v2rayN.exe minimized if not running, wait for velocore REST API to come online,
    and optionally hide v2rayN's main window from the taskbar into background/tray.
    """
    state = get_live_status(v2rayn_dir)
    if state.online:
        if hide_window:
            hide_v2rayn_window()
        return True, f"v2rayN 已在后台运行（当前节点：{state.current_node}）", state

    exe_path = Path(v2rayn_dir) / "v2rayN.exe"
    if not exe_path.is_file():
        return False, f"未找到 {exe_path}", state

    if not is_v2rayn_running():
        try:
            startupinfo = None
            if os.name == "nt":
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startupinfo.wShowWindow = 7  # SW_SHOWMINNOACTIVE
            subprocess.Popen(
                [str(exe_path)],
                cwd=str(Path(v2rayn_dir)),
                startupinfo=startupinfo,
                close_fds=True,
            )
        except Exception as e:
            return False, f"启动 v2rayN 失败：{e}", state

    deadline = time.monotonic() + wait_timeout
    while time.monotonic() < deadline:
        if hide_window:
            hide_v2rayn_window()
        st = get_live_status(v2rayn_dir, timeout=0.6)
        if st.online:
            if hide_window:
                # One extra sweep after core comes online in case WPF window popped up slightly later
                for _ in range(4):
                    if hide_v2rayn_window() > 0:
                        break
                    time.sleep(0.25)
            return True, f"v2rayN 已就绪并隐藏到后台（当前节点：{st.current_node}）", st
        time.sleep(0.35)

    return False, "已启动 v2rayN，但等待核心就绪超时（请确认 v2rayN 已登录并启用了节点）", get_live_status(v2rayn_dir)
