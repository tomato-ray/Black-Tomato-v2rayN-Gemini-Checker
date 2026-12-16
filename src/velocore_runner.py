"""Isolated temporary velocore.exe process manager."""
import asyncio
import os
import socket
import subprocess
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator, Optional, Set


def find_free_local_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def build_isolated_velocore_config(
    node_name: str,
    raw_velo_line: str,
    mixed_port: int,
    geoip_db_path: Optional[Path] = None,
) -> str:
    geoip_line = ""
    if geoip_db_path and geoip_db_path.is_file():
        geoip_line = f'geoip-db = "{geoip_db_path.as_posix()}"\n'
    return (
        "[General]\n"
        "loglevel = error\n"
        f"mixed-listen = 127.0.0.1:{mixed_port}\n"
        "dns-server = tcp://119.29.29.29, 223.5.5.5, 119.29.29.29\n"
        "enable-ipv6 = false\n"
        "sniff = true\n"
        "block-quic = auto\n"
        f"{geoip_line}"
        "mode = rule\n\n"
        "[Proxy]\n"
        f"{raw_velo_line}\n\n"
        "[Rule]\n"
        f"FINAL,{node_name}\n"
    )


async def _wait_for_local_port(port: int, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            _, writer = await asyncio.open_connection("127.0.0.1", port)
            writer.close()
            await writer.wait_closed()
            return True
        except OSError:
            await asyncio.sleep(0.06)
    return False


class VelocoreProcessRegistry:
    def __init__(self) -> None:
        self._procs: Set[subprocess.Popen] = set()

    def register(self, proc: subprocess.Popen) -> None:
        self._procs.add(proc)

    def unregister(self, proc: subprocess.Popen) -> None:
        self._procs.discard(proc)

    def kill_all(self) -> None:
        for proc in list(self._procs):
            try:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=1.5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
            except Exception:
                pass
            finally:
                self._procs.discard(proc)


@asynccontextmanager
async def run_isolated_velocore(
    velocore_exe: Path,
    node_name: str,
    raw_velo_line: str,
    geoip_db: Optional[Path] = None,
    startup_timeout: float = 5.0,
    registry: Optional[VelocoreProcessRegistry] = None,
) -> AsyncIterator[Optional[str]]:
    port = find_free_local_port()
    with tempfile.TemporaryDirectory(prefix="v2gem_core_") as tmpdir:
        cfg_path = os.path.join(tmpdir, "isolated.conf")
        with open(cfg_path, "w", encoding="utf-8") as f:
            f.write(build_isolated_velocore_config(node_name, raw_velo_line, port, geoip_db))

        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        proc = subprocess.Popen(
            [str(velocore_exe), "-c", cfg_path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        if registry is not None:
            registry.register(proc)
        try:
            ready = await _wait_for_local_port(port, timeout=startup_timeout)
            if not ready or proc.poll() is not None:
                yield None
            else:
                yield f"http://127.0.0.1:{port}"
        finally:
            try:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=2.5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=1.5)
            except Exception:
                pass
            finally:
                if registry is not None:
                    registry.unregister(proc)
