"""Reads this computer's cores and memory to recommend how many bots to run."""
import os
import platform
import re
import subprocess
import sys


def _memory_gb():
    try:
        import psutil  # optional
        vm = psutil.virtual_memory()
        return vm.total / 2**30, vm.available / 2**30
    except Exception:
        pass
    if os.name == "nt":
        try:
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.ullTotalPhys / 2**30, m.ullAvailPhys / 2**30
        except Exception:
            pass
    if sys.platform == "darwin":
        try:
            run = lambda *a: subprocess.run(a, capture_output=True, text=True, timeout=5).stdout
            total = int(run("/usr/sbin/sysctl", "-n", "hw.memsize"))
            vm = run("/usr/bin/vm_stat")
            page = int(re.search(r"page size of (\d+)", vm).group(1))
            n = {k: int(v) for k, v in re.findall(r"Pages (free|inactive|speculative|purgeable):\s+(\d+)", vm)}
            free = page * (n.get("free", 0) + n.get("inactive", 0) + n.get("speculative", 0))
            return total / 2**30, free / 2**30
        except Exception:
            pass
    try:
        info = {}
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":", 1)
                info[k] = int(v.split()[0]) / 2**20
        return info.get("MemTotal", 8), info.get("MemAvailable", 4)
    except Exception:
        return 8.0, 4.0


GB_PER_BOT = 0.7          # one Chrome window filling forms
HARD_MAX = 8              # the slider's end
SAFE_MAX_CAP = 5          # more than this looks like a bot farm to job sites


def scan():
    cores = os.cpu_count() or 2
    total, free = _memory_gb()
    by_cpu = max(1, cores // 2)
    by_ram = max(1, int((free - 1.5) / GB_PER_BOT))
    safe = max(1, min(SAFE_MAX_CAP, cores - 1 if cores > 1 else 1, int(free / GB_PER_BOT)))
    rec = max(1, min(3, by_cpu, by_ram, safe))
    return {
        "cores": cores, "ram_gb": round(total, 1), "free_gb": round(free, 1),
        "os": f"{platform.system()} {platform.release()}",
        "recommended": rec, "safe_max": safe, "max": HARD_MAX, "gb_per_bot": GB_PER_BOT,
    }
