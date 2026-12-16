import json
import os
import subprocess
import sys
import time

from runtime_paths import DATA_DIR, SOURCE_DIR, ensure_data_dir


APP_DIR = DATA_DIR
WORKER_FILE = os.path.join(SOURCE_DIR, "market_worker.py")
STATUS_FILE = os.path.join(APP_DIR, "market_status.json")
LOCK_FILE = os.path.join(APP_DIR, "market_worker.lock")


def read_status():
    try:
        with open(STATUS_FILE, "r", encoding="utf-8") as file:
            value = json.load(file)
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def _pid_alive(pid):
    try:
        pid = int(pid)
        if pid <= 0:
            return False
        if os.name == "nt":
            # os.kill(pid, 0) terminates a process on Windows; only query its state.
            import ctypes
            from ctypes import wintypes

            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.OpenProcess.restype = wintypes.HANDLE
            handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
            if not handle:
                return ctypes.get_last_error() == 5  # access denied
            handle = wintypes.HANDLE(handle)
            try:
                return kernel.WaitForSingleObject(handle, 0) == 258  # WAIT_TIMEOUT
            finally:
                kernel.CloseHandle(handle)
        os.kill(pid, 0)
        return True
    except (OSError, TypeError, ValueError):
        return False


def is_refreshing(status):
    if status.get("state") not in {"queued", "running"}:
        return False
    if status["state"] == "queued" and not status.get("pid"):
        return time.time() - status.get("updated", 0) < 60
    return _pid_alive(status.get("pid"))


def request_refresh(source):
    """启动独立请求进程；已有请求时复用，不重复请求。"""
    ensure_data_dir()
    status = read_status()
    if is_refreshing(status):
        return status
    try:
        fd = os.open(LOCK_FILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.close(fd)
    except FileExistsError:
        status = read_status()
        if is_refreshing(status):
            return status
        try:
            os.remove(LOCK_FILE)
        except OSError:
            return status
        return request_refresh(source)
    except OSError:
        return {}

    flags = 0
    if os.name == "nt":
        flags = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED_PROCESS | NEW_PROCESS_GROUP | NO_WINDOW
    queued = {"state": "queued", "source": source, "pid": 0, "updated": time.time()}
    with open(STATUS_FILE, "w", encoding="utf-8") as file:
        json.dump(queued, file, ensure_ascii=False)
    try:
        command = ([sys.executable, "--worker"] if getattr(sys, "frozen", False)
                   else [sys.executable, WORKER_FILE])
        process = subprocess.Popen(
            command + ["--source", source],
            cwd=APP_DIR,
            creationflags=flags,
            close_fds=True,
        )
        status = {"state": "queued", "source": source, "pid": process.pid, "updated": time.time()}
        current = read_status()
        if current.get("state") == "queued":
            with open(STATUS_FILE, "w", encoding="utf-8") as file:
                json.dump(status, file, ensure_ascii=False)
        return status
    except Exception:
        try:
            with open(STATUS_FILE, "w", encoding="utf-8") as file:
                json.dump({"state": "error", "source": source, "message": "无法启动后台刷新进程"}, file)
        except OSError:
            pass
        try:
            os.remove(LOCK_FILE)
        except OSError:
            pass
        return {}
