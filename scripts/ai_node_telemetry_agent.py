#!/usr/bin/env python3
"""铁人平台远端算力节点遥测采集 Agent（零第三方依赖，仅使用 Python 3 标准库，兼容 Windows 与 Linux）。

用法示例：
  python3 scripts/ai_node_telemetry_agent.py \
    --api-base http://192.168.1.10:18000 \
    --secret YOUR_TELEMETRY_SECRET \
    --node-key gpu-office-01 \
    --node-role ollama \
    --interval 30
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import platform
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from typing import Any


def _run_cmd(cmd: list[str], timeout: float = 5.0) -> str:
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if res.returncode == 0:
            return res.stdout.strip()
    except Exception:
        pass
    return ""


def _collect_gpu_info() -> tuple[str, float, int, int]:
    """通过 nvidia-smi 采集 GPU 名称、利用率与显存（MB）。无 GPU 时安全返回 0。"""
    out = _run_cmd(
        [
            "nvidia-smi",
            "--query-gpu=name,utilization.gpu,memory.used,memory.total",
            "--format=csv,noheader,nounits",
        ]
    )
    if not out:
        return "", 0.0, 0, 0

    names: list[str] = []
    utils: list[float] = []
    used_total = 0
    cap_total = 0
    for line in out.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 4:
            continue
        names.append(parts[0])
        try:
            utils.append(float(parts[1]))
        except ValueError:
            pass
        try:
            used_total += int(float(parts[2]))
        except ValueError:
            pass
        try:
            cap_total += int(float(parts[3]))
        except ValueError:
            pass
    gpu_name = names[0] if len(names) == 1 else (f"{names[0]} x{len(names)}" if names else "")
    avg_util = round(sum(utils) / len(utils), 2) if utils else 0.0
    return gpu_name, avg_util, used_total, cap_total


def _collect_ram_and_cpu() -> tuple[float, float, float]:
    """跨 Linux/Windows 采集物理内存使用量/总量（GB）与 1 分钟 CPU 负载。"""
    ram_used_gb = 0.0
    ram_total_gb = 0.0
    cpu_load_1m = 0.0

    system = platform.system().lower()
    if system == "linux":
        try:
            meminfo: dict[str, int] = {}
            with open("/proc/meminfo", encoding="utf-8") as fh:
                for line in fh:
                    if ":" not in line:
                        continue
                    k, rest = line.split(":", 1)
                    val_kb = int(rest.strip().split()[0])
                    meminfo[k.strip()] = val_kb
            total_kb = meminfo.get("MemTotal", 0)
            avail_kb = meminfo.get("MemAvailable", meminfo.get("MemFree", 0))
            if total_kb > 0:
                ram_total_gb = round(total_kb / (1024 * 1024), 2)
                ram_used_gb = round(max(0, total_kb - avail_kb) / (1024 * 1024), 2)
        except Exception:
            pass
        try:
            cpu_load_1m = round(os.getloadavg()[0], 2)
        except Exception:
            pass
    elif system == "windows":
        try:
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))  # type: ignore[attr-defined]
            ram_total_gb = round(stat.ullTotalPhys / (1024**3), 2)
            ram_used_gb = round((stat.ullTotalPhys - stat.ullAvailPhys) / (1024**3), 2)
        except Exception:
            pass

    return ram_used_gb, ram_total_gb, cpu_load_1m


def _collect_ollama_active_models(ollama_url: str) -> list[str]:
    """优先调用 Ollama /api/ps，失败时回退解析 `ollama ps` 命令输出。"""
    if ollama_url:
        try:
            req = urllib.request.Request(f"{ollama_url.rstrip('/')}/api/ps", method="GET")
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                models = [
                    str(m.get("name"))
                    for m in (data.get("models") or [])
                    if isinstance(m, dict) and m.get("name")
                ]
                if models:
                    return models
        except Exception:
            pass

    out = _run_cmd(["ollama", "ps"])
    if not out:
        return []
    lines = out.splitlines()
    models: list[str] = []
    for line in lines[1:]:
        parts = line.split()
        if parts:
            models.append(parts[0].strip())
    return models


def _detect_local_ip() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return str(ip)
    except Exception:
        return socket.gethostbyname(socket.gethostname())


def collect_snapshot(node_key: str, node_role: str, host_ip: str, ollama_url: str) -> dict[str, Any]:
    gpu_name, gpu_util, vram_used, vram_total = _collect_gpu_info()
    ram_used, ram_total, cpu_load = _collect_ram_and_cpu()
    active_models = _collect_ollama_active_models(ollama_url) if node_role in ("ollama", "other") else []
    return {
        "node_key": node_key,
        "node_role": node_role,
        "host_ip": host_ip or _detect_local_ip(),
        "gpu_name": gpu_name,
        "gpu_util_pct": gpu_util,
        "vram_used_mb": vram_used,
        "vram_total_mb": vram_total,
        "ram_used_gb": ram_used,
        "ram_total_gb": ram_total,
        "cpu_load_1m": cpu_load,
        "active_models": active_models,
        "reported_at": datetime.now(UTC).isoformat(),
    }


def post_heartbeat(api_base: str, secret: str, payload: dict[str, Any]) -> tuple[bool, str]:
    url = f"{api_base.rstrip('/')}/api/ai-runtime/telemetry/nodes/heartbeat"
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if secret:
        headers["X-Telemetry-Secret"] = secret
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            return True, f"HTTP {resp.status} {resp.read().decode('utf-8', errors='ignore')[:160]}"
    except urllib.error.HTTPError as exc:
        err_txt = exc.read().decode("utf-8", errors="ignore")[:200]
        return False, f"HTTP {exc.code}: {err_txt}"
    except Exception as exc:
        return False, str(exc)


def main() -> int:
    parser = argparse.ArgumentParser(description="铁人平台远端算力节点遥测采集上报 Agent（零第三方依赖）")
    parser.add_argument("--api-base", default=os.getenv("IRONMAN_API_BASE", "http://127.0.0.1:18000"))
    parser.add_argument("--secret", default=os.getenv("AI_TELEMETRY_SECRET", ""))
    parser.add_argument("--node-key", default=os.getenv("AI_NODE_KEY", socket.gethostname()))
    parser.add_argument("--node-role", default=os.getenv("AI_NODE_ROLE", "ollama"), choices=["ollama", "strata", "vllm", "other"])
    parser.add_argument("--host-ip", default=os.getenv("AI_NODE_HOST_IP", ""))
    parser.add_argument("--ollama-url", default=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"))
    parser.add_argument("--interval", type=int, default=30, help="上报间隔秒数；设为 0 仅执行一次并退出")
    args = parser.parse_args()

    while True:
        snap = collect_snapshot(args.node_key, args.node_role, args.host_ip, args.ollama_url)
        ok, msg = post_heartbeat(args.api_base, args.secret, snap)
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(
            f"[{ts}] node={snap['node_key']} gpu={snap['gpu_util_pct']}% "
            f"vram={snap['vram_used_mb']}/{snap['vram_total_mb']}MB "
            f"models={snap['active_models']} -> {'OK' if ok else 'FAIL'} ({msg})",
            flush=True,
        )
        if args.interval <= 0:
            return 0 if ok else 1
        time.sleep(max(5, args.interval))


if __name__ == "__main__":
    sys.exit(main())
