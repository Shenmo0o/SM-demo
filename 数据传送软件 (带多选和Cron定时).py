#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
数据传送软件 (支持多选、cron定时和权限管理)
作者: TDG-TE:Shen.GM
开发时间: 2024年
"""

import sys
import os
import csv
import time
import json
import base64
import subprocess
import importlib.util
import tempfile
import ctypes
from ctypes import wintypes


def _ensure_qt_platform_plugin_path():
    """修复 Windows 下 Qt 平台插件找不到（qwindows.dll）。"""
    if sys.platform != 'win32':
        return
    if os.environ.get('QT_QPA_PLATFORM_PLUGIN_PATH'):
        return
    try:
        spec = importlib.util.find_spec('PyQt5')
        if not spec or not getattr(spec, 'origin', None):
            return
        root = os.path.dirname(spec.origin)  # .../site-packages/PyQt5
        for sub in ('Qt5', 'Qt'):
            plat = os.path.join(root, sub, 'plugins', 'platforms')
            if os.path.isdir(plat):
                os.environ['QT_QPA_PLATFORM_PLUGIN_PATH'] = plat
                break
    except Exception:
        pass


_ensure_qt_platform_plugin_path()
import sqlite3
import hashlib
import hmac
import logging
from datetime import datetime, timedelta
import pandas as pd
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QVBoxLayout, QWidget, QPushButton, 
    QTableWidget, QTableWidgetItem, QTableView, QFileDialog, QMessageBox, 
    QTabWidget, QLabel, QFormLayout, QLineEdit, QComboBox, 
    QDialog, QHBoxLayout, QHeaderView, QAbstractItemView, 
    QGroupBox, QTextEdit, QCheckBox, QDateEdit, QTimeEdit,
    QAction, QMenu, QProgressBar, QSplitter, QSizePolicy,
    QInputDialog, QSpinBox, QTextBrowser, QToolBar, QStatusBar,
    QFrame, QListWidget, QListWidgetItem, QStackedWidget, QRadioButton,
    QSystemTrayIcon, QStyle, QToolButton,
    QDialogButtonBox, QScrollArea, QButtonGroup, QGridLayout
)
from PyQt5.QtPrintSupport import QPrinter, QPrintDialog
from PyQt5.QtCore import Qt, QTimer, QThread, pyqtSignal, QDate, QTime, QSize, QObject, QEvent, QAbstractTableModel, QModelIndex, QSortFilterProxyModel
from PyQt5.QtGui import QFont, QColor, QIcon, QGuiApplication
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
import traceback
import urllib.parse
from collections import deque
from logging.handlers import RotatingFileHandler
import shutil
import glob
import threading

# 配置日志（长期运行稳定：按大小轮转，避免单文件无限增长）
_LOG_MAX_BYTES = 20 * 1024 * 1024   # 20MB
_LOG_BACKUP_COUNT = 20              # 保留 20 份
_LOG_FMT = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')

try:
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    # 避免重复添加 handler（多次 import/重载时）
    if not getattr(root, "_data_transfer_logging_inited", False):
        root.handlers = []
        sh = logging.StreamHandler(sys.stdout)
        sh.setFormatter(_LOG_FMT)
        root.addHandler(sh)
        root._data_transfer_logging_inited = True

        # 仅在看门狗进程启用 watchdog.log 文件轮转（主程序默认关闭 data_transfer_app.log）
        if "--watchdog" in sys.argv:
            try:
                _log_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
            except Exception:
                _log_dir = os.getcwd()
            log_filename = os.path.join(_log_dir, "watchdog.log")
            fh = RotatingFileHandler(
                log_filename,
                maxBytes=_LOG_MAX_BYTES,
                backupCount=_LOG_BACKUP_COUNT,
                encoding="utf-8",
            )
            fh.setFormatter(_LOG_FMT)
            root.addHandler(fh)
except Exception:
    # 日志初始化失败不阻断主流程（稳定优先）
    pass

logger = logging.getLogger(__name__)

# 长期运行稳定性：日志/历史上限（避免数据库/内存无限膨胀导致卡顿）
TRANSFER_LOGS_MAX_ROWS = 200000          # transfer_logs 表最多保留行数（超出自动清理旧记录）
UI_REALTIME_LOG_MAX_LINES = 2500         # UI 实时日志最多显示行数（超出自动丢弃最旧行）
UI_LOG_FLUSH_INTERVAL_MS = 200           # UI 日志刷新节流（批量写入，减少频繁 append 卡顿）
REALTIME_SEEN_MAX_KEYS_PER_TASK = 20000  # 实时监控：去重集合上限（超出则清空，避免内存越跑越大）
REALTIME_PENDING_MAX_FILES_PER_TASK = 5000  # 实时监控：待传队列上限（超出丢弃最旧）

# 传送性能默认值（可在设置中调整）
DEFAULT_TRANSFER_COPY_BUFFER_KB = 1024
DEFAULT_TRANSFER_PROGRESS_EMIT_MS = 300
DEFAULT_TRANSFER_PARALLEL_FILES = 1

# 传送性能快捷档位（设置页：小/中/大文件场景预设）
SETTINGS_TRANSFER_PERF_PRESET = "transfer_perf_preset"
TRANSFER_PERF_PRESET_KEYS = (
    "max_concurrent_tasks",
    "transfer_copy_buffer_kb",
    "transfer_progress_emit_ms",
    "transfer_parallel_files",
    "realtime_stable_seconds",
)
TRANSFER_PERF_PRESETS = {
    "small": {
        "title": "小文件优先",
        "hint": "适合 Y:\\ 上大量 PDF、几百 KB 级文件；并行略高，关闭稳定等待。",
        "max_concurrent_tasks": 1,
        "transfer_copy_buffer_kb": 512,
        "transfer_progress_emit_ms": 300,
        "transfer_parallel_files": 2,
        "realtime_stable_seconds": 0,
    },
    "medium": {
        "title": "中文件均衡",
        "hint": "适合约 1～50 MB 文件；并行与块大小均衡。",
        "max_concurrent_tasks": 1,
        "transfer_copy_buffer_kb": 1024,
        "transfer_progress_emit_ms": 300,
        "transfer_parallel_files": 2,
        "realtime_stable_seconds": 0,
    },
    "large": {
        "title": "大文件优先",
        "hint": "适合 >50 MB、单文件为主；降低并行、加大复制块。",
        "max_concurrent_tasks": 1,
        "transfer_copy_buffer_kb": 2048,
        "transfer_progress_emit_ms": 500,
        "transfer_parallel_files": 1,
        "realtime_stable_seconds": 0,
    },
}


def _detect_transfer_perf_preset(values):
    """根据当前数值匹配 small/medium/large，否则为 custom。"""
    for pid in ("small", "medium", "large"):
        preset = TRANSFER_PERF_PRESETS[pid]
        if all(int(values.get(k, -1)) == int(preset[k]) for k in TRANSFER_PERF_PRESET_KEYS):
            return pid
    return "custom"


def _set_group_layout_visible(layout, visible):
    """折叠 GroupBox 时隐藏/显示内部控件。"""
    if layout is None:
        return
    for i in range(layout.count()):
        item = layout.itemAt(i)
        w = item.widget()
        if w is not None:
            w.setVisible(visible)
        else:
            sub = item.layout()
            if sub is not None:
                _set_group_layout_visible(sub, visible)


_SETTINGS_HINT_STYLE = "QLabel { color: #666; font-size: 12px; }"
_SETTINGS_SUMMARY_STYLE = (
    "QLabel { background-color: #eef6ff; border: 1px solid #c8ddf5;"
    " border-radius: 4px; padding: 8px 10px; color: #1a1a1a; }"
)

# 数据库类扩展名：不能仅凭「大小相同」视为源与目标一致（Access 等常出现同大小不同内容）
DATABASE_FILE_EXTENSIONS = (".mdb", ".accdb", ".mdw", ".ldb")
# 映射盘/SMB 修改时间比对容差（秒）
MTIME_COMPARE_TOLERANCE_SEC = 2.0

# transfer_progress 长期稳定清理策略（按你的确认：只清理 completed 旧记录，并视情况 VACUUM）
TRANSFER_PROGRESS_CLEANUP_COMPLETED_DAYS_DEFAULT = 14
TRANSFER_PROGRESS_CLEANUP_INTERVAL_HOURS_DEFAULT = 24

# settings 读取缓存（用于 append_transfer_log 这类无 self 上下文的函数）
_settings_cache = {}  # key -> (value:int, ts:float)
def _get_cached_setting_int(key: str, default: int, ttl_sec: float = 5.0) -> int:
    """从 settings 表读取 int（带 TTL 缓存），失败则返回 default。"""
    now = time.time()
    try:
        v, ts = _settings_cache.get(key, (None, 0.0))
        if v is not None and (now - float(ts)) <= float(ttl_sec):
            return int(v)
    except Exception:
        pass
    try:
        conn = connect_db(1)
        cur = conn.cursor()
        cur.execute("SELECT value FROM settings WHERE key=?", (key,))
        row = cur.fetchone()
        conn.close()
        if row and row[0] is not None and str(row[0]).strip() != "":
            val = int(float(str(row[0]).strip()))
        else:
            val = int(default)
        _settings_cache[key] = (val, now)
        return val
    except Exception:
        return int(default)

# 数据库 schema 版本（升级迁移时递增；日常启动匹配则跳过重 DDL）
DB_SCHEMA_VERSION = "2"
SETTINGS_DB_SCHEMA_VERSION = "db_schema_version"

# SQLite：busy 等待 + 全局写锁（多任务/并行传文件时避免 database is locked）
_SQLITE_BUSY_TIMEOUT_MS = 30000
_SQLITE_WRITE_LOCK = threading.RLock()
_INIT_DB_MAX_RETRIES = 10
_INIT_DB_RETRY_DELAY_SEC = 1.0


def _app_base_dir():
    """程序根目录：打包后为 exe 所在目录，开发时为脚本目录。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _get_db_path():
    """数据库固定与 exe 同目录，避免计划任务 cwd 为 System32 时使用错误路径。"""
    return os.path.join(_app_base_dir(), "data_transfer.db")


def _bootstrap_app_environment():
    """进程启动时将工作目录切到程序目录。"""
    try:
        base = _app_base_dir()
        if base and os.path.isdir(base):
            os.chdir(base)
    except Exception as exc:
        logger.warning("bootstrap chdir failed: %s", exc)


def connect_db(timeout=30.0):
    """统一 SQLite 连接：WAL + busy_timeout + foreign_keys；check_same_thread=False 供线程池写进度。"""
    conn = sqlite3.connect(
        _get_db_path(),
        timeout=float(timeout),
        check_same_thread=False,
    )
    try:
        conn.execute("PRAGMA busy_timeout=%d" % int(_SQLITE_BUSY_TIMEOUT_MS))
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
    except Exception:
        pass
    return conn


def sqlite_write_lock():
    """全局 SQLite 写锁：TransferWorker 并行传文件、写进度、写历史共用。"""
    return _SQLITE_WRITE_LOCK


# 是否启用 data_transfer_app.log（默认关闭；需要时在“设置→其他设置”开启）
SETTINGS_ENABLE_DATA_TRANSFER_APP_FILE_LOG = "enable_data_transfer_app_file_log"

# 软件版本（用于“关于/更新检测/诊断”）
APP_VERSION = "1.0.0"

# 仅记录上次登录用户名（不记录密码）
SETTINGS_LAST_LOGIN_USERNAME = "last_login_username"

# 管理密钥动态码：密钥文件（不随客户端分发；仅部署/维护端持有）
# 文件名可自定义，但需与生成脚本 `generate_management_key.py` 一致。
MGMT_SECRET_FILENAMES = (
    "management_key_secret.bin",
    "management_key_secret.txt",
)


def _management_secret_paths():
    base = _app_base_dir()
    paths = [os.path.join(base, name) for name in MGMT_SECRET_FILENAMES]
    # 允许从当前工作目录读取（便于临时运维）
    for name in MGMT_SECRET_FILENAMES:
        paths.append(os.path.join(os.getcwd(), name))
    return paths


def _load_management_secret_bytes():
    """读取管理密钥材料（bytes）。无文件则返回 None（仅时间码，无动态段）。"""
    for p in _management_secret_paths():
        try:
            if not os.path.isfile(p):
                continue
            with open(p, "rb") as f:
                data = f.read()
            data = data.strip()
            if data:
                return data
        except Exception:
            continue
    return None


def _management_otp8_for_minute(minute_str: str, secret: bytes) -> int:
    """HMAC-SHA256(secret, minute_str) -> 8 位十进制（与离线脚本一致）。"""
    digest = hmac.new(secret, minute_str.encode("utf-8"), hashlib.sha256).digest()
    val = int.from_bytes(digest[-4:], "big") % 100000000
    return val


# ---------- 部署锚码（≤8 位明文）与授权码（≤10 位，30 分钟）----------
_DEPLOY_ANCHOR_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # 去易混字符 0/O/1/I

SETTINGS_PENDING_AUTH_CODE = "pending_admin_auth_code"
SETTINGS_PENDING_AUTH_EXPIRY = "pending_admin_auth_expiry_ts"
SETTINGS_PENDING_AUTH_ANCHOR = "pending_admin_auth_deploy_anchor"


def _machine_identity_fingerprint():
    """
    用于锚码的机器指纹（尽量避开权限问题）：
    - 优先：系统盘卷序列号（GetVolumeInformation，通常无需管理员权限）
    - 其次：硬盘序列号（wmic diskdrive，可能被禁用/返回空）
    """
    parts = []

    def _get_volume_serial():
        if sys.platform != "win32":
            return ""
        drive = (os.environ.get("SystemDrive", "C:") + "\\") if os.environ.get("SystemDrive") else "C:\\"
        vol_name = ctypes.create_unicode_buffer(261)
        fs_name = ctypes.create_unicode_buffer(261)
        serial = wintypes.DWORD(0)
        max_comp = wintypes.DWORD(0)
        fs_flags = wintypes.DWORD(0)
        try:
            ok = ctypes.windll.kernel32.GetVolumeInformationW(
                wintypes.LPCWSTR(drive),
                vol_name,
                wintypes.DWORD(len(vol_name)),
                ctypes.byref(serial),
                ctypes.byref(max_comp),
                ctypes.byref(fs_flags),
                fs_name,
                wintypes.DWORD(len(fs_name)),
            )
            if ok:
                return f"{int(serial.value):08X}"
        except Exception:
            return ""
        return ""

    def _get_disk_serial():
        if sys.platform != "win32":
            return ""
        _cf = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        # 1) wmic（可能在新系统被精简；必须限时，避免卡死）
        try:
            r = subprocess.run(
                ["wmic", "diskdrive", "get", "serialnumber"],
                capture_output=True,
                timeout=5,
                stderr=subprocess.DEVNULL,
                creationflags=_cf,
            )
            if r.returncode == 0 and r.stdout:
                lines = [
                    ln.strip()
                    for ln in r.stdout.decode(errors="ignore").splitlines()
                    if ln.strip()
                ]
                for ln in lines[1:]:
                    if ln:
                        return ln.replace(" ", "")
        except Exception:
            pass
        # 2) WMI 回退（Win7+ 常见；同样限时）
        ps_cmds = (
            "(Get-WmiObject Win32_DiskDrive | Select-Object -First 1).SerialNumber",
            "(Get-CimInstance -ClassName Win32_DiskDrive | Select-Object -First 1).SerialNumber",
        )
        for ps in ps_cmds:
            try:
                r = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps],
                    capture_output=True,
                    text=True,
                    timeout=8,
                    creationflags=_cf,
                )
                if r.returncode != 0 or not (r.stdout or "").strip():
                    continue
                s = (r.stdout or "").strip()
                if s and s.lower() not in ("none", "(none)"):
                    return s.replace(" ", "")
            except Exception:
                continue
        return ""

    vol = _get_volume_serial()
    if vol:
        parts.append("VOL=" + vol)
    disk = _get_disk_serial()
    if disk:
        parts.append("DISK=" + disk)
    try:
        parts.append("HOST=" + (os.environ.get("COMPUTERNAME", "") or os.environ.get("HOSTNAME", "")))
    except Exception:
        pass

    raw = "|".join([p for p in parts if p]) or "unknown-machine"
    return hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()


def deploy_anchor_plain_for_now(dt=None):
    """
    部署端锚码：8 位大写字母数字（明文），由机器指纹 + 时间(精确到分钟) 导出。
    同一机器在 30 分钟时间片内稳定；时间片切换后更新；不同终端不可共用（除非机器指纹碰撞/克隆）。
    """
    if dt is None:
        dt = datetime.now()
    slot = int(dt.timestamp() // 1800)  # 30 分钟时间片
    fp = _machine_identity_fingerprint()
    msg = f"{fp}|{slot}".encode("utf-8")
    digest = hashlib.sha256(msg).digest()
    val = int.from_bytes(digest[:5], "big")
    out = []
    for _ in range(8):
        out.append(_DEPLOY_ANCHOR_ALPHABET[val % 32])
        val //= 32
    return "".join(out)


def issue_authorization_code_plain(deploy_anchor_plain: str, issuer_secret: bytes, dt=None):
    """
    授权方签发：≤10 位明文，绑定锚码 + 30 分钟时间片（本地时间，与校验一致）。
    issuer_secret：仅授权方持有，不得放入客户端。
    """
    anchor = (deploy_anchor_plain or "").strip().upper()
    if len(anchor) != 8 or any(c not in _DEPLOY_ANCHOR_ALPHABET for c in anchor):
        raise ValueError("deploy_anchor 必须为 8 位且字符集合法")
    if dt is None:
        dt = datetime.now()
    slot = int(dt.timestamp() // 1800)  # 1800s = 30 分钟
    msg = f"{anchor}|{slot}".encode("utf-8")
    digest = hmac.new(issuer_secret, msg, hashlib.sha256).digest()
    val = int.from_bytes(digest[:6], "big")
    out = []
    for _ in range(10):
        out.append(_DEPLOY_ANCHOR_ALPHABET[val % 32])
        val //= 32
    return "".join(out)


def _authorization_code_valid_for_anchor(code_plain: str, deploy_anchor_plain: str, issuer_secret: bytes, dt=None):
    if dt is None:
        dt = datetime.now()
    anchor = (deploy_anchor_plain or "").strip().upper()
    c = (code_plain or "").strip().upper()
    if len(anchor) != 8 or len(c) > 10 or not c:
        return False
    slot = int(dt.timestamp() // 1800)
    return c == issue_authorization_code_plain(anchor, issuer_secret, datetime.fromtimestamp(slot * 1800))

_RECENT_LOG_DEDUP_WINDOW_SEC = 2.0
_recent_transfer_logs = {}

_single_instance_lock_fp = None
_watchdog_instance_lock_fp = None


def _get_heartbeat_path():
    return os.path.join(tempfile.gettempdir(), "data_transfer_app.heartbeat")

def _touch_heartbeat():
    try:
        p = _get_heartbeat_path()
        with open(p, "w", encoding="utf-8") as f:
            f.write(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    except Exception:
        pass

def _is_heartbeat_stale(max_age_sec=90):
    try:
        p = _get_heartbeat_path()
        if not os.path.exists(p):
            return True
        age = time.time() - os.path.getmtime(p)
        return age > float(max_age_sec)
    except Exception:
        return True

def _acquire_file_lock(lock_filename: str, global_holder_name: str):
    """Windows 文件锁单实例；失败返回 False（不允许多开）。"""
    if sys.platform != "win32":
        return True
    try:
        import msvcrt

        lock_path = os.path.join(tempfile.gettempdir(), lock_filename)
        fp = open(lock_path, "a+", encoding="utf-8")
        try:
            msvcrt.locking(fp.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            fp.close()
            logger.warning("%s: lock busy (another instance likely running)", lock_filename)
            return False
        globals()[global_holder_name] = fp
        return True
    except Exception as e:
        logger.warning("%s: lock unavailable (%s); refusing start", lock_filename, e)
        return False


def _acquire_single_instance_lock():
    """主程序 GUI 单实例。"""
    return _acquire_file_lock("data_transfer_app.lock", "_single_instance_lock_fp")


def _acquire_watchdog_instance_lock():
    """看门狗进程单实例（与主程序分离，避免多个看门狗同时拉主程序）。"""
    return _acquire_file_lock("data_transfer_watchdog.lock", "_watchdog_instance_lock_fp")


def _wrap_schtasks_tr_for_app_dir(tr: str) -> str:
    """计划任务默认 cwd 常为 System32；用 cmd 先 cd 到 exe 目录再启动。"""
    base = _app_base_dir()
    tr = (tr or "").strip()
    return 'cmd.exe /c "cd /d \\"{}\\" && {}"'.format(base, tr)


# 注册表 Run 与 schtasks 任务名（与 DataTransferApp._windows_* 保持一致）
_AUTOSTART_REGISTRY_VALUE_NAME = "数据传送软件"
_WINDOWS_TASK_MAIN_NAME = "DataTransferSoftware"
_WINDOWS_TASK_WATCHDOG_NAME = "DataTransferSoftware_Watchdog"


def _is_registry_autostart_enabled():
    """当前用户注册表 Run 中是否已存在本程序自启项。"""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        key_path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run"
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ)
        try:
            winreg.QueryValueEx(key, _AUTOSTART_REGISTRY_VALUE_NAME)
            return True
        except FileNotFoundError:
            return False
        finally:
            winreg.CloseKey(key)
    except Exception:
        return False


def _is_windows_scheduled_task_registered():
    """主程序计划任务是否存在（看门狗单独注册，以主任务为准）。"""
    if sys.platform != "win32":
        return False
    try:
        r = subprocess.run(
            ["schtasks", "/Query", "/TN", _WINDOWS_TASK_MAIN_NAME],
            capture_output=True,
            text=True,
            timeout=15,
        )
        return r.returncode == 0
    except Exception:
        return False

def _build_main_launch_command():
    """构造启动主程序的命令（用于看门狗拉起）。"""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    script_path = os.path.abspath(__file__)
    # 优先 pythonw（避免看门狗拉起时闪控制台）
    py = sys.executable
    try:
        cand = os.path.join(os.path.dirname(py), "pythonw.exe")
        if os.path.exists(cand):
            py = cand
    except Exception:
        pass
    return [py, script_path]

def _run_watchdog_loop():
    """看门狗模式：检测心跳超时则拉起主程序（失败退避，避免重启风暴）。"""
    logger.info("watchdog started")
    fail_streak = 0
    _cf = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    while True:
        try:
            if not _is_heartbeat_stale(90):
                fail_streak = 0
                time.sleep(15)
                continue

            # 连续拉起仍无心跳：指数退避，最多约 10 分钟一档
            if fail_streak >= 5:
                backoff = min(600.0, 30.0 * (2 ** min(fail_streak - 5, 4)))
                logger.warning(
                    "watchdog: backoff %.0fs (fail_streak=%s)",
                    backoff,
                    fail_streak,
                )
                time.sleep(backoff)

            cmd = _build_main_launch_command()
            logger.warning("watchdog: heartbeat stale, starting main: %s", cmd)
            try:
                subprocess.Popen(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=_cf,
                )
            except Exception:
                try:
                    subprocess.Popen(cmd, creationflags=_cf)
                except Exception as e:
                    logger.error("watchdog: failed to spawn main: %s", e)
                    fail_streak += 1
                    time.sleep(30)
                    continue

            time.sleep(30)
            if _is_heartbeat_stale(90):
                fail_streak += 1
                logger.warning(
                    "watchdog: heartbeat still stale after launch (fail_streak=%s)",
                    fail_streak,
                )
            else:
                fail_streak = 0
        except Exception as e:
            logger.warning("watchdog loop error: %s", e)
            time.sleep(10)

def _apply_db_pragmas(cursor):
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA foreign_keys=ON")
    except Exception:
        pass


def _is_db_schema_current(cursor) -> bool:
    try:
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='settings'"
        )
        if not cursor.fetchone():
            return False
        cursor.execute(
            "SELECT value FROM settings WHERE key = ?",
            (SETTINGS_DB_SCHEMA_VERSION,),
        )
        row = cursor.fetchone()
        return bool(row and str(row[0]) == str(DB_SCHEMA_VERSION))
    except Exception:
        return False


def _set_db_schema_version(cursor):
    cursor.execute(
        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
        (SETTINGS_DB_SCHEMA_VERSION, DB_SCHEMA_VERSION),
    )


def _init_db_full_schema(cursor):
    """完整建表/迁移（仅在 schema 版本不匹配或新库时执行）。"""
    _apply_db_pragmas(cursor)

    # 创建用户表
    cursor.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'user'
    )''')
    
    # 创建任务表，使用实际的表结构
    cursor.execute('''CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        source_path TEXT NOT NULL,
        destination_path TEXT NOT NULL,
        file_filter TEXT,
        date_filter INTEGER DEFAULT -1,
        start_date_filter TEXT,
        end_date_filter TEXT,
        schedule_interval INTEGER DEFAULT 0,
        cron_expression TEXT,
        is_enabled INTEGER DEFAULT 1,
        duplicate_handling TEXT DEFAULT 'skip',
        copy_mode TEXT DEFAULT 'keep_structure',
        delete_source_after_transfer INTEGER DEFAULT 0,
        enable_realtime_monitor INTEGER DEFAULT 0,
        enable_missing_fill INTEGER DEFAULT 0,
        last_upload_time TEXT,
        upload_status INTEGER DEFAULT 0,
        sort_order INTEGER DEFAULT 0
    )''')
    cursor.execute("PRAGMA table_info(tasks)")
    _task_cols = [row[1] for row in cursor.fetchall()]
    if "sort_order" not in _task_cols:
        cursor.execute("ALTER TABLE tasks ADD COLUMN sort_order INTEGER DEFAULT 0")
    if "copy_mode" not in _task_cols:
        cursor.execute("ALTER TABLE tasks ADD COLUMN copy_mode TEXT DEFAULT 'keep_structure'")
    if "delete_source_after_transfer" not in _task_cols:
        cursor.execute("ALTER TABLE tasks ADD COLUMN delete_source_after_transfer INTEGER DEFAULT 0")
    if "enable_realtime_monitor" not in _task_cols:
        cursor.execute("ALTER TABLE tasks ADD COLUMN enable_realtime_monitor INTEGER DEFAULT 0")
    if "enable_missing_fill" not in _task_cols:
        cursor.execute("ALTER TABLE tasks ADD COLUMN enable_missing_fill INTEGER DEFAULT 0")
    # 初始化 sort_order：为 0/NULL 的记录按 id 赋值，保证顺序稳定可预测
    cursor.execute("UPDATE tasks SET sort_order = id WHERE sort_order IS NULL OR sort_order = 0")
    
    # 创建传送日志表（用于「传送历史」）
    cursor.execute('''CREATE TABLE IF NOT EXISTS transfer_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER,
        file_path TEXT,
        status TEXT,
        timestamp TEXT,
        detail TEXT,
        FOREIGN KEY (task_id) REFERENCES tasks (id)
    )''')
    cursor.execute("PRAGMA table_info(transfer_logs)")
    _tl_cols = [row[1] for row in cursor.fetchall()]
    if 'detail' not in _tl_cols:
        cursor.execute("ALTER TABLE transfer_logs ADD COLUMN detail TEXT")
    
    # 创建传输进度表，用于支持断点续传
    cursor.execute('''CREATE TABLE IF NOT EXISTS transfer_progress (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_id INTEGER,
        file_path TEXT,
        dest_path TEXT,
        bytes_transferred INTEGER DEFAULT 0,
        total_bytes INTEGER DEFAULT 0
    )''')
    # 与断点续传/清理逻辑一致：旧库或早期建表缺列时补齐（CREATE IF NOT EXISTS 不会改已有表结构）
    cursor.execute("PRAGMA table_info(transfer_progress)")
    _tp_cols = [row[1] for row in cursor.fetchall()]
    if "status" not in _tp_cols:
        cursor.execute("ALTER TABLE transfer_progress ADD COLUMN status TEXT")
    if "timestamp" not in _tp_cols:
        cursor.execute("ALTER TABLE transfer_progress ADD COLUMN timestamp TEXT")
    try:
        cursor.execute(
            """UPDATE transfer_progress SET status = 'completed'
               WHERE (status IS NULL OR TRIM(COALESCE(status, '')) = '')
               AND COALESCE(total_bytes, 0) > 0
               AND COALESCE(bytes_transferred, 0) >= total_bytes"""
        )
        cursor.execute(
            """UPDATE transfer_progress SET status = 'in_progress'
               WHERE status IS NULL OR TRIM(COALESCE(status, '')) = ''"""
        )
        _ts_now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute(
            """UPDATE transfer_progress SET timestamp = ?
               WHERE timestamp IS NULL OR TRIM(COALESCE(timestamp, '')) = ''""",
            (_ts_now,),
        )
    except Exception:
        pass
    
    # 创建配置表，用于存储软件设置
    cursor.execute('''CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT
    )''')
    
    # 创建配置文件表
    cursor.execute('''CREATE TABLE IF NOT EXISTS config_files (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        file_path TEXT UNIQUE NOT NULL,
        last_used TEXT
    )''')
    
    # 创建用户反馈表
    cursor.execute('''CREATE TABLE IF NOT EXISTS feedback (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        content TEXT NOT NULL,
        timestamp TEXT NOT NULL,
        is_read INTEGER DEFAULT 0
    )''')
    
    # 多组存储凭据（SMB / FTP 预留 / 云存储预留），密码字段存 XOR+Base64 混淆文本
    cursor.execute('''CREATE TABLE IF NOT EXISTS storage_credentials (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        protocol TEXT NOT NULL DEFAULT 'smb',
        host TEXT,
        share TEXT,
        base_path TEXT,
        username TEXT,
        password_obf TEXT,
        extra_json TEXT,
        priority INTEGER DEFAULT 100,
        enabled INTEGER DEFAULT 1
    )''')
        
    _set_db_schema_version(cursor)


def init_db():
    """初始化数据库：全局写锁 + 重试；schema 已是最新则跳过重迁移。"""
    logger.debug("initializing database at %s", _get_db_path())
    last_err = None
    for attempt in range(_INIT_DB_MAX_RETRIES):
        conn = None
        try:
            with sqlite_write_lock():
                conn = connect_db(10)
                cursor = conn.cursor()
                if _is_db_schema_current(cursor):
                    _apply_db_pragmas(cursor)
                    conn.commit()
                    logger.debug("database schema up-to-date, skip heavy migration")
                    return True
                _init_db_full_schema(cursor)
                conn.commit()
                logger.debug("database initialized successfully (full migration)")
                return True
        except sqlite3.OperationalError as e:
            last_err = e
            if "locked" in str(e).lower() and attempt < _INIT_DB_MAX_RETRIES - 1:
                logger.warning(
                    "init_db locked (attempt %s/%s), retry...",
                    attempt + 1,
                    _INIT_DB_MAX_RETRIES,
                )
                time.sleep(_INIT_DB_RETRY_DELAY_SEC)
                continue
            logger.error("database initialization failed: %s", e)
            return False
        except Exception as e:
            last_err = e
            logger.error("database initialization failed: %s", e)
            return False
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
    if last_err is not None:
        logger.error("database initialization gave up: %s", last_err)
    return False


def append_transfer_log(task_id, file_path, status, detail=None):
    """向 transfer_logs 写入一条记录（供「传送历史」查询）。"""
    try:
        tid = int(task_id) if task_id is not None and str(task_id).strip() != "" else None
    except (TypeError, ValueError):
        tid = None

    fp = (file_path or "").strip() or None
    st = (status or "").strip() or "unknown"
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    det = detail
    if det is not None:
        det = str(det).replace("\x00", "")
        if len(det) > 2000:
            det = det[:2000] + "…"

    # 去重/降噪：同任务+文件+状态在短时间内重复上报，只写一次
    now = time.time()
    key = (tid, fp, st)
    last = _recent_transfer_logs.get(key)
    if last is not None and (now - last) < _RECENT_LOG_DEDUP_WINDOW_SEC:
        return
    _recent_transfer_logs[key] = now
    if len(_recent_transfer_logs) > 5000:
        cutoff = now - 60.0
        _recent_transfer_logs.update({k: v for k, v in _recent_transfer_logs.items() if v >= cutoff})

    try:
        with sqlite_write_lock():
            conn = connect_db(3)
            cur = conn.cursor()
            cur.execute(
                """INSERT INTO transfer_logs (task_id, file_path, status, detail, timestamp)
                   VALUES (?, ?, ?, ?, ?)""",
                (tid, fp, st, det, ts),
            )
            # 长期运行：自动清理旧日志，避免 transfer_logs 无限增长导致查询变慢/库变大
            try:
                max_rows = _get_cached_setting_int(
                    "transfer_logs_max_rows", int(TRANSFER_LOGS_MAX_ROWS), ttl_sec=5.0
                )
                if max_rows > 0:
                    cur.execute(
                        """
                        DELETE FROM transfer_logs
                        WHERE id <= (
                            SELECT id FROM transfer_logs
                            ORDER BY id DESC
                            LIMIT 1 OFFSET ?
                        )
                        """,
                        (max_rows,),
                    )
            except Exception:
                pass
            conn.commit()
            conn.close()
    except Exception as e:
        logger.warning("append_transfer_log 失败: %s", e)


TASK_HEADERS = [
    "ID", "任务名称", "源路径", "进度", "目标路径", "文件筛选",
    "日期筛选(天)", "开始时间", "结束时间", "定时(分钟)", "cron表达式", "状态", "重复文件处理"
]


class TaskTableModel(QAbstractTableModel):
    """任务表 Model：支持大数据量显示 + 运行时进度增量更新。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows = []  # list[dict]
        self._row_by_id = {}

    def set_tasks(self, tasks):
        self.beginResetModel()
        self._rows = tasks
        self._row_by_id = {int(r["id"]): i for i, r in enumerate(self._rows) if r.get("id") is not None}
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(TASK_HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role != Qt.DisplayRole:
            return None
        if orientation == Qt.Horizontal and 0 <= section < len(TASK_HEADERS):
            return TASK_HEADERS[section]
        return None

    def _get_row(self, row):
        if row < 0 or row >= len(self._rows):
            return None
        return self._rows[row]

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row = self._get_row(index.row())
        if not row:
            return None

        col = index.column()
        if role == Qt.DisplayRole:
            if col == 0:
                return str(row.get("id", ""))
            if col == 1:
                return row.get("name", "") or ""
            if col == 2:
                return row.get("source_path", "") or ""
            if col == 3:
                return row.get("progress_text", "") or ""
            if col == 4:
                return row.get("destination_path", "") or ""
            if col == 5:
                return row.get("file_filter", "") or ""
            if col == 6:
                v = row.get("date_filter")
                return "" if v is None or int(v) < 0 else str(v)
            if col == 7:
                return row.get("start_date_filter", "") or ""
            if col == 8:
                return row.get("end_date_filter", "") or ""
            if col == 9:
                v = row.get("schedule_interval")
                return "" if v is None or int(v) <= 0 else str(v)
            if col == 10:
                return row.get("cron_expression", "") or ""
            if col == 11:
                return "启用" if int(row.get("is_enabled", 1) or 0) else "禁用"
            if col == 12:
                return row.get("duplicate_handling_cn", "") or ""
            return ""

        if role == Qt.ToolTipRole:
            val = self.data(index, Qt.DisplayRole)
            return "" if val is None else str(val)

        return None

    def task_id_at_row(self, row):
        r = self._get_row(row)
        if not r:
            return None
        try:
            return int(r.get("id"))
        except Exception:
            return None

    def row_for_task_id(self, task_id):
        try:
            return self._row_by_id.get(int(task_id))
        except Exception:
            return None

    def set_task_progress(self, task_id, progress_text):
        row = self.row_for_task_id(task_id)
        if row is None:
            return
        self._rows[row]["progress_text"] = progress_text
        ix = self.index(row, 3)
        self.dataChanged.emit(ix, ix, [Qt.DisplayRole])

    def tasks_in_order(self):
        return [int(r["id"]) for r in self._rows if r.get("id") is not None]


class TaskFilterProxyModel(QSortFilterProxyModel):
    """上传状态筛选：根据进度列文本/规则过滤行。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._upload_status = -1

    def set_upload_status(self, status):
        try:
            v = int(status)
        except Exception:
            v = -1
        if v == getattr(self, "_upload_status", None):
            return
        self._upload_status = v
        self.invalidateFilter()

    def filterAcceptsRow(self, source_row, source_parent):
        status = self._upload_status
        if status == -1:
            return True
        model = self.sourceModel()
        # 进度列文本
        ix = model.index(source_row, 3, source_parent)
        txt = (model.data(ix, Qt.DisplayRole) or "").strip()
        if status == 0:  # 未上传（进度列为空）
            return txt == ""
        if status == 1:  # 上传中（含排队）
            return "排队" in txt or "运行中" in txt or "进度" in txt
        if status == 2:  # 上传完成
            return "完成" in txt or txt == "100%"
        if status == 3:  # 上传失败
            return "失败" in txt
        return True


def _storage_cred_xor_secret():
    """与网络路径配置相同的机器相关混淆种子（离线可用）。"""
    seed = "DATA-UPLOAD|network-path|" + (os.environ.get("COMPUTERNAME") or "") + "|" + (os.environ.get("USERNAME") or "")
    return hashlib.sha256(seed.encode("utf-8", errors="ignore")).digest()


def _deobfuscate_storage_password(obf: str) -> str:
    if not obf:
        return ""
    try:
        data = base64.b64decode(obf.encode("ascii"), validate=False)
        key = _storage_cred_xor_secret()
        out = bytes([b ^ key[i % len(key)] for i, b in enumerate(data)])
        return out.decode("utf-8", errors="ignore")
    except Exception:
        return ""


def _parse_unc_host_share(path: str):
    """解析 UNC：\\\\host\\share 或 //host/share -> (host, share)。"""
    if not path:
        return None, None
    p = path.strip().replace("/", "\\")
    if not p.startswith("\\\\"):
        return None, None
    p2 = p[2:]
    parts = [x for x in p2.split("\\") if x]
    if len(parts) < 2:
        return None, None
    return parts[0], parts[1]


def _norm_path_prefix(s: str) -> str:
    if not s:
        return ""
    return s.strip().replace("/", "\\").rstrip("\\")


def _ensure_smb_net_use_for_path(task_id, path: str, log_emit=None):
    """对 UNC 路径按 storage_credentials 表匹配并执行 net use（失败仅记录日志）。"""
    try:
        if sys.platform != "win32":
            return
        host, share = _parse_unc_host_share(path)
        if not host or not share:
            return
        unc_root = "\\\\{}\\{}".format(host, share)

        conn = connect_db(3)
        cur = conn.cursor()
        cur.execute(
            """SELECT host, share, base_path, username, password_obf
               FROM storage_credentials
               WHERE enabled = 1 AND LOWER(protocol) IN ('smb','unc','share','lan')
               ORDER BY priority ASC, id ASC"""
        )
        rows = cur.fetchall()
        conn.close()

        host_l = host.lower()
        share_l = share.lower()
        best = None
        best_rank = -1
        for h, sh, base, user, pobf in rows:
            if not user:
                continue
            if not h or str(h).strip().lower() != host_l:
                continue
            if sh and str(sh).strip().lower() != share_l:
                continue
            bp = _norm_path_prefix(str(base or ""))
            pnorm = path.replace("/", "\\")
            if bp:
                pfx = unc_root + "\\" + bp
                if not pnorm.lower().startswith(pfx.lower()):
                    continue
                rank = len(pfx)
            else:
                rank = len(unc_root)
            if best is None or rank > best_rank:
                best = (user, pobf)
                best_rank = rank

        if not best:
            if log_emit:
                log_emit(f"任务 {task_id}: 未找到匹配的 SMB 凭据: {unc_root}")
            return

        user, pobf = best
        password = _deobfuscate_storage_password(pobf or "")
        cmd = [
            "net",
            "use",
            unc_root,
            password,
            "/USER:{}".format(user),
            "/PERSISTENT:NO",
        ]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            if log_emit:
                log_emit(
                    "任务 {}: net use 失败 {}: {} {}".format(
                        task_id,
                        unc_root,
                        (r.stderr or "").strip(),
                        (r.stdout or "").strip(),
                    ).strip()
                )
        else:
            if log_emit:
                log_emit(f"任务 {task_id}: 已连接共享: {unc_root} (用户 {user})")
    except Exception as e:
        if log_emit:
            log_emit(f"任务 {task_id}: SMB 预连接异常(已忽略): {e}")


class TransferWorker(QThread):
    """文件传送工作线程"""
    progress = pyqtSignal(str, str, str, str)  # 文件路径, 状态, 详细信息, 任务ID
    finished_signal = pyqtSignal(str, str)  # 任务ID, 状态
    log_signal = pyqtSignal(str)  # 日志信号
    
    def __init__(
        self,
        task_id,
        source_path,
        destination_path,
        file_filter_str=None,
        date_filter_days=-1,
        start_date_str=None,
        end_date_str=None,
        repeat_handling='skip',
        copy_mode='keep_structure',
        delete_source_after_transfer=0,
        content_compare_timeout_sec=20,
        content_compare_sample_kb=64,
        realtime_debounce_ms=500,
        realtime_stable_seconds=2,
        override_files=None,
        copy_buffer_kb=None,
        progress_emit_interval_ms=None,
        parallel_files=1,
        parent=None,
    ):
        super().__init__(parent)
        self.task_id = task_id
        self.source_path = source_path
        self.destination_path = destination_path
        self.file_filter_str = file_filter_str
        self.date_filter_days = date_filter_days
        self.start_date_str = start_date_str
        self.end_date_str = end_date_str
        self.repeat_handling = repeat_handling
        self.copy_mode = (copy_mode or "keep_structure").strip() or "keep_structure"
        self.delete_source_after_transfer = 1 if str(delete_source_after_transfer).strip() in ("1", "true", "True", "yes", "on") else 0
        try:
            self.content_compare_timeout_sec = max(0, int(content_compare_timeout_sec or 0))
        except Exception:
            self.content_compare_timeout_sec = 20
        try:
            self.content_compare_sample_kb = max(0, int(content_compare_sample_kb or 0))
        except Exception:
            self.content_compare_sample_kb = 64
        self.realtime_debounce_ms = max(0, int(realtime_debounce_ms or 0))
        self.realtime_stable_seconds = max(0, int(realtime_stable_seconds or 0))
        # override_files=None：全量扫描；传入 list（可为空）表示“指定文件列表模式”
        self.override_files = list(override_files) if override_files is not None else None
        # 仅用于“目标缺失补充 / 传送指定文件”等场景：忽略 transfer_progress 中 completed 记录，
        # 否则目标端被删但源端未变时，候选文件会被误判为“已传完”而永远不再补传。
        self.ignore_completed_progress = override_files is not None
        self.is_paused = False
        self.is_stopped = False
        self._pause_condition = None
        try:
            buf_kb = int(copy_buffer_kb if copy_buffer_kb is not None else DEFAULT_TRANSFER_COPY_BUFFER_KB)
        except Exception:
            buf_kb = DEFAULT_TRANSFER_COPY_BUFFER_KB
        buf_kb = max(64, min(8192, buf_kb))
        self._copy_buffer_bytes = buf_kb * 1024
        try:
            emit_ms = int(
                progress_emit_interval_ms
                if progress_emit_interval_ms is not None
                else DEFAULT_TRANSFER_PROGRESS_EMIT_MS
            )
        except Exception:
            emit_ms = DEFAULT_TRANSFER_PROGRESS_EMIT_MS
        self._progress_emit_interval_sec = max(0.1, min(2.0, emit_ms / 1000.0))
        try:
            self.parallel_files = max(1, min(4, int(parallel_files or 1)))
        except Exception:
            self.parallel_files = 1
        self._ftp_session = None
        self._dest_precheck_cache = {}
        self._progress_last_emit = 0.0
        self._ftp_lock = threading.Lock()

    def _compute_dest_path_for_file(self, file_path: str) -> str:
        """根据复制模式计算目标文件路径。"""
        try:
            # FTP/FTPS：目标为 URL，使用 URL 拼接，不走 os.path.join
            if self._is_ftp_destination():
                rel = os.path.basename(file_path) if (self.copy_mode or "").strip().lower() == "flat" else os.path.relpath(file_path, self.source_path)
                rel = rel.replace("\\", "/").lstrip("/")
                return self._ftp_build_remote_path(rel)
            if (self.copy_mode or "").strip().lower() == "flat":
                return os.path.join(self.destination_path, os.path.basename(file_path))
            # keep_structure：保持源目录相对结构
            rel = os.path.relpath(file_path, self.source_path)
            rel = rel.lstrip("\\/")  # 安全处理
            return os.path.join(self.destination_path, rel)
        except Exception:
            return os.path.join(self.destination_path, os.path.basename(file_path))

    def _is_ftp_destination(self) -> bool:
        try:
            p = (self.destination_path or "").strip().lower()
            return p.startswith("ftp://") or p.startswith("ftps://") or p.startswith("ftp:") or p.startswith("ftps:")
        except Exception:
            return False

    def _ftp_parse_base(self):
        """解析 destination_path 为 (scheme, host, port, base_dir, user, pass)."""
        scheme = "ftp"
        host = ""
        port = 21
        base_dir = "/"
        user = ""
        pw = ""
        raw = (self.destination_path or "").strip()
        try:
            if raw.lower().startswith(("ftp://", "ftps://")):
                u = urllib.parse.urlparse(raw)
                scheme = (u.scheme or "ftp").lower()
                host = u.hostname or ""
                port = int(u.port or (990 if scheme == "ftps" else 21))
                base_dir = u.path or "/"
                user = urllib.parse.unquote(u.username or "")
                pw = urllib.parse.unquote(u.password or "")
            else:
                # 兼容旧写法：ftp:host/path
                low = raw.lower()
                scheme = "ftps" if low.startswith("ftps:") else "ftp"
                rest = raw.split(":", 1)[1] if ":" in raw else raw
                rest = rest.lstrip("/").lstrip("\\")
                # rest 可能是 host/path
                parts = rest.split("/", 1)
                host = parts[0].strip()
                base_dir = "/" + (parts[1] if len(parts) > 1 else "").lstrip("/")
                port = 990 if scheme == "ftps" else 21
        except Exception:
            pass

        base_dir = (base_dir or "/").replace("\\", "/")
        if not base_dir.startswith("/"):
            base_dir = "/" + base_dir
        base_dir = base_dir.rstrip("/") or "/"

        # URL 未提供账号密码：从 storage_credentials 匹配
        if host and not user:
            try:
                conn = connect_db(3)
                cur = conn.cursor()
                cur.execute(
                    """SELECT protocol, host, username, password_obf, extra_json
                       FROM storage_credentials
                       WHERE enabled=1 AND LOWER(protocol) IN ('ftp','ftps')
                       ORDER BY priority ASC, id ASC"""
                )
                rows = cur.fetchall()
                conn.close()
                host_l = host.lower()
                for pr, h, u2, pobf, extra in rows:
                    if not h or str(h).strip().lower() != host_l:
                        continue
                    if u2:
                        user = str(u2)
                        pw = _deobfuscate_storage_password(pobf or "")
                        # extra_json 里可覆盖端口/tls/passive
                        try:
                            j = json.loads(extra) if extra else None
                            if isinstance(j, dict):
                                if j.get("port"):
                                    port = int(j.get("port") or port)
                                if j.get("tls") is True:
                                    scheme = "ftps"
                                if j.get("tls") is False and scheme == "ftps":
                                    scheme = "ftp"
                        except Exception:
                            pass
                        break
            except Exception:
                pass

        return scheme, host, port, base_dir, user, pw

    def _ftp_build_remote_path(self, rel_posix: str) -> str:
        """把相对路径拼到 FTP base_dir 下，返回远端 posix 路径（不含 scheme/host）。"""
        rel_posix = (rel_posix or "").replace("\\", "/").lstrip("/")
        scheme, host, port, base_dir, user, pw = self._ftp_parse_base()
        if not base_dir or base_dir == "/":
            return "/" + rel_posix if rel_posix else "/"
        return base_dir + ("/" + rel_posix if rel_posix else "")

    def _ftp_connect(self):
        """建立 FTP/FTPS 连接并返回实例；失败抛异常。"""
        scheme, host, port, base_dir, user, pw = self._ftp_parse_base()
        if not host:
            raise RuntimeError("FTP 目标地址缺少主机（例如 ftp://host/path）")
        import ftplib
        import socket
        timeout = 20
        passive = True
        # 允许从 storage_credentials.extra_json 或 URL 的 query 扩展（后续可加）
        try:
            conn = connect_db(3)
            cur = conn.cursor()
            cur.execute(
                """SELECT extra_json FROM storage_credentials
                   WHERE enabled=1 AND LOWER(protocol)=? AND LOWER(host)=?
                   ORDER BY priority ASC, id ASC LIMIT 1""",
                (scheme, host.lower()),
            )
            r = cur.fetchone()
            conn.close()
            if r and r[0]:
                j = json.loads(r[0])
                if isinstance(j, dict):
                    timeout = int(j.get("timeout", timeout) or timeout)
                    passive = bool(j.get("passive", passive))
        except Exception:
            pass

        socket.setdefaulttimeout(timeout)
        if scheme == "ftps":
            ftp = ftplib.FTP_TLS()
        else:
            ftp = ftplib.FTP()
        ftp.connect(host=host, port=int(port), timeout=timeout)
        ftp.login(user=user or "anonymous", passwd=pw or "")
        try:
            ftp.set_pasv(bool(passive))
        except Exception:
            pass
        if scheme == "ftps":
            try:
                ftp.prot_p()
            except Exception:
                pass
        return ftp, base_dir

    def _ftp_mkdirs(self, ftp, remote_dir: str):
        """递归创建远端目录（忽略已存在错误）。"""
        remote_dir = (remote_dir or "/").replace("\\", "/")
        if not remote_dir or remote_dir == "/":
            return
        parts = [p for p in remote_dir.split("/") if p]
        cur = ""
        for p in parts:
            cur = cur + "/" + p
            try:
                ftp.mkd(cur)
            except Exception:
                pass

    def _ftp_remote_exists_size(self, ftp, remote_path: str):
        """返回 (exists, size)；size 可能为 None。"""
        try:
            sz = ftp.size(remote_path)
            if sz is not None:
                return True, int(sz)
        except Exception:
            pass
        # 尝试 NLST 判断存在
        try:
            parent = remote_path.rsplit("/", 1)[0] or "/"
            name = remote_path.rsplit("/", 1)[-1]
            lst = ftp.nlst(parent)
            if any(x.rstrip("/").endswith("/" + name) or x.rstrip("/")==name for x in lst):
                return True, None
        except Exception:
            pass
        return False, None

    def _ftp_upload_file(self, ftp, local_path: str, remote_path: str):
        """上传文件（覆盖写入）。"""
        remote_path = remote_path.replace("\\", "/")
        remote_dir = remote_path.rsplit("/", 1)[0] or "/"
        self._ftp_mkdirs(ftp, remote_dir)
        blocksize = max(64 * 1024, min(self._copy_buffer_bytes, 4 * 1024 * 1024))
        with open(local_path, "rb") as f:
            ftp.storbinary("STOR " + remote_path, f, blocksize=blocksize)

    def _ftp_acquire(self):
        """任务级复用 FTP 连接（run 结束须 _ftp_release）。"""
        if self._ftp_session is not None:
            return self._ftp_session
        self._ftp_session, _ = self._ftp_connect()
        return self._ftp_session

    def _ftp_release(self):
        ftp = self._ftp_session
        self._ftp_session = None
        if not ftp:
            return
        try:
            ftp.quit()
        except Exception:
            try:
                ftp.close()
            except Exception:
                pass

    def _emit_progress_throttled(self, file_path, status, details, task_id):
        """节流 progress 信号，避免小块复制时刷爆 UI。"""
        if status != "progress":
            self.progress.emit(file_path, status, details, str(task_id))
            return
        now = time.time()
        if (now - self._progress_last_emit) >= self._progress_emit_interval_sec:
            self._progress_last_emit = now
            self.progress.emit(file_path, status, details, str(task_id))

    @staticmethod
    def _is_database_file(file_path: str) -> bool:
        try:
            return os.path.splitext(file_path)[1].lower() in DATABASE_FILE_EXTENSIONS
        except Exception:
            return False

    def _source_dest_mtime_differ(self, source_file_path: str, dest_file_path: str) -> bool:
        """源/目标修改时间相差超过容差则视为需要同步。"""
        try:
            sm = os.stat(source_file_path).st_mtime
            dm = os.stat(dest_file_path).st_mtime
            return abs(sm - dm) > float(MTIME_COMPARE_TOLERANCE_SEC)
        except Exception:
            return True

    def _dest_needs_retransfer(self, source_file_path: str, progress_info: dict, ftp=None) -> bool:
        """
        进度表标记 completed 时，若目标相对源「有差异」（缺失、大小不一致、修改时间不同等），仍需要再传。
        本地/映射盘走 os 探测；FTP 走 SIZE/NLST（与 run() 中远端判断一致）。连接失败时保守返回 True，避免误跳过。
        """
        try:
            if self._is_ftp_destination():
                try:
                    src_sz = int(os.path.getsize(source_file_path))
                except Exception:
                    return True
                dest_remote = self._compute_dest_path_for_file(source_file_path)
                own_ftp = False
                if ftp is None:
                    try:
                        ftp, _ = self._ftp_connect()
                        own_ftp = True
                    except Exception:
                        return True
                try:
                    dest_exists, dest_size = self._ftp_remote_exists_size(ftp, dest_remote)
                finally:
                    if own_ftp and ftp is not None:
                        try:
                            ftp.quit()
                        except Exception:
                            try:
                                ftp.close()
                            except Exception:
                                pass
                if not dest_exists:
                    return True
                if dest_size is not None:
                    if int(dest_size) != int(src_sz):
                        return True
                    tb = progress_info.get("total_bytes") if isinstance(progress_info, dict) else None
                    if tb and int(tb) > 0 and int(dest_size) != int(tb):
                        return True
                    # FTP 无可靠 mtime：数据库文件大小相同仍重传，避免同大小旧内容
                    if self._is_database_file(source_file_path):
                        return True
                    return False
                # 存在但拿不到 SIZE：无法确认与源是否一致，仅在与进度记录明显不符时再传
                tb = progress_info.get("total_bytes") if isinstance(progress_info, dict) else None
                if tb and int(tb) > 0 and int(tb) != int(src_sz):
                    return True
                if self._is_database_file(source_file_path):
                    return True
                return False
            dest_fp = self._compute_dest_path_for_file(source_file_path)
            if not os.path.exists(dest_fp):
                return True
            try:
                src_sz = os.path.getsize(source_file_path)
            except Exception:
                src_sz = None
            try:
                dst_sz = os.path.getsize(dest_fp)
            except Exception:
                return True
            tb = progress_info.get("total_bytes") if isinstance(progress_info, dict) else None
            if tb and int(tb) > 0 and dst_sz != int(tb):
                return True
            if src_sz is not None and dst_sz != int(src_sz):
                return True
            # 大小相同：必须修改时间也一致（容差内），否则需要再传
            try:
                if self._source_dest_mtime_differ(source_file_path, dest_fp):
                    return True
            except Exception:
                return True
            return False
        except Exception:
            return True

    def _unique_flat_dest_path(self, dest_file_path: str) -> str:
        """扁平化复制时，生成不冲突的目标文件名。"""
        try:
            base = os.path.basename(dest_file_path)
            root, ext = os.path.splitext(base)
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            parent = os.path.dirname(dest_file_path)
            for i in range(1, 10000):
                name = f"{root}__{ts}__{i:03d}{ext}"
                cand = os.path.join(parent, name)
                if not os.path.exists(cand):
                    return cand
        except Exception:
            pass
        return dest_file_path

    def _wait_for_file_stable(self, file_path):
        """实时传送稳定性：等待文件在一段时间内大小/修改时间不再变化。"""
        try:
            stable_sec = self.realtime_stable_seconds
            if stable_sec <= 0:
                return True
            interval = max(0.05, self.realtime_debounce_ms / 1000.0)

            last_sig = None
            stable_since = None
            deadline = time.time() + max(30.0, stable_sec * 10.0)  # 防止卡死：最长等待

            while time.time() < deadline:
                if self.is_stopped:
                    return False
                while self.is_paused and not self.is_stopped:
                    self.msleep(100)
                try:
                    st = os.stat(file_path)
                    sig = (st.st_size, st.st_mtime)
                except FileNotFoundError:
                    return False

                now = time.time()
                if sig != last_sig:
                    last_sig = sig
                    stable_since = now
                else:
                    if stable_since is not None and (now - stable_since) >= stable_sec:
                        return True

                time.sleep(interval)

            # 超时：为稳定起见，不阻塞任务，允许继续（但记录日志）
            self.log_signal.emit(f"文件稳定等待超时，继续传送: {file_path}")
            return True
        except Exception as e:
            self.log_signal.emit(f"等待文件稳定时出错(已忽略): {e}")
            return True
    
    def _compare_file_content(self, file1, file2):
        """比较两个文件的内容是否相同（分层判定：大小→采样→全量，带超时保护）。"""
        try:
            # 0) 先比大小：不同必然不一致
            file1_size = os.path.getsize(file1)
            file2_size = os.path.getsize(file2)
            if file1_size != file2_size:
                return False

            # 1) 采样指纹：只读少量字节，尽快判不一致
            sample_bytes = int(self.content_compare_sample_kb or 0) * 1024
            if sample_bytes > 0 and file1_size > 0:
                import hashlib

                def _sample_digest(path: str) -> bytes:
                    h = hashlib.sha256()
                    with open(path, "rb") as f:
                        # 头
                        h.update(f.read(sample_bytes))
                        # 尾
                        if file1_size > sample_bytes:
                            try:
                                f.seek(max(0, file1_size - sample_bytes), os.SEEK_SET)
                                h.update(f.read(sample_bytes))
                            except Exception:
                                pass
                        # 中间采样：文件足够大时再采 2 个点
                        if file1_size > sample_bytes * 6:
                            for frac in (1 / 3, 2 / 3):
                                try:
                                    pos = int(file1_size * frac)
                                    pos = max(0, min(file1_size - sample_bytes, pos))
                                    f.seek(pos, os.SEEK_SET)
                                    h.update(f.read(sample_bytes))
                                except Exception:
                                    pass
                    return h.digest()

                if _sample_digest(file1) != _sample_digest(file2):
                    return False

            # 2) 全量对比：最准，但加超时保护防卡死
            start = time.time()
            timeout = float(self.content_compare_timeout_sec or 0)

            buffer_size = 4 * 1024 * 1024  # 4MB：减少 IO 次数，更稳
            with open(file1, "rb") as f1, open(file2, "rb") as f2:
                while True:
                    if timeout > 0 and (time.time() - start) > timeout:
                        self.log_signal.emit(f"内容对比超时({int(timeout)}s)，按不一致处理: {file1}")
                        return False
                    c1 = f1.read(buffer_size)
                    c2 = f2.read(buffer_size)
                    if c1 != c2:
                        return False
                    if not c1 and not c2:
                        return True
        except Exception as e:
            # 处理文件读取错误
            self.log_signal.emit(f"比较文件内容时出错: {str(e)}")
            return False

    def _process_one_file(self, file_path):
        """
        处理单个文件。返回 'stop' | 'counted'（计入进度）| 'continue'（未计入）。
        """
        if self.is_stopped:
            return "stop"
        while self.is_paused and not self.is_stopped:
            self.msleep(100)
        if self.is_stopped:
            return "stop"

        if not os.path.exists(file_path):
            error_msg = "文件不存在，可能已被删除"
            self.progress.emit(file_path, "error", error_msg, str(self.task_id))
            self.log_signal.emit(f"任务 {self.task_id}: 文件不存在，可能已被删除: {file_path}")
            return "continue"

        if not os.access(file_path, os.R_OK):
            error_msg = "文件不可读，没有读取权限"
            self.progress.emit(file_path, "error", error_msg, str(self.task_id))
            self.log_signal.emit(f"任务 {self.task_id}: 文件不可读，没有读取权限: {file_path}")
            return "continue"

        dest_file_path = self._compute_dest_path_for_file(file_path)
        try:
            if not self._is_ftp_destination():
                os.makedirs(os.path.dirname(dest_file_path), exist_ok=True)
        except Exception:
            pass

        cached = self._dest_status_from_cache(dest_file_path)
        dest_exists = False
        dest_size = None
        dest_mtime = None
        if cached is not None:
            dest_exists, dest_size, dest_mtime = cached
        elif self._is_ftp_destination():
            try:
                with self._ftp_lock:
                    ftp = self._ftp_acquire()
                    dest_exists, dest_size = self._ftp_remote_exists_size(ftp, dest_file_path)
            except Exception:
                dest_exists = False
        else:
            dest_exists = os.path.exists(dest_file_path)
            if dest_exists:
                try:
                    st = os.stat(dest_file_path)
                    dest_size = st.st_size
                    dest_mtime = st.st_mtime
                except Exception:
                    dest_exists = False

        if dest_exists:
            source_stat = os.stat(file_path)
            is_flat = (self.copy_mode or "").strip().lower() == "flat"

            if self.repeat_handling == "skip_by_size_date":
                same_size = (
                    (dest_size == source_stat.st_size)
                    if self._is_ftp_destination()
                    else (source_stat.st_size == dest_size)
                )
                same_time = (
                    True
                    if self._is_ftp_destination()
                    else (
                        dest_mtime is not None
                        and source_stat.st_mtime == dest_mtime
                    )
                )
                if (self._is_ftp_destination() and same_size) or (
                    not self._is_ftp_destination() and same_size and same_time
                ):
                    # 数据库：大小+日期相同仍可能内容不同，改做内容比对
                    if (
                        not self._is_ftp_destination()
                        and self._is_database_file(file_path)
                    ):
                        if self._compare_file_content(file_path, dest_file_path):
                            self.progress.emit(
                                file_path,
                                "skipped",
                                "数据库文件内容相同，跳过",
                                str(self.task_id),
                            )
                            self.log_signal.emit(
                                f"任务 {self.task_id}: 数据库文件内容相同，跳过 {file_path}"
                            )
                            return "counted"
                        self.log_signal.emit(
                            f"任务 {self.task_id}: 数据库文件大小日期相同但内容不同，覆盖 {file_path}"
                        )
                    else:
                        self.progress.emit(
                            file_path, "skipped", "文件大小和日期相同，跳过", str(self.task_id)
                        )
                        self.log_signal.emit(
                            f"任务 {self.task_id}: 文件大小和日期相同，跳过 {file_path}"
                        )
                        return "counted"
                if is_flat:
                    new_dest = self._unique_flat_dest_path(dest_file_path)
                    if new_dest != dest_file_path:
                        self.log_signal.emit(
                            f"任务 {self.task_id}: 扁平化复制同名冲突，重命名落盘: "
                            f"{os.path.basename(dest_file_path)} -> {os.path.basename(new_dest)}"
                        )
                    dest_file_path = new_dest
                else:
                    self.log_signal.emit(
                        f"任务 {self.task_id}: 文件大小或日期不同，覆盖 {file_path}"
                    )
            elif self.repeat_handling == "overwrite_by_size_date":
                same_size = (
                    (dest_size == source_stat.st_size)
                    if self._is_ftp_destination()
                    else (source_stat.st_size == dest_size)
                )
                same_time = (
                    True
                    if self._is_ftp_destination()
                    else (
                        dest_mtime is not None
                        and source_stat.st_mtime == dest_mtime
                    )
                )
                if (self._is_ftp_destination() and same_size) or (
                    not self._is_ftp_destination() and same_size and same_time
                ):
                    if (
                        not self._is_ftp_destination()
                        and self._is_database_file(file_path)
                    ):
                        if self._compare_file_content(file_path, dest_file_path):
                            self.progress.emit(
                                file_path,
                                "skipped",
                                "数据库文件内容相同，跳过",
                                str(self.task_id),
                            )
                            self.log_signal.emit(
                                f"任务 {self.task_id}: 数据库文件内容相同，跳过 {file_path}"
                            )
                            return "counted"
                        self.log_signal.emit(
                            f"任务 {self.task_id}: 数据库文件大小日期相同但内容不同，覆盖 {file_path}"
                        )
                    else:
                        self.progress.emit(
                            file_path, "skipped", "文件大小和日期相同，跳过", str(self.task_id)
                        )
                        self.log_signal.emit(
                            f"任务 {self.task_id}: 文件大小和日期相同，跳过 {file_path}"
                        )
                        return "counted"
                self.log_signal.emit(
                    f"任务 {self.task_id}: 文件大小或日期不同，覆盖 {file_path}"
                )
            elif self.repeat_handling == "skip_by_content":
                if self._is_ftp_destination():
                    if dest_size == source_stat.st_size and dest_size is not None:
                        self.progress.emit(
                            file_path,
                            "skipped",
                            "文件内容相同(按大小判断)，跳过",
                            str(self.task_id),
                        )
                        self.log_signal.emit(
                            f"任务 {self.task_id}: FTP 目标大小相同，跳过 {file_path}"
                        )
                        return "counted"
                    self.log_signal.emit(
                        f"任务 {self.task_id}: FTP 目标大小不同，覆盖 {file_path}"
                    )
                elif self._compare_file_content(file_path, dest_file_path):
                    self.progress.emit(
                        file_path, "skipped", "文件内容相同，跳过", str(self.task_id)
                    )
                    self.log_signal.emit(
                        f"任务 {self.task_id}: 文件内容相同，跳过 {file_path}"
                    )
                    return "counted"
                elif is_flat:
                    new_dest = self._unique_flat_dest_path(dest_file_path)
                    if new_dest != dest_file_path:
                        self.log_signal.emit(
                            f"任务 {self.task_id}: 扁平化复制同名冲突，重命名落盘: "
                            f"{os.path.basename(dest_file_path)} -> {os.path.basename(new_dest)}"
                        )
                    dest_file_path = new_dest
                else:
                    self.log_signal.emit(
                        f"任务 {self.task_id}: 文件内容不同，覆盖 {file_path}"
                    )

        if not self._wait_for_file_stable(file_path):
            self.progress.emit(
                file_path, "error", "文件不稳定或已停止，跳过", str(self.task_id)
            )
            return "continue"

        success, msg = self._transfer_file_chunked(file_path, dest_file_path)
        if success:
            self.progress.emit(file_path, "success", msg, str(self.task_id))
            try:
                if self.delete_source_after_transfer:
                    if not (
                        str(dest_file_path).lower().startswith("ftp:")
                        or str(dest_file_path).lower().startswith("ftps:")
                    ):
                        if os.path.exists(dest_file_path):
                            try:
                                if os.path.getsize(file_path) == os.path.getsize(dest_file_path):
                                    os.remove(file_path)
                                    self.log_signal.emit(
                                        f"任务 {self.task_id}: 传送成功后已删除源文件: {file_path}"
                                    )
                                else:
                                    self.log_signal.emit(
                                        f"任务 {self.task_id}: 源/目标大小不一致，未删除源文件: {file_path}"
                                    )
                            except Exception as e:
                                self.log_signal.emit(
                                    f"任务 {self.task_id}: 删除源文件失败(已忽略): {file_path}，原因: {e}"
                                )
            except Exception:
                pass
            return "counted"

        error_msg = f"传送失败: {msg}"
        self.progress.emit(file_path, "error", error_msg, str(self.task_id))
        self.log_signal.emit(f"任务 {self.task_id}: 传送文件 {file_path} 时出错: {msg}")
        import traceback

        self.log_signal.emit(
            f"任务 {self.task_id}: 详细错误信息: {traceback.format_exc()}"
        )
        return "continue"
        
    def run(self):
        """执行文件传送任务"""
        # 确保os模块可用
        import os
        # 初始化变量，确保在所有分支中都可用
        transferred_files = 0
        total_files = 0
        
        try:
            self.log_signal.emit(f"开始执行任务 {self.task_id}: {self.source_path} -> {self.destination_path}")

            # SMB：对 UNC 预连接（凭据来自「存储凭据（多组）」表；失败不阻断，后续仍按原逻辑报错）
            try:
                _ensure_smb_net_use_for_path(self.task_id, self.source_path, self.log_signal.emit)
                _ensure_smb_net_use_for_path(self.task_id, self.destination_path, self.log_signal.emit)
            except Exception:
                pass
            
            # 增强路径有效性检查
            # 1. 检查源路径是否存在
            if not os.path.exists(self.source_path):
                error_msg = f"源路径 '{self.source_path}' 不存在"
                self.log_signal.emit(f"任务 {self.task_id}: {error_msg}")
                self.progress.emit('', 'error', error_msg, str(self.task_id))
                self.finished_signal.emit(str(self.task_id), "error")
                return
            
            # 2. 检查源路径是否有读取权限
            try:
                os.access(self.source_path, os.R_OK)
            except Exception:
                error_msg = f"无法读取源路径 '{self.source_path}'，请检查权限"
                self.log_signal.emit(f"任务 {self.task_id}: {error_msg}")
                self.progress.emit('', 'error', error_msg, str(self.task_id))
                self.finished_signal.emit(str(self.task_id), "error")
                return
            
            # 3. 检查目标路径是否有写入权限
            try:
                # 检查是否为FTP路径
                is_ftp = self._is_ftp_destination()
                if not is_ftp:
                    # 确保目标目录存在（仅本地路径需要）
                    os.makedirs(self.destination_path, exist_ok=True)
                    # 测试写入权限
                    test_file = os.path.join(self.destination_path, ".write_test.tmp")
                    with open(test_file, 'w') as f:
                        f.write("test")
                    os.remove(test_file)
                else:
                    # FTP：尝试建立连接验证可用性（失败会进入 except）
                    try:
                        ftp, _ = self._ftp_connect()
                        try:
                            ftp.quit()
                        except Exception:
                            try:
                                ftp.close()
                            except Exception:
                                pass
                    except Exception as e:
                        raise RuntimeError(f"FTP 连接失败: {e}")
            except Exception as e:
                error_msg = f"无法写入目标路径 '{self.destination_path}'，请检查权限: {e}"
                self.log_signal.emit(f"任务 {self.task_id}: {error_msg}")
                self.progress.emit('', 'error', error_msg, str(self.task_id))
                self.finished_signal.emit(str(self.task_id), "error")
                return
            
            # 4. 检查源路径和目标路径是否为同一位置
            try:
                source_real = os.path.realpath(self.source_path)
                dest_real = os.path.realpath(self.destination_path)
                if source_real == dest_real:
                    error_msg = "源路径和目标路径不能相同"
                    self.log_signal.emit(f"任务 {self.task_id}: {error_msg}")
                    self.progress.emit('', 'error', error_msg, str(self.task_id))
                    self.finished_signal.emit(str(self.task_id), "error")
                    return
            except Exception:
                # 如果获取真实路径失败，跳过此检查
                pass
            
            # 获取要传送的文件列表（缺失补充可指定 override_files）
            files_to_transfer = self.override_files if self.override_files is not None else self._get_files_to_transfer()
            
            total_files = len(files_to_transfer)
            transferred_files = 0
            
            # 任务开始时发送初始进度更新，显示0%进度条
            initial_progress = f"0/{total_files}"
            self.progress.emit('', 'progress', initial_progress, str(self.task_id))
            
            if not files_to_transfer:
                self.log_signal.emit(f"任务 {self.task_id}: 没有找到需要传送的文件")
                # 发送100%进度更新
                self.progress.emit('', 'progress', f"0/0", str(self.task_id))
                self.finished_signal.emit(str(self.task_id), "completed")
                return
            
            self.log_signal.emit(f"任务 {self.task_id}: 找到 {total_files} 个文件需要传送")
            
            # 确保目标目录存在（再次检查，防止并发修改，仅本地路径需要）
            is_ftp = self.destination_path.lower().startswith('ftp:') or self.destination_path.lower().startswith('ftps:')
            if not is_ftp:
                os.makedirs(self.destination_path, exist_ok=True)

            self._batch_precheck_dest(files_to_transfer)

            parallel = self.parallel_files
            if self._is_ftp_destination():
                parallel = 1

            def _after_one_file(result):
                nonlocal transferred_files
                if result == "stop":
                    return False
                if result == "counted":
                    transferred_files += 1
                progress_text = f"{transferred_files}/{total_files}"
                self.progress.emit("", "progress", progress_text, str(self.task_id))
                return True

            if parallel <= 1:
                for file_path in files_to_transfer:
                    if self.is_stopped:
                        self.log_signal.emit(f"任务 {self.task_id}: 任务被停止")
                        self.finished_signal.emit(str(self.task_id), "stopped")
                        return
                    result = self._process_one_file(file_path)
                    if not _after_one_file(result):
                        self.log_signal.emit(f"任务 {self.task_id}: 任务被停止")
                        self.finished_signal.emit(str(self.task_id), "stopped")
                        return
            else:
                from concurrent.futures import ThreadPoolExecutor, as_completed

                with ThreadPoolExecutor(max_workers=parallel) as pool:
                    futures = {
                        pool.submit(self._process_one_file, fp): fp for fp in files_to_transfer
                    }
                    for fut in as_completed(futures):
                        if self.is_stopped:
                            try:
                                pool.shutdown(wait=False, cancel_futures=True)
                            except TypeError:
                                pool.shutdown(wait=False)
                            self.log_signal.emit(f"任务 {self.task_id}: 任务被停止")
                            self.finished_signal.emit(str(self.task_id), "stopped")
                            return
                        try:
                            result = fut.result()
                        except Exception as e:
                            fp = futures.get(fut, "")
                            self.log_signal.emit(
                                f"任务 {self.task_id}: 处理文件 {fp} 异常: {e}"
                            )
                            result = "continue"
                        if not _after_one_file(result):
                            try:
                                pool.shutdown(wait=False, cancel_futures=True)
                            except TypeError:
                                pool.shutdown(wait=False)
                            self.log_signal.emit(f"任务 {self.task_id}: 任务被停止")
                            self.finished_signal.emit(str(self.task_id), "stopped")
                            return
            
            # 任务完成时发送100%进度更新
            final_progress = f"{transferred_files}/{total_files}"
            self.progress.emit('', 'progress', final_progress, str(self.task_id))
            
            self.log_signal.emit(f"任务 {self.task_id}: 传送完成，共处理 {transferred_files}/{total_files} 个文件")
            self.finished_signal.emit(str(self.task_id), "completed")
            
        except Exception as e:
            error_msg = f"任务执行出错: {str(e)}"
            self.log_signal.emit(f"任务 {self.task_id}: 执行出错: {e}")
            # 出错时发送当前进度更新
            self.progress.emit('', 'progress', f"{transferred_files}/{total_files}", str(self.task_id))
            self.finished_signal.emit(str(self.task_id), "error")
        finally:
            self._ftp_release()
    
    def _get_files_to_transfer(self):
        """
        获取需要传送的文件列表（支持断点续传）。
        与「先枚举源侧、再对照目标与进度」一致：先得到源侧候选，再结合 transfer_progress；
        对已 completed 的记录若目标缺失或不完整（_dest_needs_retransfer），则必须再次传送。
        手动运行与计划任务/调度共用本方法。
        """
        files_to_transfer = []

        if not os.path.exists(self.source_path):
            self.log_signal.emit(f"源路径不存在: {self.source_path}")
            return files_to_transfer

        conn = connect_db()
        cursor = conn.cursor()
        cursor.execute(
            """SELECT file_path, bytes_transferred, total_bytes, status
               FROM transfer_progress
               WHERE task_id = ?""",
            (self.task_id,),
        )
        progress_records = cursor.fetchall()
        conn.close()

        transferred_files = {}
        for record in progress_records:
            file_path, bytes_transferred, total_bytes, status = record
            transferred_files[file_path] = {
                "bytes_transferred": bytes_transferred,
                "total_bytes": total_bytes,
                "status": status,
            }

        # 源侧全量候选（仅筛选/日期，不看进度）→ 再叠加上目标与续传状态
        source_candidates = self._list_source_files_for_missing_fill()
        skip_completed_count = 0
        ftp_conn = None
        own_ftp = False
        if self._is_ftp_destination():
            try:
                ftp_conn, _ = self._ftp_connect()
                own_ftp = True
            except Exception:
                ftp_conn = None
        try:
            for file_path in source_candidates:
                if file_path in transferred_files:
                    st = transferred_files[file_path].get("status")
                    if st == "completed":
                        if self.ignore_completed_progress or self._dest_needs_retransfer(
                            file_path, transferred_files[file_path], ftp=ftp_conn
                        ):
                            files_to_transfer.append(file_path)
                        else:
                            skip_completed_count += 1
                    else:
                        files_to_transfer.append(file_path)
                else:
                    files_to_transfer.append(file_path)
        finally:
            if own_ftp and ftp_conn is not None:
                try:
                    ftp_conn.quit()
                except Exception:
                    try:
                        ftp_conn.close()
                    except Exception:
                        pass

        if skip_completed_count > 0:
            self.log_signal.emit(
                f"任务 {self.task_id}: 已跳过 {skip_completed_count} 个已完成且目标一致的文件"
            )

        return files_to_transfer

    def _batch_precheck_dest(self, files_to_transfer):
        """run() 前批量探测目标，避免每个文件重复 stat/FTP 握手。"""
        cache = {}
        if not files_to_transfer:
            self._dest_precheck_cache = cache
            return
        ftp = None
        if self._is_ftp_destination():
            try:
                ftp = self._ftp_acquire()
            except Exception:
                ftp = None
        for file_path in files_to_transfer:
            try:
                dest_fp = self._compute_dest_path_for_file(file_path)
            except Exception:
                continue
            if dest_fp in cache:
                continue
            try:
                if self._is_ftp_destination():
                    if ftp:
                        exists, size = self._ftp_remote_exists_size(ftp, dest_fp)
                        cache[dest_fp] = (exists, size, None)
                    else:
                        cache[dest_fp] = (False, None, None)
                elif os.path.exists(dest_fp):
                    st = os.stat(dest_fp)
                    cache[dest_fp] = (True, st.st_size, st.st_mtime)
                else:
                    cache[dest_fp] = (False, None, None)
            except Exception:
                cache[dest_fp] = (False, None, None)
        self._dest_precheck_cache = cache

    def _dest_status_from_cache(self, dest_file_path):
        """返回 (exists, size, mtime) 或 None（无缓存）。"""
        if not dest_file_path:
            return None
        return self._dest_precheck_cache.get(dest_file_path)

    def _iter_source_files(self):
        """scandir 递归枚举源文件，筛选时尽量复用一次 stat。"""
        if not os.path.exists(self.source_path):
            return
        if os.path.isfile(self.source_path):
            try:
                st = os.stat(self.source_path)
                if self._should_transfer_file(self.source_path, st=st):
                    yield self.source_path
            except Exception:
                if self._should_transfer_file(self.source_path):
                    yield self.source_path
            return
        stack = [self.source_path]
        while stack:
            if self.is_stopped:
                return
            cur = stack.pop()
            try:
                with os.scandir(cur) as it:
                    for entry in it:
                        if self.is_stopped:
                            return
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                stack.append(entry.path)
                            elif entry.is_file(follow_symlinks=False):
                                try:
                                    st = entry.stat(follow_symlinks=False)
                                except Exception:
                                    st = None
                                if self._should_transfer_file(entry.path, st=st):
                                    yield entry.path
                        except Exception:
                            continue
            except Exception as e:
                try:
                    self.log_signal.emit(f"遍历目录时出错: {e}")
                except Exception:
                    pass

    def _list_source_files_for_missing_fill(self):
        """
        枚举源侧符合筛选/日期条件的文件（不读 transfer_progress）。
        用于：① 目标缺失补充定时器的候选集；② _get_files_to_transfer 的「比对」第一步（与手动/自动触发一致）。
        """
        return list(self._iter_source_files())
    
    def _should_transfer_file(self, file_path, st=None):
        """判断文件是否应该被传送；st 为 os.stat 结果时可避免重复 stat。"""
        try:
            # 安全获取文件名
            try:
                file_name = os.path.basename(file_path)
            except Exception as e:
                self.log_signal.emit(f"获取文件名出错: {e}，跳过文件 {file_path}")
                return True
            
            # 文件过滤
            if self.file_filter_str:
                try:
                    if self.file_filter_str.startswith('*'):
                        # 通配符匹配（与编辑框提示一致：*.pdf;*.xps 多模式用分号/逗号分隔）
                        import fnmatch

                        raw = (self.file_filter_str or "").strip()
                        parts = [p.strip() for p in raw.replace(",", ";").split(";") if p.strip()]
                        patterns = parts if parts else [raw]
                        if not any(fnmatch.fnmatch(file_name, pat) for pat in patterns):
                            return False
                    else:
                        # 包含匹配
                        if self.file_filter_str.lower() not in file_name.lower():
                            return False
                except Exception as e:
                    # 文件过滤出错，记录日志并默认允许传送
                    self.log_signal.emit(f"文件过滤出错: {e}，跳过文件 {file_path} 的过滤")
            
            # 日期过滤（根据天数）
            if self.date_filter_days > 0:
                try:
                    if st is not None:
                        file_mtime = datetime.fromtimestamp(st.st_mtime)
                    else:
                        file_mtime = datetime.fromtimestamp(os.path.getmtime(file_path))
                    days_diff = (datetime.now() - file_mtime).days
                    if days_diff > self.date_filter_days:
                        return False
                except Exception as e:
                    # 日期过滤出错，记录日志并默认允许传送
                    self.log_signal.emit(f"日期过滤出错: {e}，跳过文件 {file_path} 的过滤")
            
            # 日期范围过滤
            if self.start_date_str and self.end_date_str:
                try:
                    # 处理日期字符串，移除可能存在的时间部分
                    def parse_date(date_str):
                        # 移除可能存在的时间部分
                        if ' ' in date_str:
                            date_str = date_str.split(' ')[0]
                        # 也可以使用更灵活的解析方式
                        return datetime.strptime(date_str, "%Y-%m-%d")
                    
                    start_date = parse_date(self.start_date_str)
                    end_date = parse_date(self.end_date_str)
                    if st is not None:
                        file_mtime = datetime.fromtimestamp(st.st_mtime)
                    else:
                        file_mtime = datetime.fromtimestamp(os.path.getmtime(file_path))
                    if not (start_date <= file_mtime <= end_date):
                        return False
                except Exception as e:
                    # 日期范围过滤出错，记录日志并默认允许传送
                    self.log_signal.emit(f"日期范围过滤出错: {e}，跳过文件 {file_path} 的过滤")
        except Exception as e:
            # 其他未预期的错误，记录日志并默认允许传送
            self.log_signal.emit(f"文件过滤判断出错: {e}，默认允许传送文件 {file_path}")
        
        # 默认允许传送
        return True
    
    def pause(self):
        """暂停任务"""
        self.is_paused = True
    
    def resume(self):
        """恢复任务"""
        self.is_paused = False
    
    def stop(self):
        """停止任务"""
        self.is_stopped = True
    
    def _transfer_file_chunked(self, file_path, dest_file_path):
        """分块传输文件，支持断点续传"""
        try:
            # 确保os模块可用
            import os
            import sqlite3
            is_ftp = self._is_ftp_destination()

            # 本地路径：确保父目录存在（支持“保持目录结构”）
            if not is_ftp:
                try:
                    os.makedirs(os.path.dirname(dest_file_path), exist_ok=True)
                except Exception:
                    pass
            
            # 获取源文件大小
            source_stat = os.stat(file_path)
            total_bytes = source_stat.st_size
            bytes_transferred = 0

            with sqlite_write_lock():
                conn = connect_db()
                cursor = conn.cursor()

                # 检查目标文件是否存在（仅本地路径需要）
                if not is_ftp and os.path.exists(dest_file_path):
                    dest_stat = os.stat(dest_file_path)
                    bytes_transferred = dest_stat.st_size
                    if bytes_transferred == total_bytes:
                        try:
                            mtime_match = dest_stat.st_mtime == source_stat.st_mtime
                            if mtime_match and not self._is_database_file(file_path):
                                cursor.execute(
                                    """UPDATE transfer_progress SET
                                            bytes_transferred = ?,
                                            total_bytes = ?,
                                            status = 'completed',
                                            timestamp = ?
                                          WHERE task_id = ? AND file_path = ?""",
                                    (
                                        bytes_transferred,
                                        total_bytes,
                                        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                        self.task_id,
                                        file_path,
                                    ),
                                )
                                conn.commit()
                                conn.close()
                                return True, "文件已传输完成，跳过"
                            if mtime_match and self._is_database_file(file_path):
                                if self._compare_file_content(file_path, dest_file_path):
                                    cursor.execute(
                                        """UPDATE transfer_progress SET
                                                bytes_transferred = ?,
                                                total_bytes = ?,
                                                status = 'completed',
                                                timestamp = ?
                                              WHERE task_id = ? AND file_path = ?""",
                                        (
                                            bytes_transferred,
                                            total_bytes,
                                            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                            self.task_id,
                                            file_path,
                                        ),
                                    )
                                    conn.commit()
                                    conn.close()
                                    return True, "数据库文件内容相同，跳过"
                        except Exception:
                            pass
                        try:
                            os.remove(dest_file_path)
                        except Exception:
                            try:
                                with open(dest_file_path, "wb"):
                                    pass
                            except Exception as e2:
                                conn.commit()
                                conn.close()
                                return (
                                    False,
                                    f"目标与源修改时间不一致但无法清空目标文件: {e2}",
                                )
                        bytes_transferred = 0
                    elif bytes_transferred > total_bytes:
                        os.remove(dest_file_path)
                        bytes_transferred = 0

                cursor.execute(
                    """SELECT id FROM transfer_progress
                       WHERE task_id = ? AND file_path = ?""",
                    (self.task_id, file_path),
                )
                progress_id = cursor.fetchone()

                if progress_id:
                    cursor.execute(
                        """UPDATE transfer_progress SET
                                dest_path = ?,
                                bytes_transferred = ?,
                                total_bytes = ?,
                                status = 'in_progress',
                                timestamp = ?
                              WHERE id = ?""",
                        (
                            dest_file_path,
                            bytes_transferred,
                            total_bytes,
                            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            progress_id[0],
                        ),
                    )
                else:
                    cursor.execute(
                        """INSERT INTO transfer_progress
                              (task_id, file_path, dest_path, bytes_transferred,
                               total_bytes, status, timestamp)
                              VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        (
                            self.task_id,
                            file_path,
                            dest_file_path,
                            bytes_transferred,
                            total_bytes,
                            "in_progress",
                            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        ),
                    )
                conn.commit()
                conn.close()

            # FTP 上传（复用任务级连接）
            if is_ftp:
                with self._ftp_lock:
                    ftp = self._ftp_acquire()
                    self._ftp_upload_file(ftp, file_path, dest_file_path)

                with sqlite_write_lock():
                    conn = connect_db()
                    cursor = conn.cursor()
                    cursor.execute(
                        """UPDATE transfer_progress SET
                               bytes_transferred = ?,
                               total_bytes = ?,
                               status = 'completed',
                               timestamp = ?
                           WHERE task_id = ? AND file_path = ?""",
                        (
                            total_bytes,
                            total_bytes,
                            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            self.task_id,
                            file_path,
                        ),
                    )
                    conn.commit()
                    conn.close()
                return True, "FTP 传送成功"

            # 分块传输文件（本地）
            buffer_size = self._copy_buffer_bytes
            last_db_flush_bytes = bytes_transferred
                
            with open(file_path, 'rb') as src, open(dest_file_path, 'ab') as dst:
                # 定位到上次中断的位置
                src.seek(bytes_transferred)
                dst.seek(bytes_transferred)
                
                while bytes_transferred < total_bytes:
                    # 检查停止信号
                    if self.is_stopped:
                        # 保存当前进度
                        with sqlite_write_lock():
                            conn = connect_db()
                            cursor = conn.cursor()
                            cursor.execute('''UPDATE transfer_progress SET 
                                                bytes_transferred = ?, 
                                                status = 'paused',
                                                timestamp = ? 
                                              WHERE task_id = ? AND file_path = ?''',
                                            (bytes_transferred, 
                                             datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                             self.task_id, file_path))
                            conn.commit()
                            conn.close()
                        return False, "任务被停止，已保存进度"
                    
                    # 检查暂停信号
                    while self.is_paused and not self.is_stopped:
                        self.msleep(100)
                    
                    # 读取文件块
                    chunk = src.read(buffer_size)
                    if not chunk:
                        break
                    
                    # 写入文件块
                    dst.write(chunk)
                    bytes_transferred += len(chunk)
                    
                    # 每传输约 1MB 更新一次进度记录
                    if bytes_transferred - last_db_flush_bytes >= (1024 * 1024):
                        last_db_flush_bytes = bytes_transferred
                        with sqlite_write_lock():
                            conn = connect_db()
                            cursor = conn.cursor()
                            cursor.execute('''UPDATE transfer_progress SET 
                                                bytes_transferred = ?, 
                                                timestamp = ? 
                                              WHERE task_id = ? AND file_path = ?''',
                                            (bytes_transferred, 
                                             datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                             self.task_id, file_path))
                            conn.commit()
                            conn.close()
                    
                    progress_text = f"{bytes_transferred}/{total_bytes}"
                    self._emit_progress_throttled(
                        file_path, "progress", progress_text, self.task_id
                    )
            
            with sqlite_write_lock():
                conn = connect_db()
                cursor = conn.cursor()
                cursor.execute(
                    """UPDATE transfer_progress SET
                            bytes_transferred = ?,
                            total_bytes = ?,
                            status = 'completed',
                            timestamp = ?
                          WHERE task_id = ? AND file_path = ?""",
                    (
                        bytes_transferred,
                        total_bytes,
                        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        self.task_id,
                        file_path,
                    ),
                )
                conn.commit()
                conn.close()

            # 手动复制修改时间，保持文件的时间戳（仅本地路径需要）
            if not is_ftp:
                source_stat = os.stat(file_path)
                os.utime(dest_file_path, (source_stat.st_atime, source_stat.st_mtime))
            
            return True, "传送成功"
        except Exception as e:
            # 保存当前进度
            try:
                with sqlite_write_lock():
                    conn = connect_db()
                    cursor = conn.cursor()
                    cursor.execute(
                        """UPDATE transfer_progress SET
                                status = 'error',
                                timestamp = ?
                              WHERE task_id = ? AND file_path = ?""",
                        (
                            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            self.task_id,
                            file_path,
                        ),
                    )
                    conn.commit()
                    conn.close()
            except Exception as save_e:
                self.log_signal.emit(f"保存传输进度出错: {save_e}")
            
            return False, f"传送失败: {str(e)}"

class SchedulerBridge(QObject):
    """调度器桥接类，用于在不同线程间传递信号"""
    run_task_signal = pyqtSignal(int)

# --- 批量编辑对话框类 ---
class BatchEditDialog(QDialog):
    """批量编辑对话框类，用于批量编辑任务属性"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("批量编辑任务")
        self.resize(500, 400)
        self.setMinimumSize(400, 300)
        
        # 保存要修改的属性和值
        self.modified_properties = {}
        
        # 初始化UI
        self.init_ui()
    
    def init_ui(self):
        """初始化批量编辑对话框UI"""
        main_layout = QVBoxLayout(self)
        
        # 创建滚动区域，支持大量属性
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_widget = QWidget()
        scroll_layout = QVBoxLayout(scroll_widget)
        
        # 批量编辑选项
        self.properties = {
            'file_filter': {
                'name': '文件筛选',
                'widget': QLineEdit(),
                'enabled': False,
                'checkbox': QCheckBox("文件筛选")
            },
            'date_filter_days': {
                'name': '日期筛选(天)',
                'widget': QSpinBox(),
                'enabled': False,
                'checkbox': QCheckBox("日期筛选(天)")
            },
            'schedule_interval': {
                'name': '定时(分钟)',
                'widget': QSpinBox(),
                'enabled': False,
                'checkbox': QCheckBox("定时(分钟)")
            },
            'cron_expression': {
                'name': 'cron表达式',
                'widget': QLineEdit(),
                'enabled': False,
                'checkbox': QCheckBox("cron表达式")
            },
            'duplicate_handling': {
                'name': '重复文件处理',
                'widget': QComboBox(),
                'enabled': False,
                'checkbox': QCheckBox("重复文件处理")
            },
            'is_enabled': {
                'name': '启用/禁用',
                'widget': QComboBox(),
                'enabled': False,
                'checkbox': QCheckBox("启用/禁用")
            }
        }
        
        # 设置重复文件处理选项
        self.properties['duplicate_handling']['widget'].addItems(['跳过', '覆盖', '重命名'])
        self.properties['duplicate_handling']['widget'].setCurrentIndex(0)
        
        # 设置启用/禁用选项
        self.properties['is_enabled']['widget'].addItems(['启用', '禁用'])
        self.properties['is_enabled']['widget'].setCurrentIndex(0)
        
        # 设置日期筛选(天)的范围
        self.properties['date_filter_days']['widget'].setRange(-1, 3650)
        self.properties['date_filter_days']['widget'].setSpecialValueText("无限制")
        self.properties['date_filter_days']['widget'].setValue(-1)
        
        # 设置定时(分钟)的范围
        self.properties['schedule_interval']['widget'].setRange(-1, 1440)
        self.properties['schedule_interval']['widget'].setSpecialValueText("无限制")
        self.properties['schedule_interval']['widget'].setValue(-1)
        
        # 添加属性选项到布局
        for prop_key, prop_info in self.properties.items():
            # 创建水平布局
            h_layout = QHBoxLayout()
            
            # 添加复选框
            prop_info['checkbox'].toggled.connect(lambda checked, key=prop_key: self.toggle_property(key, checked))
            h_layout.addWidget(prop_info['checkbox'])
            
            # 添加属性名称
            h_layout.addWidget(QLabel(f"{prop_info['name']}:"))
            
            # 添加属性控件
            prop_info['widget'].setEnabled(False)
            h_layout.addWidget(prop_info['widget'])
            
            # 添加到滚动布局
            scroll_layout.addLayout(h_layout)
        
        # 设置滚动区域
        scroll_area.setWidget(scroll_widget)
        main_layout.addWidget(scroll_area)
        
        # 添加按钮
        button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        main_layout.addWidget(button_box)
    
    def toggle_property(self, prop_key, checked):
        """切换属性的启用状态"""
        self.properties[prop_key]['enabled'] = checked
        self.properties[prop_key]['widget'].setEnabled(checked)
    
    def accept(self):
        """验证并接受批量编辑"""
        # 收集要修改的属性
        self.modified_properties = {}
        
        for prop_key, prop_info in self.properties.items():
            if prop_info['enabled']:
                widget = prop_info['widget']
                if isinstance(widget, QLineEdit):
                    self.modified_properties[prop_key] = widget.text()
                elif isinstance(widget, QSpinBox):
                    self.modified_properties[prop_key] = widget.value()
                elif isinstance(widget, QComboBox):
                    current_text = widget.currentText()
                    # 特殊处理重复文件处理和启用/禁用
                    if prop_key == 'duplicate_handling':
                        # 中文到英文的映射
                        duplicate_map = {
                            '跳过': 'skip',
                            '覆盖': 'overwrite',
                            '重命名': 'rename'
                        }
                        self.modified_properties[prop_key] = duplicate_map.get(current_text, 'skip')
                    elif prop_key == 'is_enabled':
                        self.modified_properties[prop_key] = 1 if current_text == '启用' else 0
                    else:
                        self.modified_properties[prop_key] = current_text
        
        # 如果没有选择任何属性，提示用户
        if not self.modified_properties:
            QMessageBox.warning(self, "警告", "请至少选择一个要修改的属性。")
            return
        
        # 调用父类的accept方法
        super().accept()
    
    def get_modified_properties(self):
        """获取要修改的属性和值"""
        return self.modified_properties

# --- 任务对话框类 ---
class TaskDialog(QDialog):
    """任务对话框类，用于创建和编辑任务"""
    def __init__(self, parent=None, task_data=None):
        super().__init__(parent)
        self.parent = parent
        self.task_data = task_data or {}
        self.setWindowTitle("编辑任务" if task_data else "添加任务")
        # 移除固定大小，允许窗口大小调节
        self.resize(600, 500)
        # 设置最小大小
        self.setMinimumSize(500, 400)
        
        # 创建表单布局
        self.form_layout = QFormLayout()
        
        # 创建控件
        self.task_name_edit = QLineEdit(self.task_data.get('task_name', ''))
        
        self.source_path_edit = QLineEdit(self.task_data.get('source_path', ''))
        self.source_browse_btn = QPushButton("浏览")
        self.source_browse_btn.clicked.connect(self.browse_source_path)
        
        self.dest_path_edit = QLineEdit(self.task_data.get('destination_path', ''))
        self.dest_browse_btn = QPushButton("浏览")
        self.dest_browse_btn.clicked.connect(self.browse_dest_path)
        
        self.file_filter_edit = QLineEdit(self.task_data.get('file_filter', ''))
        # 未填写时提供示例用法（多个用分号分隔）
        try:
            self.file_filter_edit.setPlaceholderText("例如: *.xps;*.pdf;*.txt  （多个格式用分号;分隔）")
        except Exception:
            pass
        
        self.date_filter_days_spin = QSpinBox()
        self.date_filter_days_spin.setMinimum(-1)
        self.date_filter_days_spin.setValue(self.task_data.get('date_filter_days', -1))
        
        # 使用日期选择器控件，提供更好的用户体验和输入验证
        self.start_date_edit = QDateEdit()
        self.start_date_edit.setCalendarPopup(True)
        self.start_date_edit.setDisplayFormat("yyyy-MM-dd")
        # 设置默认值为今天
        self.start_date_edit.setDate(QDate.currentDate())
        
        self.end_date_edit = QDateEdit()
        self.end_date_edit.setCalendarPopup(True)
        self.end_date_edit.setDisplayFormat("yyyy-MM-dd")
        # 设置默认值为今天
        self.end_date_edit.setDate(QDate.currentDate())
        
        # 如果有任务数据，设置为任务数据中的日期
        if self.task_data:
            if self.task_data.get('start_date'):
                try:
                    # 处理可能包含时间的日期字符串
                    date_str = self.task_data.get('start_date')
                    if ' ' in date_str:
                        date_str = date_str.split(' ')[0]
                    qdate = QDate.fromString(date_str, "yyyy-MM-dd")
                    if qdate.isValid():
                        self.start_date_edit.setDate(qdate)
                except Exception:
                    pass
            
            if self.task_data.get('end_date'):
                try:
                    # 处理可能包含时间的日期字符串
                    date_str = self.task_data.get('end_date')
                    if ' ' in date_str:
                        date_str = date_str.split(' ')[0]
                    qdate = QDate.fromString(date_str, "yyyy-MM-dd")
                    if qdate.isValid():
                        self.end_date_edit.setDate(qdate)
                except Exception:
                    pass
        
        # 定时任务设置
        # 定时类型选择
        self.schedule_type_combo = QComboBox()
        # 对齐参考：不定时 / 按分钟 / 按小时 / 按天 / 按周 / 按月 / 按cron表达式
        self.schedule_type_combo.addItems(['不定时', '按分钟', '按小时', '按天', '按周', '按月', '按cron表达式'])
        
        # 间隔设置（分钟）
        self.schedule_interval_spin = QSpinBox()
        self.schedule_interval_spin.setMinimum(-1)
        self.schedule_interval_spin.setValue(self.task_data.get('schedule_interval', -1))
        
        # 高级定时设置组
        self.advanced_schedule_group = QGroupBox("高级定时设置")
        advanced_schedule_layout = QVBoxLayout(self.advanced_schedule_group)
        
        # 按天：可定制多个时段（+ 添加时段）
        self.daily_schedule_group = QGroupBox("按天执行设置")
        daily_v = QVBoxLayout(self.daily_schedule_group)
        self.daily_slots_layout = QVBoxLayout()
        daily_v.addLayout(self.daily_slots_layout)
        daily_btns = QHBoxLayout()
        self.daily_add_btn = QPushButton("+")
        self.daily_remove_btn = QPushButton("-")
        self.daily_add_btn.setFixedWidth(40)
        self.daily_remove_btn.setFixedWidth(40)
        daily_btns.addWidget(self.daily_add_btn)
        daily_btns.addWidget(self.daily_remove_btn)
        daily_btns.addStretch()
        daily_v.addLayout(daily_btns)
        advanced_schedule_layout.addWidget(self.daily_schedule_group)
        self.daily_time_list = []
        self._add_daily_time_slot(self.daily_slots_layout)
        self.daily_add_btn.clicked.connect(lambda: self._add_daily_time_slot(self.daily_slots_layout))
        self.daily_remove_btn.clicked.connect(lambda: self._remove_daily_time_slot(self.daily_slots_layout))
        
        # 按周：可定制多个时段（+ 添加时段）
        self.weekly_schedule_group = QGroupBox("按周执行设置")
        weekly_v = QVBoxLayout(self.weekly_schedule_group)
        self.weekly_slots_layout = QVBoxLayout()
        weekly_v.addLayout(self.weekly_slots_layout)
        weekly_btns = QHBoxLayout()
        self.weekly_add_btn = QPushButton("+")
        self.weekly_remove_btn = QPushButton("-")
        self.weekly_add_btn.setFixedWidth(40)
        self.weekly_remove_btn.setFixedWidth(40)
        weekly_btns.addWidget(self.weekly_add_btn)
        weekly_btns.addWidget(self.weekly_remove_btn)
        weekly_btns.addStretch()
        weekly_v.addLayout(weekly_btns)
        advanced_schedule_layout.addWidget(self.weekly_schedule_group)
        self.weekly_time_list = []
        self._add_weekly_time_slot(self.weekly_slots_layout)
        self.weekly_add_btn.clicked.connect(lambda: self._add_weekly_time_slot(self.weekly_slots_layout))
        self.weekly_remove_btn.clicked.connect(lambda: self._remove_weekly_time_slot(self.weekly_slots_layout))

        # 按月：可定制多个时段（+ 添加时段）
        self.monthly_schedule_group = QGroupBox("按月执行设置")
        monthly_v = QVBoxLayout(self.monthly_schedule_group)
        self.monthly_slots_layout = QVBoxLayout()
        monthly_v.addLayout(self.monthly_slots_layout)
        monthly_btns = QHBoxLayout()
        self.monthly_add_btn = QPushButton("+")
        self.monthly_remove_btn = QPushButton("-")
        self.monthly_add_btn.setFixedWidth(40)
        self.monthly_remove_btn.setFixedWidth(40)
        monthly_btns.addWidget(self.monthly_add_btn)
        monthly_btns.addWidget(self.monthly_remove_btn)
        monthly_btns.addStretch()
        monthly_v.addLayout(monthly_btns)
        advanced_schedule_layout.addWidget(self.monthly_schedule_group)
        self.month_time_list = []
        self._add_monthly_time_slot(self.monthly_slots_layout)
        self.monthly_add_btn.clicked.connect(lambda: self._add_monthly_time_slot(self.monthly_slots_layout))
        self.monthly_remove_btn.clicked.connect(lambda: self._remove_monthly_time_slot(self.monthly_slots_layout))
        
        # Cron表达式输入（高级用户）
        self.cron_layout = QHBoxLayout()
        self.cron_layout.addWidget(QLabel("Cron表达式:"))
        self.cron_expression_edit = QLineEdit(self.task_data.get('cron_expression', ''))
        self.cron_layout.addWidget(self.cron_expression_edit)
        advanced_schedule_layout.addLayout(self.cron_layout)
        
        # 重复处理方式：中文显示，英文保存
        self.repeat_handling_combo = QComboBox()
        # 中文选项
        self.repeat_handling_combo.addItems(['日期大小一致跳过', '日期大小不一致覆盖', '文件内容一致跳过，不一致覆盖'])
        # 英文到中文的映射
        repeat_handling_map = {
            'skip_by_size_date': '日期大小一致跳过',
            'overwrite_by_size_date': '日期大小不一致覆盖',
            'skip_by_content': '文件内容一致跳过，不一致覆盖'
        }
        # 设置当前选择
        current_value = self.task_data.get('repeat_handling', 'skip_by_size_date')
        self.repeat_handling_combo.setCurrentText(repeat_handling_map.get(current_value, '日期大小一致跳过'))
        # 保存映射关系
        self.repeat_handling_map = repeat_handling_map
        # 反向映射：中文到英文
        self.repeat_handling_reverse_map = {v: k for k, v in repeat_handling_map.items()}
        
        # 添加控件到布局
        self.form_layout.addRow("任务名称:", self.task_name_edit)
        
        source_layout = QHBoxLayout()
        source_layout.addWidget(self.source_path_edit)
        source_layout.addWidget(self.source_browse_btn)
        self.form_layout.addRow("源路径:", source_layout)
        
        dest_layout = QHBoxLayout()
        dest_layout.addWidget(self.dest_path_edit)
        dest_layout.addWidget(self.dest_browse_btn)
        self.form_layout.addRow("目标路径:", dest_layout)
        
        self.form_layout.addRow("文件过滤:", self.file_filter_edit)
        self.form_layout.addRow("日期过滤天数:", self.date_filter_days_spin)
        self.form_layout.addRow("开始日期:", self.start_date_edit)
        self.form_layout.addRow("结束日期:", self.end_date_edit)
        
        # 添加定时类型选择
        self.form_layout.addRow("定时类型:", self.schedule_type_combo)
        
        # 添加间隔设置
        self.interval_layout = QHBoxLayout()
        self.interval_layout.addWidget(QLabel("执行间隔(分钟):"))
        self.interval_layout.addWidget(self.schedule_interval_spin)
        self.form_layout.addRow(self.interval_layout)
        
        # 添加高级定时设置组
        self.form_layout.addRow(self.advanced_schedule_group)
        
        # 添加重复处理方式
        self.form_layout.addRow("重复处理:", self.repeat_handling_combo)

        # 复制模式：中文显示，英文保存
        self.copy_mode_combo = QComboBox()
        self.copy_mode_combo.addItems(["保持目录结构", "扁平化复制"])
        copy_mode_map = {
            "keep_structure": "保持目录结构",
            "flat": "扁平化复制",
        }
        current_copy_mode = (self.task_data.get("copy_mode", "keep_structure") or "keep_structure").strip()
        self.copy_mode_combo.setCurrentText(copy_mode_map.get(current_copy_mode, "保持目录结构"))
        self.copy_mode_map = copy_mode_map
        self.copy_mode_reverse_map = {v: k for k, v in copy_mode_map.items()}
        self.form_layout.addRow("复制模式:", self.copy_mode_combo)

        # 可选功能（按任务开关，默认关闭）
        self.delete_source_checkbox = QCheckBox("传输完成后删除源文件")
        self.delete_source_checkbox.setChecked(int(self.task_data.get("delete_source_after_transfer", 0) or 0) == 1)
        self.realtime_monitor_checkbox = QCheckBox("启用实时文件监控（检测到新文件立即传送）")
        self.realtime_monitor_checkbox.setChecked(int(self.task_data.get("enable_realtime_monitor", 0) or 0) == 1)
        self.missing_fill_checkbox = QCheckBox("启用目标路径缺失补充（目标少文件时自动补充）")
        self.missing_fill_checkbox.setChecked(int(self.task_data.get("enable_missing_fill", 0) or 0) == 1)
        self.form_layout.addRow("", self.delete_source_checkbox)
        self.form_layout.addRow("", self.realtime_monitor_checkbox)
        self.form_layout.addRow("", self.missing_fill_checkbox)
        
        # 添加按钮
        button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        
        # 主布局
        main_layout = QVBoxLayout()
        main_layout.addLayout(self.form_layout)
        main_layout.addWidget(button_box)
        
        self.setLayout(main_layout)
        
        # 连接信号
        self.schedule_type_combo.currentIndexChanged.connect(self._update_schedule_visibility)
        
        # 初始化可见性
        self._update_schedule_visibility()
        
        # 根据现有数据设置定时类型
        self._init_schedule_type()
    
    def _init_schedule_type(self):
        """根据现有数据设置定时类型"""
        # 检查是否有cron表达式
        cron_expr = self.task_data.get('cron_expression', '')
        interval = self.task_data.get('schedule_interval', -1)
        
        if cron_expr:
            # 尽量把程序生成的 cron 反推回「按天/按周/按月」，否则保持按cron表达式
            expr0 = cron_expr.split(';')[0].strip()
            parts = expr0.split()
            if len(parts) == 5:
                minute, hour, dom, month, dow = parts
                if dom != '*' and month == '*' and dow == '*':
                    self.schedule_type_combo.setCurrentText('按月')
                    try:
                        self.month_day_spin.setValue(int(dom))
                        self.month_hour_spin.setValue(int(hour.split(',')[0]))
                        self.month_minute_spin.setValue(int(minute.split(',')[0]))
                    except Exception:
                        pass
                elif dom == '*' and month == '*' and dow == '*':
                    self.schedule_type_combo.setCurrentText('按天')
                    try:
                        self.hour_spin.setValue(int(hour.split(',')[0]))
                        self.minute_spin.setValue(int(minute.split(',')[0]))
                    except Exception:
                        pass
                elif dow != '*':
                    self.schedule_type_combo.setCurrentText('按周')
                    try:
                        # 1=周一...7=周日（与 get_task_data 一致）
                        wd = int(dow.split(',')[0]) - 1
                        if 0 <= wd <= 6:
                            self.week_combo.setCurrentIndex(wd)
                        self.week_hour_spin.setValue(int(hour.split(',')[0]))
                        self.week_minute_spin.setValue(int(minute.split(',')[0]))
                    except Exception:
                        pass
                else:
                    self.schedule_type_combo.setCurrentText('按cron表达式')
                    self.cron_expression_edit.setText(cron_expr)
            else:
                self.schedule_type_combo.setCurrentText('按cron表达式')
                self.cron_expression_edit.setText(cron_expr)
        elif interval > 0:
            self.schedule_type_combo.setCurrentText('按分钟')
        else:
            self.schedule_type_combo.setCurrentText('不定时')
    
    def _add_daily_time_slot(self, parent_layout):
        """添加一个每天执行的时段"""
        time_slot_layout = QHBoxLayout()
        time_slot_layout.addWidget(QLabel("时间:"))
        
        hour_spin = QSpinBox()
        hour_spin.setRange(0, 23)
        hour_spin.setValue(14)  # 默认14点
        time_slot_layout.addWidget(hour_spin)
        
        time_slot_layout.addWidget(QLabel(":"))
        
        minute_spin = QSpinBox()
        minute_spin.setRange(0, 59)
        minute_spin.setValue(19)  # 默认19分
        time_slot_layout.addWidget(minute_spin)
        
        parent_layout.addLayout(time_slot_layout)
        
        # 保存到列表中
        self.daily_time_list.append((hour_spin, minute_spin))
    
    def _remove_daily_time_slot(self, parent_layout):
        """删除最后一个每天执行的时段"""
        if len(self.daily_time_list) > 1:  # 至少保留一个
            # 从列表中移除最后一个
            hour_spin, minute_spin = self.daily_time_list.pop()
            
            # 从布局中移除控件
            hour_spin.deleteLater()
            minute_spin.deleteLater()
    
    def _add_weekly_time_slot(self, parent_layout):
        """添加一个每周执行的时段"""
        time_slot_layout = QHBoxLayout()
        
        # 星期选择
        week_combo = QComboBox()
        week_combo.addItems(['周一', '周二', '周三', '周四', '周五', '周六', '周日'])
        time_slot_layout.addWidget(week_combo)
        
        time_slot_layout.addWidget(QLabel("时间:"))
        
        hour_spin = QSpinBox()
        hour_spin.setRange(0, 23)
        hour_spin.setValue(14)  # 默认14点
        time_slot_layout.addWidget(hour_spin)
        
        time_slot_layout.addWidget(QLabel(":"))
        
        minute_spin = QSpinBox()
        minute_spin.setRange(0, 59)
        minute_spin.setValue(19)  # 默认19分
        time_slot_layout.addWidget(minute_spin)
        
        parent_layout.addLayout(time_slot_layout)
        
        # 保存到列表中
        self.weekly_time_list.append((week_combo, hour_spin, minute_spin))

    def _add_monthly_time_slot(self, parent_layout):
        """添加一个每月执行的时段"""
        time_slot_layout = QHBoxLayout()
        time_slot_layout.addWidget(QLabel("每月"))
        day_spin = QSpinBox()
        day_spin.setRange(1, 31)
        day_spin.setValue(1)
        time_slot_layout.addWidget(day_spin)
        time_slot_layout.addWidget(QLabel("号 时间:"))
        hour_spin = QSpinBox()
        hour_spin.setRange(0, 23)
        hour_spin.setValue(14)
        time_slot_layout.addWidget(hour_spin)
        time_slot_layout.addWidget(QLabel(":"))
        minute_spin = QSpinBox()
        minute_spin.setRange(0, 59)
        minute_spin.setValue(19)
        time_slot_layout.addWidget(minute_spin)
        parent_layout.addLayout(time_slot_layout)
        self.month_time_list.append((day_spin, hour_spin, minute_spin))

    def _remove_monthly_time_slot(self, parent_layout):
        """删除最后一个每月执行的时段"""
        if len(self.month_time_list) > 1:
            day_spin, hour_spin, minute_spin = self.month_time_list.pop()
            day_spin.deleteLater()
            hour_spin.deleteLater()
            minute_spin.deleteLater()
    
    def _remove_weekly_time_slot(self, parent_layout):
        """删除最后一个每周执行的时段"""
        if len(self.weekly_time_list) > 1:  # 至少保留一个
            # 从列表中移除最后一个
            week_combo, hour_spin, minute_spin = self.weekly_time_list.pop()
            
            # 从布局中移除控件
            week_combo.deleteLater()
            hour_spin.deleteLater()
            minute_spin.deleteLater()
    
    def _update_schedule_visibility(self):
        """根据选择的定时类型显示/隐藏相应的控件"""
        schedule_type = self.schedule_type_combo.currentText()
        
        # 间隔设置可见性
        show_interval = schedule_type in ['按分钟', '按小时']
        self.interval_layout.itemAt(0).widget().setVisible(show_interval)
        self.schedule_interval_spin.setVisible(show_interval)
        
        # 高级定时设置组可见性
        show_advanced = schedule_type in ['按天', '按周', '按月', '按cron表达式']
        self.advanced_schedule_group.setVisible(show_advanced)
        
        # 高级定时设置内部控件可见性
        if hasattr(self, 'daily_schedule_group'):
            self.daily_schedule_group.setVisible(schedule_type == '按天')
        if hasattr(self, 'weekly_schedule_group'):
            self.weekly_schedule_group.setVisible(schedule_type == '按周')
        if hasattr(self, 'monthly_schedule_group'):
            self.monthly_schedule_group.setVisible(schedule_type == '按月')
        
        # Cron表达式设置
        if hasattr(self, 'cron_layout'):
            show_cron = schedule_type == '按cron表达式'
            for i in range(self.cron_layout.count()):
                widget = self.cron_layout.itemAt(i).widget()
                if widget:
                    widget.setVisible(show_cron)
    
    def browse_source_path(self):
        """浏览源路径"""
        path = QFileDialog.getExistingDirectory(self, "选择源目录")
        if path:
            self.source_path_edit.setText(path)
    
    def browse_dest_path(self):
        """浏览目标路径"""
        path = QFileDialog.getExistingDirectory(self, "选择目标目录")
        if path:
            self.dest_path_edit.setText(path)
    
    def accept(self):
        """表单验证并接受"""
        # 任务名称不能为空
        task_name = self.task_name_edit.text().strip()
        if not task_name:
            QMessageBox.warning(self, "验证失败", "任务名称不能为空")
            self.task_name_edit.setFocus()
            return
        
        # 源路径不能为空
        source_path = self.source_path_edit.text().strip()
        if not source_path:
            QMessageBox.warning(self, "验证失败", "源路径不能为空")
            self.source_path_edit.setFocus()
            return
        
        # 源路径必须存在
        if not os.path.exists(source_path):
            QMessageBox.warning(self, "验证失败", f"源路径 '{source_path}' 不存在")
            self.source_path_edit.setFocus()
            return
        
        # 目标路径不能为空
        dest_path = self.dest_path_edit.text().strip()
        if not dest_path:
            QMessageBox.warning(self, "验证失败", "目标路径不能为空")
            self.dest_path_edit.setFocus()
            return
        
        # 检查是否为FTP路径
        is_ftp = dest_path.lower().startswith('ftp:') or dest_path.lower().startswith('ftps:')
        if not is_ftp:
            # 本地路径验证：必须存在
            if not os.path.exists(dest_path):
                reply = QMessageBox.question(self, "目标路径不存在", 
                                            f"目标路径 '{dest_path}' 不存在，是否创建？",
                                            QMessageBox.Yes | QMessageBox.No)
                if reply == QMessageBox.Yes:
                    try:
                        os.makedirs(dest_path, exist_ok=True)
                    except Exception as e:
                        QMessageBox.warning(self, "创建失败", f"无法创建目标路径: {e}")
                        self.dest_path_edit.setFocus()
                        return
                else:
                    self.dest_path_edit.setFocus()
                    return
        
        # 开始日期不能晚于结束日期
        start_date = self.start_date_edit.date()
        end_date = self.end_date_edit.date()
        if start_date > end_date:
            QMessageBox.warning(self, "验证失败", "开始日期不能晚于结束日期")
            self.start_date_edit.setFocus()
            return
        
        # 调度间隔验证：如果是正数，必须大于0
        schedule_interval = self.schedule_interval_spin.value()
        if schedule_interval > 0:
            if schedule_interval < 1:
                QMessageBox.warning(self, "验证失败", "调度间隔必须大于0")
                self.schedule_interval_spin.setFocus()
                return
        
        # 日期过滤天数验证：如果是正数，必须大于0
        date_filter_days = self.date_filter_days_spin.value()
        if date_filter_days > 0:
            if date_filter_days < 1:
                QMessageBox.warning(self, "验证失败", "日期过滤天数必须大于0")
                self.date_filter_days_spin.setFocus()
                return
        
        # 所有验证通过，调用父类的accept方法
        super().accept()
    
    def get_task_data(self):
        """获取任务数据"""
        schedule_type = self.schedule_type_combo.currentText()
        schedule_interval = -1
        cron_expression = ''
        
        if schedule_type == '不定时':
            schedule_interval = -1
            cron_expression = ''
        elif schedule_type == '按分钟':
            schedule_interval = self.schedule_interval_spin.value()
            cron_expression = ''
        elif schedule_type == '按小时':
            # 按小时转换为分钟
            schedule_interval = self.schedule_interval_spin.value() * 60
            cron_expression = ''
        elif schedule_type == '按天':
            # 每天固定时间执行 - 支持多个时段
            minutes = []
            hours = []
            
            # 收集所有每天时段
            for hour_spin, minute_spin in getattr(self, 'daily_time_list', []):
                hour = hour_spin.value()
                minute = minute_spin.value()
                minutes.append(minute)
                hours.append(hour)
            
            # 如果有自定义时段，使用它们
            if minutes and hours:
                # 生成cron表达式，支持多个时段
                minute_str = ','.join(map(str, minutes))
                hour_str = ','.join(map(str, hours))
                cron_expression = f"{minute_str} {hour_str} * * *"
            else:
                # 兼容旧的单一时段设置
                hour = self.hour_spin.value()
                minute = self.minute_spin.value()
                cron_expression = f"{minute} {hour} * * *"
            schedule_interval = -1
        elif schedule_type == '按周':
            # 每周固定时间执行 - 支持多个时段
            cron_parts = []
            
            # 收集所有周时段
            for week_combo, hour_spin, minute_spin in getattr(self, 'weekly_time_list', []):
                week_day = week_combo.currentIndex() + 1  # 1=周一, 7=周日
                hour = hour_spin.value()
                minute = minute_spin.value()
                cron_parts.append(f"{minute} {hour} * * {week_day}")
            
            # 如果有自定义周时段，使用它们
            if cron_parts:
                # 生成多个cron表达式，用分号分隔
                cron_expression = ';'.join(cron_parts)
            else:
                # 兼容旧的单一设置
                week_day = self.week_combo.currentIndex() + 1  # 1=周一, 7=周日
                hour = self.week_hour_spin.value()
                minute = self.week_minute_spin.value()
                cron_expression = f"{minute} {hour} * * {week_day}"
            schedule_interval = -1
        elif schedule_type == '按月':
            # 每月固定日期时间执行 - 支持多个时段
            cron_parts = []
            for day_spin, hour_spin, minute_spin in getattr(self, 'month_time_list', []):
                day = day_spin.value()
                hour = hour_spin.value()
                minute = minute_spin.value()
                cron_parts.append(f"{minute} {hour} {day} * *")
            cron_expression = ';'.join(cron_parts) if cron_parts else ''
            schedule_interval = -1
        elif schedule_type == '按cron表达式':
            cron_expression = self.cron_expression_edit.text()
            schedule_interval = -1
        
        return {
            'task_name': self.task_name_edit.text(),
            'source_path': self.source_path_edit.text(),
            'destination_path': self.dest_path_edit.text(),
            'file_filter': self.file_filter_edit.text(),
            'date_filter_days': self.date_filter_days_spin.value(),
            'start_date': self.start_date_edit.date().toString("yyyy-MM-dd"),
            'end_date': self.end_date_edit.date().toString("yyyy-MM-dd"),
            'schedule_interval': schedule_interval,
            'cron_expression': cron_expression,
            'is_enabled': 1,
            'repeat_handling': self.repeat_handling_reverse_map.get(self.repeat_handling_combo.currentText(), 'skip_by_size_date'),
            'copy_mode': self.copy_mode_reverse_map.get(self.copy_mode_combo.currentText(), "keep_structure"),
            'delete_source_after_transfer': 1 if self.delete_source_checkbox.isChecked() else 0,
            'enable_realtime_monitor': 1 if self.realtime_monitor_checkbox.isChecked() else 0,
            'enable_missing_fill': 1 if self.missing_fill_checkbox.isChecked() else 0,
        }

# --- 帮助文档窗口类 ---
class HelpDocumentationWindow(QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("帮助文档")
        self.setGeometry(150, 150, 1000, 700)
        
        # 创建中心部件和布局
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        layout = QVBoxLayout(central_widget)
        
        # 创建标签页控件
        self.tab_widget = QTabWidget()
        layout.addWidget(self.tab_widget)
        
        # 添加各个帮助文档标签页
        self._add_installation_guide_tab()
        self._add_quick_start_guide_tab()
        self._add_user_manual_tab()
        self._add_deployment_guide_tab()
        
        # 创建工具栏
        self._create_toolbar()
    
    def _add_installation_guide_tab(self):
        """添加安装说明标签页"""
        try:
            base_dir = _app_base_dir()
            with open(os.path.join(base_dir, "安装说明.md"), "r", encoding="utf-8") as f:
                content = f.read()
            
            # 创建文本浏览器
            text_browser = QTextBrowser()
            text_browser.setMarkdown(content)
            text_browser.setOpenExternalLinks(True)
            
            # 添加到标签页
            tab = QWidget()
            tab_layout = QVBoxLayout(tab)
            tab_layout.addWidget(text_browser)
            self.tab_widget.addTab(tab, "安装说明")
        except FileNotFoundError:
            self._add_missing_file_tab("安装说明.md")
        except Exception as e:
            self._add_error_tab("安装说明", str(e))
    
    def _add_quick_start_guide_tab(self):
        """添加快速入门指南标签页"""
        try:
            base_dir = _app_base_dir()
            with open(os.path.join(base_dir, "快速入门指南.md"), "r", encoding="utf-8") as f:
                content = f.read()
            
            # 创建文本浏览器
            text_browser = QTextBrowser()
            text_browser.setMarkdown(content)
            text_browser.setOpenExternalLinks(True)
            
            # 添加到标签页
            tab = QWidget()
            tab_layout = QVBoxLayout(tab)
            tab_layout.addWidget(text_browser)
            self.tab_widget.addTab(tab, "快速入门指南")
        except FileNotFoundError:
            self._add_missing_file_tab("快速入门指南.md")
        except Exception as e:
            self._add_error_tab("快速入门指南", str(e))
    
    def _add_user_manual_tab(self):
        """添加用户操作手册标签页"""
        try:
            base_dir = _app_base_dir()
            with open(os.path.join(base_dir, "用户操作手册.md"), "r", encoding="utf-8") as f:
                content = f.read()
            
            # 创建文本浏览器
            text_browser = QTextBrowser()
            text_browser.setMarkdown(content)
            text_browser.setOpenExternalLinks(True)
            
            # 添加到标签页
            tab = QWidget()
            tab_layout = QVBoxLayout(tab)
            tab_layout.addWidget(text_browser)
            self.tab_widget.addTab(tab, "用户操作手册")
        except FileNotFoundError:
            self._add_missing_file_tab("用户操作手册.md")
        except Exception as e:
            self._add_error_tab("用户操作手册", str(e))
    
    def _add_deployment_guide_tab(self):
        """添加跨语言环境部署指南标签页"""
        try:
            base_dir = _app_base_dir()
            with open(os.path.join(base_dir, "跨语言环境部署指南.md"), "r", encoding="utf-8") as f:
                content = f.read()
            
            # 创建文本浏览器
            text_browser = QTextBrowser()
            text_browser.setMarkdown(content)
            text_browser.setOpenExternalLinks(True)
            
            # 添加到标签页
            tab = QWidget()
            tab_layout = QVBoxLayout(tab)
            tab_layout.addWidget(text_browser)
            self.tab_widget.addTab(tab, "跨语言环境部署指南")
        except FileNotFoundError:
            self._add_missing_file_tab("跨语言环境部署指南.md")
        except Exception as e:
            self._add_error_tab("跨语言环境部署指南", str(e))
    
    def _add_missing_file_tab(self, filename):
        """添加文件缺失标签页"""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        label = QLabel(f"<h2>文件未找到</h2><p>无法找到帮助文档文件: {filename}</p>")
        label.setAlignment(Qt.AlignCenter)
        layout.addWidget(label)
        
        self.tab_widget.addTab(tab, "文件缺失")
    
    def _add_error_tab(self, tab_name, error_message):
        """添加错误标签页"""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        
        label = QLabel(f"<h2>加载错误</h2><p>加载 {tab_name} 时发生错误:</p><p>{error_message}</p>")
        label.setAlignment(Qt.AlignCenter)
        label.setWordWrap(True)
        layout.addWidget(label)
        
        self.tab_widget.addTab(tab, "加载错误")
    
    def _create_toolbar(self):
        """创建工具栏"""
        toolbar = self.addToolBar("帮助工具栏")
        
        # 添加刷新动作
        refresh_action = QAction("刷新", self)
        refresh_action.setStatusTip("刷新当前帮助文档")
        refresh_action.triggered.connect(self._refresh_current_tab)
        toolbar.addAction(refresh_action)
        
        # 添加打印动作
        print_action = QAction("打印", self)
        print_action.setStatusTip("打印当前帮助文档")
        print_action.triggered.connect(self._print_current_document)
        toolbar.addAction(print_action)
    
    def _refresh_current_tab(self):
        """刷新当前标签页"""
        current_index = self.tab_widget.currentIndex()
        tab_text = self.tab_widget.tabText(current_index)
        
        # 根据标签页标题重新加载对应内容
        if tab_text == "安装说明":
            self._refresh_specific_tab(current_index, "安装说明.md", "安装说明")
        elif tab_text == "快速入门指南":
            self._refresh_specific_tab(current_index, "快速入门指南.md", "快速入门指南")
        elif tab_text == "用户操作手册":
            self._refresh_specific_tab(current_index, "用户操作手册.md", "用户操作手册")
        elif tab_text == "跨语言环境部署指南":
            self._refresh_specific_tab(current_index, "跨语言环境部署指南.md", "跨语言环境部署指南")
    
    def _refresh_specific_tab(self, tab_index, filename, tab_name):
        """刷新指定标签页"""
        try:
            base_dir = _app_base_dir()
            file_path = filename if os.path.isabs(filename) else os.path.join(base_dir, filename)
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
            
            # 清除原有内容
            tab = self.tab_widget.widget(tab_index)
            # 清除布局中的所有控件
            while tab.layout().count():
                child = tab.layout().takeAt(0)
                if child.widget():
                    child.widget().deleteLater()
            
            # 创建新的文本浏览器
            text_browser = QTextBrowser()
            text_browser.setMarkdown(content)
            text_browser.setOpenExternalLinks(True)
            
            # 添加到标签页
            tab.layout().addWidget(text_browser)
        except FileNotFoundError:
            # 清除布局中的所有控件
            tab = self.tab_widget.widget(tab_index)
            while tab.layout().count():
                child = tab.layout().takeAt(0)
                if child.widget():
                    child.widget().deleteLater()
                    
            label = QLabel(f"<h2>文件未找到</h2><p>无法找到帮助文档文件: {filename}</p>")
            label.setAlignment(Qt.AlignCenter)
            tab.layout().addWidget(label)
        except Exception as e:
            # 清除布局中的所有控件
            tab = self.tab_widget.widget(tab_index)
            while tab.layout().count():
                child = tab.layout().takeAt(0)
                if child.widget():
                    child.widget().deleteLater()
                    
            label = QLabel(f"<h2>加载错误</h2><p>加载 {tab_name} 时发生错误:</p><p>{e}</p>")
            label.setAlignment(Qt.AlignCenter)
            label.setWordWrap(True)
            tab.layout().addWidget(label)
    
    def _print_current_document(self):
        """打印当前文档"""
        # 获取当前标签页的文本浏览器
        current_widget = self.tab_widget.currentWidget()
        if current_widget and current_widget.layout().count() > 0:
            # 获取文本浏览器控件
            text_browser = current_widget.layout().itemAt(0).widget()
            if isinstance(text_browser, QTextBrowser):
                # 创建打印对话框
                printer = QPrinter(QPrinter.HighResolution)
                print_dialog = QPrintDialog(printer, self)
                
                if print_dialog.exec_() == QPrintDialog.Accepted:
                    text_browser.print(printer)

# --- 主应用程序类 ---
class DataTransferApp(QMainWindow):
    def __init__(self):
        super().__init__()
        logger.debug("DataTransferApp.__init__ called.")
        self.setWindowTitle("数据传送软件 (支持多选、cron定时和权限管理)")
        self.setGeometry(100, 100, 1100, 750)  # 调整宽度以适应新增列

        self.conn = None
        self.current_user = None
        self.current_user_role = None  # 新增：存储当前用户角色
        self.current_config_file = None  # 新增：存储当前配置文件路径
        self.task_table = None  # QTableView
        self.task_model = None
        self.task_proxy_model = None
        
        # 管理员自动切换权限相关变量
        self.admin_timeout_timer = None  # 计时器
        self.last_activity_time = datetime.now()  # 上次活动时间
        self.ADMIN_TIMEOUT = 300  # 管理员超时时间（秒）= 5分钟

        # 创建一个列表来跟踪所有正在运行的worker，防止被垃圾回收
        self.running_workers = []
        self._transfer_worker_queue = []
        self._missing_first_seen = {}
        self._missing_timer = None
        # 实时监控：已见文件与待传队列（按任务）
        self._realtime_seen = {}     # task_id -> set(keys)
        self._realtime_pending = {}  # task_id -> list(file_paths)
        self._realtime_timer = None
        # 定时器内全目录扫描成本极高：每次 tick 只处理一个任务（轮转），避免 UI 线程长时间卡死
        self._realtime_rr_index = 0
        self._missing_fill_rr_index = 0

        # 初始化 APScheduler
        logger.debug("setting up apscheduler...")
        self.scheduler_bridge = SchedulerBridge()
        self.scheduler_bridge.run_task_signal.connect(self.run_task_by_id)
        self.scheduler = BackgroundScheduler()
        self.scheduler.start()
        logger.debug("apscheduler started.")

        # 检查是否需要初始化管理员账户
        logger.debug("checking for admin account...")
        self.check_and_create_admin()
        logger.debug("admin check/create completed.")

        # 日志文件开关：默认关闭，按需启用
        try:
            self._apply_data_transfer_app_file_logging()
        except Exception:
            pass

        # 初始化UI
        logger.debug("initializing ui...")
        self.init_ui()
        logger.debug("ui initialized.")
        
        # 默认以普通用户身份启动，不强制登录
        logger.debug("starting as default user...")
        # 初始化UI，默认普通用户权限
        self.setup_task_tab()
        self.setup_log_tab()
        self.load_tasks()
        self.setup_schedulers()

        # 目标缺失补充定时检查（失败可降级）
        self._setup_missing_fill_timer()
        # 实时文件监控（失败可降级）
        self._setup_realtime_monitor_timer()
        
        logger.debug("default user interface initialized.")

        # 系统托盘（稳定优先：不可用则自动降级）
        self._force_quit = False
        self._init_system_tray()

        # 心跳：用于看门狗检测“被结束任务”后的自动拉起
        self._heartbeat_timer = QTimer(self)
        self._heartbeat_timer.timeout.connect(_touch_heartbeat)
        self._heartbeat_timer.start(30000)
        _touch_heartbeat()
        
        # 检查是否需要在开机启动时最小化到后台
        self.check_autostart_minimize()

        # 自启互斥：注册表开机自启 vs Windows 计划任务（避免登录时多开）
        try:
            QTimer.singleShot(2500, lambda: self._reconcile_autostart_exclusive("startup"))
        except Exception:
            pass

        # 日志空间预警：启动后异步检查，避免影响启动速度
        try:
            QTimer.singleShot(1500, self._check_log_space_forecast_and_warn)
        except Exception:
            pass

        # transfer_progress 数据维护（稳定优先：避免长时间运行无限膨胀）
        self._db_maintenance_in_progress = False
        try:
            self._transfer_progress_cleanup_timer = QTimer(self)
            self._transfer_progress_cleanup_timer.setSingleShot(False)
            self._transfer_progress_cleanup_timer.timeout.connect(
                lambda: self._maybe_run_transfer_progress_cleanup(force=False)
            )
            # 先给较长间隔，避免频繁 VACUUM 干扰传输（默认每 24 小时检查一次）
            self._transfer_progress_cleanup_timer.start(int(TRANSFER_PROGRESS_CLEANUP_INTERVAL_HOURS_DEFAULT) * 3600 * 1000)
            # 启动后尽快做一次“清理空闲进度”，加速把数据库拉回可控范围
            QTimer.singleShot(10 * 1000, lambda: self._maybe_run_transfer_progress_cleanup(force=True))
        except Exception:
            pass

    def _log_dir_path(self) -> str:
        """日志目录（与 log 文件所在目录一致）。"""
        try:
            return os.path.dirname(os.path.abspath(sys.argv[0]))
        except Exception:
            return os.getcwd()

    def _check_log_space_forecast_and_warn(self):
        """
        检查日志所在磁盘剩余空间，并基于最近增长速度预估未来一周占用，空间不足则提示维护。
        设计目标：稳定优先——检查失败不影响主传送流程。
        """
        try:
            log_dir = self._log_dir_path()
            # 统计本程序日志文件总占用（含轮转）
            total = 0
            for p in glob.glob(os.path.join(log_dir, "data_transfer_app.log*")):
                try:
                    total += os.path.getsize(p)
                except Exception:
                    pass

            usage = shutil.disk_usage(log_dir)
            free = int(usage.free)

            now = time.time()
            last_ts = float(self._settings_get_str("log_space_last_ts", "0") or "0")
            last_total = int(float(self._settings_get_str("log_space_last_total_bytes", "0") or "0"))
            # 记录本次数据（供下次计算增长速度）
            self._settings_set_str("log_space_last_ts", str(now))
            self._settings_set_str("log_space_last_total_bytes", str(total))

            # 估算未来一周（秒）
            week_sec = 7 * 24 * 3600
            forecast = 0
            if last_ts > 0 and now > last_ts and total >= 0 and last_total >= 0:
                dt = max(1.0, now - last_ts)
                growth = max(0.0, float(total - last_total)) / dt  # bytes/sec
                forecast = int(growth * week_sec)

            # 日志轮转的理论上限（(backup+1)*maxBytes）
            max_bytes = int(self._settings_get_int("log_rotate_max_mb", 20)) * 1024 * 1024
            backups = int(self._settings_get_int("log_rotate_backup_count", 20))
            cap = max(0, (backups + 1) * max_bytes)

            # 预警阈值：未来一周预测 + 轮转上限 + 安全余量（200MB）
            safety = 800 * 1024 * 1024  # 预警安全余量：给后续更强写入/维护操作留足空间
            need = max(forecast, cap) + safety
            if free < need:
                def _fmt_mb(x):
                    return f"{x/1024/1024:.1f}MB"

                QMessageBox.warning(
                    self,
                    "磁盘空间预警",
                    "日志所在磁盘空间可能不足，建议尽快维护：\n\n"
                    f"- 日志目录: {log_dir}\n"
                    f"- 当前剩余: {_fmt_mb(free)}\n"
                    f"- 未来一周预计新增: {_fmt_mb(forecast)}\n"
                    f"- 日志轮转上限: {_fmt_mb(cap)}\n\n"
                    "建议：清理磁盘/调整日志保留/更换更大磁盘，以免长期运行受影响。",
                )
        except Exception:
            pass

    def _maybe_run_transfer_progress_cleanup(self, force: bool = False):
        """
        稳定优先：仅在无运行中的 worker 时执行。
        清理策略：删除 status='completed' 且 timestamp 超过 N 天的 transfer_progress 记录；
        若删除发生则执行 VACUUM 让数据库文件大小真正回落。
        """
        try:
            if getattr(self, "_db_maintenance_in_progress", False):
                return
            if self.running_workers and len(self.running_workers) > 0:
                return

            days = int(
                self._settings_get_int(
                    "transfer_progress_cleanup_completed_days",
                    TRANSFER_PROGRESS_CLEANUP_COMPLETED_DAYS_DEFAULT,
                )
                or TRANSFER_PROGRESS_CLEANUP_COMPLETED_DAYS_DEFAULT
            )
            days = max(1, min(3650, days))

            last_ts = float(self._settings_get_str("transfer_progress_cleanup_last_ts", "0") or "0")
            now_ts = time.time()
            interval_hours = int(
                self._settings_get_int(
                    "transfer_progress_cleanup_interval_hours",
                    TRANSFER_PROGRESS_CLEANUP_INTERVAL_HOURS_DEFAULT,
                )
                or TRANSFER_PROGRESS_CLEANUP_INTERVAL_HOURS_DEFAULT
            )
            interval_hours = max(1, interval_hours)
            if not force and last_ts > 0 and (now_ts - last_ts) < interval_hours * 3600:
                return

            self._db_maintenance_in_progress = True
            cutoff_dt = datetime.now() - timedelta(days=days)
            cutoff_str = cutoff_dt.strftime("%Y-%m-%d %H:%M:%S")

            # 在空闲时执行：避免影响实时传输稳定性
            conn = connect_db(30)
            cur = conn.cursor()
            try:
                cur.execute(
                    "DELETE FROM transfer_progress WHERE status = ? AND timestamp < ?",
                    ("completed", cutoff_str),
                )
                deleted = int(cur.rowcount or 0)
                conn.commit()

                if deleted > 0:
                    cur.execute("VACUUM")
                    conn.commit()
            finally:
                conn.close()

            self._settings_set_str("transfer_progress_cleanup_last_ts", str(time.time()))
            self.log(f"transfer_progress 清理完成：deleted={deleted}，cutoff={cutoff_str}")
        except Exception as e:
            try:
                self.log(f"transfer_progress 清理失败: {e}")
            except Exception:
                pass
        finally:
            self._db_maintenance_in_progress = False

    # ===== 更新检测与手动更新（内网共享 ZIP 整包）=====
    @staticmethod
    def _parse_version_tuple(v: str):
        try:
            parts = [int(x) for x in str(v).strip().split(".") if str(x).strip().isdigit()]
            while len(parts) < 3:
                parts.append(0)
            return tuple(parts[:3])
        except Exception:
            return (0, 0, 0)

    def _read_update_manifest(self, update_dir: str):
        """读取更新源目录下 update.json。返回 dict 或 None。"""
        try:
            update_dir = (update_dir or "").strip()
            if not update_dir:
                return None
            manifest_path = os.path.join(update_dir, "update.json")
            if not os.path.isfile(manifest_path):
                return None
            with open(manifest_path, "r", encoding="utf-8") as f:
                obj = json.load(f)
            return obj if isinstance(obj, dict) else None
        except Exception:
            return None

    def check_for_updates(self, manual: bool = False):
        """手动检查更新：对比版本，提示并可触发更新器。"""
        try:
            update_dir = self._settings_get_str("update_source_path", "").strip()
            if not update_dir:
                if manual:
                    QMessageBox.information(self, "检查更新", "请先在“设置→其他设置”填写更新源共享路径。")
                return
            man = self._read_update_manifest(update_dir)
            if not man:
                if manual:
                    QMessageBox.information(self, "检查更新", f"未找到更新清单：\n{os.path.join(update_dir, 'update.json')}")
                return

            latest = str(man.get("latest_version", "") or "").strip()
            notes = str(man.get("notes", "") or "").strip()
            zip_name = str(man.get("zip", "") or "").strip()  # 可为文件名或相对路径
            sha256_hex = str(man.get("sha256", "") or "").strip().lower()

            if not latest or not zip_name:
                if manual:
                    QMessageBox.warning(self, "检查更新", "update.json 缺少 latest_version 或 zip 字段。")
                return

            cur_v = self._parse_version_tuple(APP_VERSION)
            new_v = self._parse_version_tuple(latest)
            if new_v <= cur_v:
                if manual:
                    QMessageBox.information(self, "检查更新", f"当前已是最新版本：{APP_VERSION}")
                return

            zip_path = zip_name
            if not (zip_path.startswith("\\\\") or os.path.isabs(zip_path)):
                zip_path = os.path.join(update_dir, zip_path)

            msg = f"发现新版本：{latest}\n当前版本：{APP_VERSION}\n\n更新包：{zip_path}"
            if notes:
                msg += f"\n\n更新说明：\n{notes}"
            msg += "\n\n是否立即更新？（将退出软件并更新后自动重启）"

            reply = QMessageBox.question(self, "发现更新", msg, QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if reply != QMessageBox.Yes:
                return

            self._start_updater(zip_path=zip_path, expected_sha256=sha256_hex, target_dir=_app_base_dir())
        except Exception as e:
            if manual:
                QMessageBox.warning(self, "检查更新失败", str(e))

    def _start_updater(self, zip_path: str, expected_sha256: str, target_dir: str):
        """启动独立更新器进程，然后退出主程序。"""
        try:
            updater = os.path.join(_app_base_dir(), "updater.py")
            if not os.path.isfile(updater):
                QMessageBox.critical(self, "更新失败", f"未找到更新器：\n{updater}")
                return

            # 重启命令（用当前解释器/或打包 exe）
            if getattr(sys, "frozen", False):
                restart_cmd = [sys.executable]
            else:
                restart_cmd = [sys.executable, os.path.abspath(__file__)]

            args = [
                sys.executable,
                updater,
                "--zip",
                zip_path,
                "--sha256",
                expected_sha256 or "",
                "--target",
                target_dir,
                "--restart",
                json.dumps(restart_cmd, ensure_ascii=False),
            ]

            try:
                subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                subprocess.Popen(args)

            # 正常退出（让更新器接管替换）
            self._force_quit = True
            QTimer.singleShot(200, lambda: self.close())
        except Exception as e:
            QMessageBox.critical(self, "更新失败", str(e))

    # ===== 管理密钥策略 =====
    # 约束：离线可用、无需登录、严格当前分钟
    @classmethod
    def _management_key_for_minute(cls, dt=None):
        """
        管理密钥格式（精确到分钟）：
        - 若程序目录存在密钥文件：GM + YYYYMMDDHHmm + 8位动态码（HMAC，部署方掌握密钥材料）
        - 若无密钥文件：GM + YYYYMMDDHHmm（仅时间码，兼容旧部署）
        """
        if dt is None:
            dt = datetime.now()
        minute_str = dt.strftime("%Y%m%d%H%M")  # 精确到分钟
        secret = _load_management_secret_bytes()
        if secret:
            code8 = _management_otp8_for_minute(minute_str, secret)
            return f"GM{minute_str}{code8:08d}"
        return f"GM{minute_str}"

    @classmethod
    def _validate_management_key(cls, text):
        """严格校验当前分钟的管理密钥（不做±分钟容错）。"""
        s = (text or "").strip()
        if not s:
            return False
        return s == cls._management_key_for_minute()

    def _issuer_authorization_secret(self) -> bytes:
        """授权签发密钥：仅授权方持有；客户端通过「导入授权」写入 pending 记录，不包含此密钥。"""
        p = os.path.join(_app_base_dir(), "issuer_authorization_master.secret")
        try:
            if os.path.isfile(p):
                with open(p, "rb") as f:
                    data = f.read().strip()
                if data:
                    return data
        except Exception:
            pass
        return b""

    def _store_pending_admin_auth(self, deploy_anchor: str, auth_code: str, minutes_valid=30):
        exp = int(time.time()) + int(minutes_valid) * 60
        self._settings_set_str(SETTINGS_PENDING_AUTH_ANCHOR, (deploy_anchor or "").strip().upper())
        self._settings_set_str(SETTINGS_PENDING_AUTH_CODE, (auth_code or "").strip().upper())
        self._settings_set_str(SETTINGS_PENDING_AUTH_EXPIRY, str(exp))

    def _clear_pending_admin_auth(self):
        self._settings_set_str(SETTINGS_PENDING_AUTH_ANCHOR, "")
        self._settings_set_str(SETTINGS_PENDING_AUTH_CODE, "")
        self._settings_set_str(SETTINGS_PENDING_AUTH_EXPIRY, "0")

    def _pending_admin_auth_active(self):
        code = self._settings_get_str(SETTINGS_PENDING_AUTH_CODE, "").strip().upper()
        anchor = self._settings_get_str(SETTINGS_PENDING_AUTH_ANCHOR, "").strip().upper()
        try:
            exp = int(self._settings_get_str(SETTINGS_PENDING_AUTH_EXPIRY, "0") or "0")
        except Exception:
            exp = 0
        if not code or not anchor or exp <= int(time.time()):
            return False, "", ""
        return True, code, anchor

    def _consume_pending_admin_auth_if_match(self, deploy_anchor: str, auth_code: str) -> bool:
        ok, pc, pa = self._pending_admin_auth_active()
        if not ok:
            return False
        if (deploy_anchor or "").strip().upper() != pa:
            return False
        if (auth_code or "").strip().upper() != pc:
            return False
        self._clear_pending_admin_auth()
        return True

    def _verify_live_authorization_code(self, deploy_anchor: str, auth_code: str) -> bool:
        """若终端存在 issuer secret，可做 HMAC 校验；纯 exe 部署无密钥时返回 False，改密依赖 pending。"""
        sec = self._issuer_authorization_secret()
        if not sec:
            return False
        return _authorization_code_valid_for_anchor(auth_code, deploy_anchor, sec, datetime.now())

    @staticmethod
    def _authorization_code_format_ok(auth_code: str) -> bool:
        c = (auth_code or "").strip().upper()
        if not c or len(c) > 10:
            return False
        return all(ch in _DEPLOY_ANCHOR_ALPHABET for ch in c)
    
    def _get_db_connection(self):
        """获取数据库连接，如果连接已关闭则重新连接"""
        try:
            # 检查连接是否有效
            if self.conn is None or self.conn.total_changes is None:
                self.conn = connect_db()
                self.log("重新建立数据库连接成功")
            return self.conn
        except Exception as e:
            self.log(f"获取数据库连接失败: {e}")
            # 尝试重新连接
            try:
                self.conn = connect_db()
                self.log("重新建立数据库连接成功")
                return self.conn
            except Exception as ex:
                self.log(f"重新连接数据库失败: {ex}")
                QMessageBox.critical(self, "数据库错误", f"无法连接到数据库: {ex}")
                return None

    def show_login_dialog(self):
        """显示登录对话框"""
        dialog = QDialog(self)
        dialog.setWindowTitle("登录")
        dialog.setModal(True)
        dialog.resize(300, 200)
        layout = QFormLayout(dialog)
        
        # 用户名输入
        user_edit = QLineEdit()
        try:
            user_edit.setText(self._settings_get_str(SETTINGS_LAST_LOGIN_USERNAME, ""))
        except Exception:
            pass
        layout.addRow("用户名:", user_edit)
        
        # 密码输入
        pass_edit = QLineEdit()
        pass_edit.setEchoMode(QLineEdit.Password)
        layout.addRow("密码:", pass_edit)
        
        # 登录按钮
        button_layout = QHBoxLayout()
        ok_btn = QPushButton("登录")
        cancel_btn = QPushButton("取消")
        
        button_layout.addWidget(ok_btn)
        button_layout.addWidget(cancel_btn)
        layout.addRow(button_layout)
        
        # 连接信号
        ok_btn.clicked.connect(dialog.accept)
        cancel_btn.clicked.connect(dialog.reject)
        
        # 执行对话框
        if dialog.exec_() == QDialog.Accepted:
            username = user_edit.text().strip()
            password = pass_edit.text()
            
            # 验证登录
            is_valid, role = self.authenticate(username, password)
            if is_valid:
                try:
                    self._settings_set_str(SETTINGS_LAST_LOGIN_USERNAME, username)
                except Exception:
                    pass
                self.current_user = username
                self.current_user_role = role
                # 动态设置任务标签页内容
                self.setup_task_tab()
                # 动态设置日志标签页内容
                self.setup_log_tab()
                # 动态设置设置标签页内容，修复管理员权限显示问题
                self.setup_settings_tab()
                # 加载任务
                self.load_tasks()
                # 设置调度器
                self.setup_schedulers()
                
                # 启动管理员超时计时器（如果是管理员）
                if role == 'admin':
                    self.start_admin_timeout_timer()
                
                self.log(f"用户 '{username}' 登录成功。")
                return True
            else:
                QMessageBox.warning(self, "登录失败", "用户名或密码错误。")
                return False
        return False
    
    def auto_login_as_default_user(self):
        """自动以普通用户身份登录"""
        username = "user"  # 默认普通用户名
        password = ""      # 空密码
        
        # 尝试自动登录
        is_valid, role = self.authenticate(username, password)
        if is_valid:
            # 直接更新用户状态
            self.current_user = username
            self.current_user_role = role
            # 动态设置任务标签页内容
            self.setup_task_tab()
            # 动态设置日志标签页内容
            self.setup_log_tab()
            # 动态设置设置标签页内容，修复管理员权限显示问题
            self.setup_settings_tab()
            # 加载任务
            self.load_tasks()
            # 设置调度器
            self.setup_schedulers()
            self.log(f"系统自动以普通用户 '{username}' 登录。")
        else:
            # 自动登录失败，显示登录对话框
            self.log("自动登录失败，显示登录对话框。")
            self.show_login_dialog()
            
        # 设置定时器，每30秒检查一次未读反馈（仅对管理员）
        # self.feedback_timer = QTimer(self)
        # self.feedback_timer.timeout.connect(self.check_unread_feedback)  # 该方法不存在，已注释
        # self.feedback_timer.start(30000)  # 30秒检查一次
        
        # 设置定时器，每1秒检查一次任务状态并更新暂停/停止按钮状态
        # self.button_status_timer = QTimer(self)
        # self.button_status_timer.timeout.connect(self.update_pause_stop_buttons_state)  # 该方法不存在，已注释
        # self.button_status_timer.start(1000)  # 1秒检查一次
    
    def _perform_user_switch(self, username, role):
        """执行用户切换"""
        self.current_user = username
        self.current_user_role = role
        # 动态设置任务标签页内容
        self.setup_task_tab()
        # 动态设置日志标签页内容
        self.setup_log_tab()
        # 动态设置设置标签页内容，修复管理员权限显示问题
        self.setup_settings_tab()
        # 加载任务
        self.load_tasks()
        # 设置调度器
        self.setup_schedulers()
        
        # 启动管理员超时计时器（如果是管理员）
        if role == 'admin':
            self.start_admin_timeout_timer()
        else:
            self.stop_admin_timeout_timer()
    
    def login_action(self):
        """处理登录按钮点击"""
        username = self.username_edit.text().strip()
        password = self.password_edit.text()
        
        if not username:
            QMessageBox.warning(self, "输入错误", "用户名不能为空。")
            return
            
        is_valid, role = self.authenticate(username, password)
        if is_valid:
            try:
                self._settings_set_str(SETTINGS_LAST_LOGIN_USERNAME, username)
            except Exception:
                pass
            self._perform_user_switch(username, role)
            self.log(f"用户 '{username}' ({role}) 登录成功。")
            # 更新UI显示
            self.current_user_label.setText(f"{username} ({role})")
            self.login_group.setVisible(False)
            self.logout_btn.setVisible(True)
            self.user_info_widget.setVisible(True)
            if hasattr(self, "change_password_quick_btn"):
                self.change_password_quick_btn.setVisible(True)
            
            # 管理员登录时显示登出管理员按钮
            if role == 'admin':
                self.admin_logout_btn.setVisible(True)
        else:
            QMessageBox.warning(self, "登录失败", "用户名或密码错误。")
    
    def logout_action(self):
        """处理登出按钮点击"""
        if self.current_user:
            self.log(f"用户 '{self.current_user}' ({self.current_user_role}) 已登出。")
        # 清除用户会话
        self.current_user = None
        self.current_user_role = None
        # 停止管理员超时计时器
        self.stop_admin_timeout_timer()
        # 更新UI显示
        self.current_user_label.setText("未登录")
        self.login_group.setVisible(True)
        self.logout_btn.setVisible(False)
        self.admin_logout_btn.setVisible(False)
        if hasattr(self, "change_password_quick_btn"):
            self.change_password_quick_btn.setVisible(False)
        self.user_info_widget.setVisible(False)
        # 清空密码输入框
        self.password_edit.clear()
        # 动态更新标签页内容，确保权限正确
        self.setup_task_tab()
        self.setup_log_tab()
        self.setup_settings_tab()
        # 重新加载任务，显示默认任务列表
        self.load_tasks()
        # 重新设置调度器
        self.setup_schedulers()
        self.setup_log_tab()
    
    def start_admin_timeout_timer(self):
        """启动管理员超时计时器"""
        # 停止现有计时器（如果存在）
        self.stop_admin_timeout_timer()
        
        # 创建新的计时器
        self.admin_timeout_timer = QTimer(self)
        # 每秒检查一次
        self.admin_timeout_timer.timeout.connect(self.check_admin_timeout)
        self.admin_timeout_timer.start(1000)
        
        # 初始化上次活动时间
        self.last_activity_time = datetime.now()
        
        logger.debug("管理员超时计时器已启动")
    
    def stop_admin_timeout_timer(self):
        """停止管理员超时计时器"""
        if self.admin_timeout_timer:
            self.admin_timeout_timer.stop()
            self.admin_timeout_timer.deleteLater()
            self.admin_timeout_timer = None
            logger.debug("管理员超时计时器已停止")
    
    def check_admin_timeout(self):
        """检查管理员是否超时"""
        if self.current_user_role != 'admin':
            # 如果当前用户不是管理员，停止计时器
            self.stop_admin_timeout_timer()
            return
        
        # 计算时间差
        time_diff = (datetime.now() - self.last_activity_time).total_seconds()
        
        if time_diff >= self.ADMIN_TIMEOUT:
            # 管理员超时，切换到普通用户
            logger.info(f"管理员 '{self.current_user}' 超时 {self.ADMIN_TIMEOUT} 秒，自动切换到普通用户")
            self.switch_to_normal_user()
    
    def switch_to_normal_user(self):
        """切换到普通用户"""
        # 保存当前管理员用户信息，以便日志记录
        admin_user = self.current_user
        
        # 切换到普通用户
        self.current_user = None
        self.current_user_role = None
        
        # 停止管理员超时计时器
        self.stop_admin_timeout_timer()
        
        # 更新UI显示
        self.current_user_label.setText("未登录")
        self.login_group.setVisible(True)
        self.logout_btn.setVisible(False)
        self.user_info_widget.setVisible(False)
        # 清空密码输入框
        self.password_edit.clear()
        # 动态更新标签页内容，确保权限正确
        self.setup_task_tab()
        self.setup_log_tab()
        self.setup_settings_tab()
        # 重新加载任务，显示默认任务列表
        self.load_tasks()
        # 重新设置调度器
        self.setup_schedulers()
        
        # 记录日志
        self.log(f"管理员 '{admin_user}' 超时，自动切换到普通用户")
    
    def update_last_activity_time(self):
        """更新上次活动时间"""
        self.last_activity_time = datetime.now()
        logger.debug(f"上次活动时间已更新: {self.last_activity_time}")
    
    def eventFilter(self, obj, event):
        """事件过滤器，用于检测用户活动"""
        # 检测鼠标和键盘事件
        if event.type() in [QEvent.MouseMove, QEvent.MouseButtonPress, QEvent.MouseButtonRelease, 
                           QEvent.KeyPress, QEvent.KeyRelease, QEvent.Wheel]:
            # 如果当前是管理员，更新上次活动时间
            if self.current_user_role == 'admin':
                self.update_last_activity_time()
        return super().eventFilter(obj, event)
    
    def change_password(self):
        """修改用户密码"""
        if not self.current_user:
            QMessageBox.warning(self, "权限不足", "请先登录。")
            return
            
        old_pass = self.old_pass_edit.text()
        new_pass = self.new_pass_edit.text()
        confirm_pass = self.confirm_pass_edit.text()

        if not old_pass or not new_pass or not confirm_pass:
            QMessageBox.warning(self, "输入错误", "所有密码字段都必须填写。")
            return

        if new_pass != confirm_pass:
            QMessageBox.warning(self, "输入错误", "新密码和确认密码不一致。")
            return

        is_valid, _ = self.authenticate(self.current_user, old_pass)
        if not is_valid:
            QMessageBox.critical(self, "错误", "旧密码不正确。")
            return

        try:
            conn = connect_db()
            hashed_new_pass = hashlib.sha256(new_pass.encode()).hexdigest()
            cursor = conn.cursor()
            cursor.execute("UPDATE users SET password_hash = ? WHERE username = ?",
                           (hashed_new_pass, self.current_user))
            conn.commit()
            QMessageBox.information(self, "成功", "密码修改成功。")
            self.old_pass_edit.clear()
            self.new_pass_edit.clear()
            self.confirm_pass_edit.clear()
        except Exception as e:
            logger.error(f"修改密码时出错: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"修改密码时出错: {e}")
    
    def _apply_data_transfer_app_file_logging(self):
        """按设置动态启用/禁用 data_transfer_app.log 文件写入。"""
        try:
            enabled = self._settings_get_bool(SETTINGS_ENABLE_DATA_TRANSFER_APP_FILE_LOG, False)

            # 先删除已有的 data_transfer_app.log 文件 handler（避免重复挂载）
            root = logging.getLogger()
            for h in list(root.handlers):
                try:
                    if isinstance(h, RotatingFileHandler):
                        bn = os.path.basename(getattr(h, "baseFilename", ""))
                        if bn == "data_transfer_app.log":
                            root.removeHandler(h)
                            try:
                                h.close()
                            except Exception:
                                pass
                except Exception:
                    continue

            if not enabled:
                return

            try:
                log_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
            except Exception:
                log_dir = os.getcwd()
            os.makedirs(log_dir, exist_ok=True)

            log_filename = os.path.join(log_dir, "data_transfer_app.log")
            fh = RotatingFileHandler(
                log_filename,
                maxBytes=_LOG_MAX_BYTES,
                backupCount=_LOG_BACKUP_COUNT,
                encoding="utf-8",
            )
            fh.setFormatter(_LOG_FMT)
            root.addHandler(fh)
        except Exception:
            # 稳定优先：日志切换失败不影响主流程
            pass

    def log(self, message):
        """记录日志（长期运行：UI 刷新节流 + 最大行数限制，避免越跑越卡）"""
        logger.info(message)
        # 将日志显示到日志文本编辑框（批量刷新，减少 append 频率）
        try:
            if not hasattr(self, "log_text_edit"):
                return
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            log_entry = f"[{timestamp}] {message}\n"

            if not hasattr(self, "_ui_log_buffer") or self._ui_log_buffer is None:
                self._ui_log_buffer = deque()
            self._ui_log_buffer.append(log_entry)

            if not hasattr(self, "_ui_log_flush_timer") or self._ui_log_flush_timer is None:
                self._ui_log_flush_timer = QTimer(self)
                self._ui_log_flush_timer.setSingleShot(True)
                self._ui_log_flush_timer.timeout.connect(self._flush_ui_log_buffer)

            # 节流：在一个时间窗口内合并多条日志
            if not self._ui_log_flush_timer.isActive():
                interval_ms = int(self._settings_get_int("ui_log_flush_interval_ms", int(UI_LOG_FLUSH_INTERVAL_MS)))
                interval_ms = max(50, min(2000, interval_ms))
                self._ui_log_flush_timer.start(interval_ms)
        except Exception:
            # UI 写日志失败不影响主流程
            pass

    def _flush_ui_log_buffer(self):
        """将缓冲日志批量写入 UI，并保证最大行数。"""
        try:
            if not hasattr(self, "log_text_edit") or self.log_text_edit is None:
                return
            buf = getattr(self, "_ui_log_buffer", None)
            if not buf:
                return
            chunks = []
            # 控制单次 flush 的写入量，避免极端情况下卡 UI
            for _ in range(min(len(buf), 300)):
                try:
                    chunks.append(buf.popleft())
                except Exception:
                    break
            if not chunks:
                return
            self.log_text_edit.moveCursor(self.log_text_edit.textCursor().End)
            self.log_text_edit.insertPlainText("".join(chunks))
            self.log_text_edit.ensureCursorVisible()
        except Exception:
            pass
    
    def check_and_create_admin(self):
        """检查是否存在管理员账户，如果没有则创建"""
        if self._has_admin_accounts():
            return
            
        logger.info("no admin user found, prompting to create one.")
        QMessageBox.information(self, "初始设置", "未检测到管理员账户，即将引导您创建初始管理员账户。")
        
        self._create_admin_account_dialog()
    
    def _has_admin_accounts(self):
        """检查是否存在管理员账户"""
        if not self.conn:
            self.conn = connect_db()
        cursor = self.conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'")
        count = cursor.fetchone()[0]
        return count > 0
    
    def _create_admin_account_dialog(self):
        """创建管理员账户对话框"""
        dialog = QDialog(self)
        dialog.setWindowTitle("创建初始管理员账户")
        dialog.setModal(True)
        dialog.resize(300, 200)
        layout = QFormLayout(dialog)
        
        user_edit, pass_edit, confirm_pass_edit = self._create_admin_form_controls()
        layout.addRow("用户名:", user_edit)
        layout.addRow("密码:", pass_edit)
        layout.addRow("确认密码:", confirm_pass_edit)
        
        button_layout = self._create_admin_dialog_buttons(dialog, user_edit, pass_edit, confirm_pass_edit)
        layout.addRow(button_layout)
        
        dialog.exec_()
    
    def _create_admin_form_controls(self):
        """创建管理员账户表单控件"""
        user_edit = QLineEdit()
        pass_edit = QLineEdit()
        pass_edit.setEchoMode(QLineEdit.Password)
        confirm_pass_edit = QLineEdit()
        confirm_pass_edit.setEchoMode(QLineEdit.Password)
        return user_edit, pass_edit, confirm_pass_edit
    
    def _create_admin_dialog_buttons(self, dialog, user_edit, pass_edit, confirm_pass_edit):
        """创建管理员对话框按钮"""
        button_layout = QHBoxLayout()
        ok_btn = QPushButton("创建")
        cancel_btn = QPushButton("取消")
        
        ok_btn.clicked.connect(lambda: self._handle_admin_creation(dialog, user_edit, pass_edit, confirm_pass_edit))
        cancel_btn.clicked.connect(dialog.reject)
        
        button_layout.addWidget(ok_btn)
        button_layout.addWidget(cancel_btn)
        return button_layout
    
    def _handle_admin_creation(self, dialog, user_edit, pass_edit, confirm_pass_edit):
        """处理管理员账户创建"""
        username = user_edit.text().strip()
        password = pass_edit.text()
        confirm_password = confirm_pass_edit.text()
        
        if not self._validate_admin_input(username, password, confirm_password, dialog):
            return
            
        try:
            self._create_admin_account(username, password)
            QMessageBox.information(dialog, "成功", "初始管理员账户创建成功。请使用此账户登录。")
            dialog.accept()
        except sqlite3.IntegrityError:
            QMessageBox.critical(dialog, "错误", "用户名已存在。")
        except Exception as e:
            QMessageBox.critical(dialog, "错误", f"创建账户时发生错误: {e}")
    
    def _validate_admin_input(self, username, password, confirm_password, dialog):
        """验证管理员账户输入"""
        if not username or not password:
            QMessageBox.warning(dialog, "输入错误", "用户名和密码不能为空。")
            return False
        if password != confirm_password:
            QMessageBox.warning(dialog, "输入错误", "两次输入的密码不一致。")
            return False
        return True
    
    def _create_admin_account(self, username, password):
        """创建管理员账户"""
        hashed_pw = hashlib.sha256(password.encode()).hexdigest()
        cursor = self.conn.cursor()
        cursor.execute("INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                       (username, hashed_pw, 'admin'))
        self.conn.commit()

    def authenticate(self, username, password):
        """验证用户凭据"""
        # 确保数据库连接已建立
        if not self.conn:
            self.conn = connect_db()
        cursor = self.conn.cursor()
        # 修改：查询时也获取 role 字段
        cursor.execute("SELECT password_hash, role FROM users WHERE username = ?", (username,))
        result = cursor.fetchone()
        if result:
            stored_hash, role = result
            provided_hash = hashlib.sha256(password.encode()).hexdigest()
            if stored_hash == provided_hash:
                return True, role  # 返回验证结果和角色
        return False, None

    def create_menu_bar(self):
        """创建菜单栏"""
        menubar = self.menuBar()

        # 文件菜单（对齐参考图：新建任务/退出）
        file_menu = menubar.addMenu('文件(&F)')
        new_task_action = QAction('新建任务(&N)', self)
        new_task_action.setShortcut('Ctrl+N')
        new_task_action.setStatusTip('新建任务')
        new_task_action.triggered.connect(self.add_task)
        file_menu.addAction(new_task_action)

        exit_action = QAction('退出(&Q)', self)
        exit_action.setShortcut('Ctrl+Q')
        exit_action.setStatusTip('退出程序（与右下角“退出”一致）')
        exit_action.triggered.connect(self._tray_exit_app if hasattr(self, "_tray_exit_app") else self.close)
        file_menu.addAction(exit_action)
        
        # 帮助菜单
        help_menu = menubar.addMenu('帮助(&H)')
        
        # 帮助文档动作
        help_doc_action = QAction('帮助文档(&D)', self)
        help_doc_action.setShortcut('F2')
        help_doc_action.setStatusTip('查看帮助文档')
        help_doc_action.triggered.connect(self.show_help_documentation)
        help_menu.addAction(help_doc_action)

        # 检查更新
        check_update_action = QAction('检查更新(&U)', self)
        check_update_action.setShortcut('F3')
        check_update_action.setStatusTip('检查是否有新版本，并可手动更新')
        check_update_action.triggered.connect(lambda: self.check_for_updates(manual=True))
        help_menu.addAction(check_update_action)
        
        # 关于动作
        about_action = QAction('关于(&A)', self)
        about_action.setShortcut('F1')
        about_action.setStatusTip('关于本软件')
        about_action.triggered.connect(self.show_about_dialog)
        help_menu.addAction(about_action)
    
    def show_about_dialog(self):
        """显示关于对话框"""
        about_text = f"""
        <h2>数据传送软件</h2>
        <p>版本: {APP_VERSION}</p>
        <p>功能特点:</p>
        <ul>
            <li>支持多选任务管理</li>
            <li>支持Cron定时任务</li>
            <li>支持权限管理</li>
            <li>支持FTP和本地文件传输</li>
            <li>支持任务进度监控</li>
            <li>支持失败文件重新上传</li>
        </ul>
        <p><b>编写人:</b> TDG-TE:Shen.GM</p>
        <p><b>开发时间:</b> 2024年</p>
        <p>本软件基于PyQt5框架开发，用于自动化文件传输任务。</p>
        <p>如有问题或建议，请联系技术支持团队。</p>
        """
        box = QMessageBox(self)
        box.setWindowTitle("关于数据传送软件")
        box.setTextFormat(Qt.RichText)
        box.setText(about_text)
        box.setIcon(QMessageBox.Information)

        maint_btn = box.addButton("系统维护", QMessageBox.ActionRole)
        ok_btn = box.addButton(QMessageBox.Ok)
        box.setDefaultButton(ok_btn)

        box.exec_()
        if box.clickedButton() == maint_btn:
            self.open_system_maintenance()
    
    def show_help_documentation(self):
        """显示帮助文档"""
        try:
            # 脱离当前环境也可打开：优先用系统默认程序直接打开帮助文件
            base_dir = _app_base_dir()
            candidates = [
                os.path.join(base_dir, "用户操作手册.html"),
                os.path.join(base_dir, "用户操作手册.md"),
                os.path.join(base_dir, "安装说明.html"),
                os.path.join(base_dir, "安装说明.md"),
                os.path.join(base_dir, "README.md"),
            ]
            for p in candidates:
                if os.path.isfile(p):
                    try:
                        os.startfile(p)  # Windows: 调用默认打开程序
                        return
                    except Exception:
                        # startfile 失败则继续回退
                        break

            # 创建帮助文档窗口
            self.help_window = HelpDocumentationWindow(self)
            self.help_window.show()
        except Exception as e:
            QMessageBox.critical(self, "错误", f"无法打开帮助文档: {e}")

    def init_ui(self):
        """初始化用户界面"""
        # 创建菜单栏
        self.create_menu_bar()

        # 全局简约主题（方案C：浅灰蓝/桌面软件风，长时间看更舒服）
        try:
            app = QApplication.instance()
            if app:
                app.setStyleSheet(
                    """
                    QWidget { 
                        background: #ECEFF1; 
                        color: #1F2328;
                        font-size: 10.5pt;
                    }
                    QGroupBox {
                        background: #F6F7F8;
                        border: 1px solid #C9D1D9;
                        border-radius: 6px;
                        margin-top: 10px;
                    }
                    QGroupBox::title {
                        subcontrol-origin: margin;
                        left: 10px;
                        padding: 0 4px;
                        color: #2B3137;
                        font-weight: 600;
                    }
                    QLabel { background: transparent; color: #1F2328; }
                    QLineEdit, QDateEdit, QTimeEdit, QSpinBox, QComboBox, QTextEdit, QTextBrowser {
                        background: #FDFDFD;
                        border: 1px solid #BFC7D1;
                        border-radius: 6px;
                        padding: 6px 8px;
                        selection-background-color: #2F6FEB;
                        selection-color: #FFFFFF;
                    }
                    QLineEdit:focus, QDateEdit:focus, QTimeEdit:focus, QSpinBox:focus, QComboBox:focus, QTextEdit:focus {
                        border: 1px solid #5A95FF;
                    }
                    QPushButton {
                        /* 轻立体：上亮下暗 + 下边框加深 */
                        background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                                          stop:0 #F2F4F7, stop:1 #DCE2E8);
                        color: #1F2328;
                        border: 1px solid #BFC7D1;
                        border-bottom: 2px solid #AEB8C3;
                        border-radius: 6px;
                        padding: 6px 10px;
                    }
                    QPushButton:hover {
                        background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                                          stop:0 #F6F7FA, stop:1 #E2E7ED);
                    }
                    QPushButton:pressed {
                        /* 按下：反转渐变 + 视觉“内凹” */
                        background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                                          stop:0 #D6DEE6, stop:1 #EDF1F5);
                        border-bottom: 1px solid #AEB8C3;
                        padding-top: 7px;
                        padding-bottom: 5px;
                    }
                    QPushButton:disabled { background: #E0E4E8; color: #9AA4AF; border: 1px solid #C9D1D9; }
                    QTabWidget::pane { border: 1px solid #C9D1D9; background: #F6F7F8; }
                    QTabBar::tab { 
                        background: #E7EBEF; 
                        border: 1px solid #C9D1D9; 
                        border-bottom: none;
                        padding: 8px 14px; 
                        margin-right: 2px; 
                        border-top-left-radius: 6px; 
                        border-top-right-radius: 6px; 
                    }
                    QTabBar::tab:selected { background: #F6F7F8; }
                    QHeaderView::section {
                        background: #E7EBEF;
                        color: #1F2328;
                        padding: 6px 8px;
                        border: 1px solid #C9D1D9;
                    }
                    QTableView, QTableWidget {
                        background: #FDFDFD;
                        gridline-color: #E0E4E8;
                        border: 1px solid #C9D1D9;
                        border-radius: 6px;
                    }
                    QTableView::item:selected, QTableWidget::item:selected {
                        background: #2F6FEB;
                        color: #FFFFFF;
                    }
                    """
                )
        except Exception:
            pass

        # 触屏优化：放大菜单栏（文件/帮助）点击区域
        try:
            mb = self.menuBar()
            mb.setStyleSheet(
                "QMenuBar { font-size: 14pt; }"
                "QMenuBar::item { padding: 8px 16px; }"
                "QMenu { font-size: 13pt; }"
                "QMenu::item { padding: 8px 20px; }"
            )
        except Exception:
            pass
        
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        
        # 设置主布局的间距和边距
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)

        # 标签页
        self.tabs = QTabWidget()
        # 设置标签页的大小策略，确保它能够随窗口调整大小
        self.tabs.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        main_layout.addWidget(self.tabs)

        # 任务管理标签页 (占位符)
        self.task_tab_placeholder = QWidget()
        self.task_tab_layout = QVBoxLayout(self.task_tab_placeholder)
        self.task_tab_layout.addWidget(QLabel("请先登录以管理任务。"))
        self.tabs.addTab(self.task_tab_placeholder, "任务管理")

        # 日志标签页 (占位符)
        self.log_tab_placeholder = QWidget()
        self.log_tab_layout = QVBoxLayout(self.log_tab_placeholder)
        self.log_tab_layout.addWidget(QLabel("请先登录以查看日志。"))
        self.tabs.addTab(self.log_tab_placeholder, "传送日志")

        # 设置标签页
        self.settings_tab = QWidget()
        self.tabs.addTab(self.settings_tab, "设置")
        self.setup_settings_tab()
        
        # 添加事件过滤器以检测用户活动
        self.installEventFilter(self)

    def _create_main_toolbar(self):
        """主界面工具栏：系统维护等快捷入口。"""
        try:
            tb = self.addToolBar("主工具栏")
            tb.setObjectName("main_toolbar")
            tb.setMovable(False)
            tb.setIconSize(QSize(16, 16))

            act_maint = QAction("系统维护", self)
            act_maint.setStatusTip("打开系统维护工具（管理密钥/维护操作）")
            act_maint.triggered.connect(self.open_system_maintenance)
            tb.addAction(act_maint)

            act_exit = QAction("退出", self)
            act_exit.setStatusTip("退出程序（与右下角“退出”一致）")
            act_exit.triggered.connect(self._tray_exit_app if hasattr(self, "_tray_exit_app") else self.close)
            tb.addAction(act_exit)
        except Exception as e:
            logger.debug("_create_main_toolbar: %s", e)

    def open_system_maintenance(self):
        """系统维护：部署锚码 + 授权码（30分钟）修改管理员密码；亦支持旧密码/管理密钥。"""
        try:
            dlg = QDialog(self)
            dlg.setWindowTitle("系统维护")
            dlg.setModal(True)
            dlg.resize(620, 520)

            root = QVBoxLayout(dlg)

            tip = QLabel(
                "① 将锚码提供给授权方，获取授权码（30分钟内有效；过期则重新获取授权码）。\n"
                "② 将授权码粘贴到下方并点击“导入授权”（部署端仅需 exe，无需密钥文件）。\n"
                "③ 修改管理员密码：填写新密码/确认新密码后点击“修改管理员密码”。"
            )
            tip.setWordWrap(True)
            root.addWidget(tip)

            # 部署锚码
            anchor_grp = QGroupBox("部署锚码")
            anchor_form = QFormLayout(anchor_grp)
            anchor_edit = QLineEdit()
            anchor_edit.setReadOnly(True)
            anchor_edit.setPlaceholderText("本机锚码（30分钟更新）")
            anchor_row = QHBoxLayout()
            copy_anchor_btn = QPushButton("复制锚码")
            refresh_anchor_btn = QPushButton("刷新")
            anchor_row.addWidget(anchor_edit, 1)
            anchor_row.addWidget(copy_anchor_btn)
            anchor_row.addWidget(refresh_anchor_btn)
            anchor_w = QWidget()
            anchor_w.setLayout(anchor_row)
            anchor_form.addRow("锚码:", anchor_w)
            anchor_countdown_lbl = QLabel("")
            anchor_countdown_lbl.setStyleSheet("QLabel { color:#b71c1c; font-weight: bold; }")
            anchor_form.addRow("倒计时:", anchor_countdown_lbl)
            anchor_start_lbl = QLabel("")
            anchor_start_lbl.setStyleSheet("QLabel { color:#555; }")
            anchor_form.addRow("开始时间:", anchor_start_lbl)
            root.addWidget(anchor_grp)

            # 授权导入
            auth_grp = QGroupBox("授权（30分钟有效）")
            auth_form = QFormLayout(auth_grp)
            auth_code_edit = QLineEdit()
            auth_code_edit.setPlaceholderText("粘贴授权方给出的授权码")
            import_auth_btn = QPushButton("导入授权")
            import_auth_btn.setDefault(True)
            auth_form.addRow("授权码:", auth_code_edit)
            auth_form.addRow(import_auth_btn)
            pending_lbl = QLabel("")
            pending_lbl.setWordWrap(True)
            pending_lbl.setStyleSheet("QLabel { color:#555; }")
            auth_form.addRow(pending_lbl)
            root.addWidget(auth_grp)

            grp = QGroupBox("修改管理员密码")
            form = QFormLayout(grp)
            new1 = QLineEdit()
            new1.setEchoMode(QLineEdit.Password)
            new2 = QLineEdit()
            new2.setEchoMode(QLineEdit.Password)
            form.addRow("新密码:", new1)
            form.addRow("确认新密码:", new2)

            change_btn = QPushButton("修改管理员密码")
            change_btn.setMinimumHeight(44)
            change_btn.setStyleSheet(
                "QPushButton { font-size: 12pt; padding: 8px 12px; border-radius: 4px; }"
            )
            form.addRow(change_btn)

            root.addWidget(grp)
            root.addStretch()

            bottom = QHBoxLayout()
            bottom.addStretch()
            exit_btn = QPushButton("退出")
            exit_btn.setMinimumHeight(40)
            exit_btn.setMinimumWidth(100)
            exit_btn.setStyleSheet(
                "QPushButton { background-color:#b71c1c; color:#fff; font-size: 12pt; padding: 8px 14px; border-radius: 4px; }"
                "QPushButton:pressed { background-color:#8e0000; }"
            )
            close_btn = QPushButton("关闭")
            close_btn.setMinimumHeight(40)
            close_btn.setMinimumWidth(100)
            close_btn.setStyleSheet(
                "QPushButton { background-color:#eceff1; color:#263238; font-size: 12pt; padding: 8px 14px; border: 1px solid #b0bec5; border-radius: 4px; }"
            )
            bottom.addWidget(exit_btn)
            bottom.addWidget(close_btn)
            bottomw = QWidget()
            bottomw.setLayout(bottom)
            root.addWidget(bottomw)

            def _refresh_anchor():
                a = deploy_anchor_plain_for_now()
                anchor_edit.setText(a)
                _refresh_anchor_countdown()

            def _refresh_anchor_countdown():
                now_ts = int(time.time())
                slot_start_ts = now_ts - (now_ts % 1800)
                remain = 1800 - (now_ts % 1800)
                try:
                    anchor_start_lbl.setText(datetime.fromtimestamp(slot_start_ts).strftime("%Y-%m-%d %H:%M:%S"))
                except Exception:
                    anchor_start_lbl.setText(str(slot_start_ts))
                if remain <= 0:
                    anchor_countdown_lbl.setText("锚码已过期，请点击“刷新”生成新锚码并重新提供给授权方。")
                    anchor_countdown_lbl.setStyleSheet("QLabel { color:#b71c1c; font-weight: bold; }")
                    return
                mm = remain // 60
                ss = remain % 60
                anchor_countdown_lbl.setText(f"剩余 {mm:02d}:{ss:02d}（到期后需刷新并重新提供锚码）")
                anchor_countdown_lbl.setStyleSheet("QLabel { color:#b71c1c; font-weight: bold; }")

            def _refresh_pending_label():
                ok, code, an = self._pending_admin_auth_active()
                if ok:
                    pending_lbl.setText(f"已导入授权：锚码 {an}，授权码 {code}（30分钟内有效，改密成功后将自动清除）")
                else:
                    pending_lbl.setText("未导入有效授权（或已过期）。")

            def _do_copy_anchor():
                if anchor_edit.text().strip():
                    try:
                        QGuiApplication.clipboard().setText(anchor_edit.text().strip())
                    except Exception:
                        pass

            def _do_import_auth():
                ac = auth_code_edit.text().strip().upper()
                an = anchor_edit.text().strip().upper()
                if len(an) != 8:
                    QMessageBox.warning(dlg, "提示", "锚码无效，请先刷新锚码。")
                    return
                if not self._authorization_code_format_ok(ac):
                    QMessageBox.warning(dlg, "提示", "授权码应为 10 位以内的合法字符。")
                    return
                sec = self._issuer_authorization_secret()
                if sec:
                    if _authorization_code_valid_for_anchor(ac, an, sec, datetime.now()):
                        self._store_pending_admin_auth(an, ac, minutes_valid=30)
                        QMessageBox.information(dlg, "成功", "授权已校验并导入（30分钟有效）。")
                        _refresh_pending_label()
                        return
                    QMessageBox.warning(
                        dlg,
                        "失败",
                        "授权码与当前锚码/时间不匹配，请核对授权方密钥与锚码是否一致。",
                    )
                    return
                # 方案 A：纯 exe 部署无 issuer secret，记录 pending，改密时与当前锚码+授权码一致
                self._store_pending_admin_auth(an, ac, minutes_valid=30)
                QMessageBox.information(
                    dlg,
                    "成功",
                    "授权已导入（30分钟有效）。请确认该码由授权方根据当前锚码签发。",
                )
                _refresh_pending_label()

            def _do_change_password():
                p1 = new1.text()
                p2 = new2.text()
                target_user = "admin"
                an = anchor_edit.text().strip().upper()
                ac = auth_code_edit.text().strip().upper()

                # 仅允许「锚码 + 授权码（30分钟）」改密：删除旧密码/管理密钥验证入口，避免混淆
                authorized = False
                if self._consume_pending_admin_auth_if_match(an, ac):
                    authorized = True
                elif ac and an and self._verify_live_authorization_code(an, ac):
                    authorized = True

                if not authorized:
                    if self._issuer_authorization_secret():
                        fail_msg = "修改管理员密码需要：有效的 30 分钟授权（锚码+授权码），且须与授权方签发一致。"
                    else:
                        fail_msg = (
                            "修改管理员密码需要：先点击「导入授权」，且当前锚码、授权码与导入时一致、"
                            "未超过 30 分钟；锚码刷新后须重新向授权方获取授权码。"
                        )
                    QMessageBox.warning(dlg, "验证失败", fail_msg)
                    return
                if not p1 or not p2:
                    QMessageBox.warning(dlg, "提示", "新密码不能为空。")
                    return
                if p1 != p2:
                    QMessageBox.warning(dlg, "提示", "两次输入的新密码不一致。")
                    return
                try:
                    conn = self._get_db_connection()
                    if conn is None:
                        QMessageBox.warning(dlg, "错误", "数据库连接失败。")
                        return
                    cur = conn.cursor()
                    cur.execute("SELECT COUNT(*) FROM users WHERE username=?", (target_user,))
                    if int(cur.fetchone()[0] or 0) <= 0:
                        QMessageBox.warning(dlg, "错误", f"未找到用户 '{target_user}'，无法修改。")
                        return
                    hashed_new = hashlib.sha256(p1.encode()).hexdigest()
                    cur.execute("UPDATE users SET password_hash=? WHERE username=?", (hashed_new, target_user))
                    conn.commit()
                    QMessageBox.information(dlg, "成功", "管理员密码已修改。")
                    new1.clear()
                    new2.clear()
                    auth_code_edit.clear()
                    self._clear_pending_admin_auth()
                    _refresh_pending_label()
                except Exception as e:
                    logger.error("system_maintenance change_password: %s", e, exc_info=True)
                    QMessageBox.critical(dlg, "错误", str(e))

            _refresh_anchor()
            _refresh_pending_label()
            refresh_anchor_btn.clicked.connect(_refresh_anchor)
            copy_anchor_btn.clicked.connect(_do_copy_anchor)
            import_auth_btn.clicked.connect(_do_import_auth)
            auth_code_edit.returnPressed.connect(_do_import_auth)

            # 倒计时（每秒刷新；手动刷新锚码会重置倒计时）
            countdown_timer = QTimer(dlg)
            countdown_timer.timeout.connect(_refresh_anchor_countdown)
            countdown_timer.start(1000)

            def _do_exit():
                # 走托盘退出路径（含关闭验证/密码策略）
                try:
                    if hasattr(self, "_tray_exit_app"):
                        self._tray_exit_app()
                    else:
                        self.close()
                finally:
                    dlg.accept()

            change_btn.clicked.connect(_do_change_password)
            close_btn.clicked.connect(dlg.reject)
            exit_btn.clicked.connect(_do_exit)

            dlg.exec_()
        except Exception as e:
            logger.error("open_system_maintenance: %s", e, exc_info=True)
            QMessageBox.critical(self, "错误", str(e))

    def setup_task_tab(self):
        """动态设置任务管理标签页内容"""
        self._clear_task_tab_content()
        self._setup_config_file_display()  # 添加配置文件显示
        self._setup_task_table()
        self._setup_task_buttons()
    
    def setup_log_tab(self):
        """动态设置日志标签页内容"""
        self._clear_log_tab_content()
        self._setup_log_sub_tabs()
    
    def _clear_log_tab_content(self):
        """清理日志标签页的旧内容"""
        while self.log_tab_layout.count():
            item = self.log_tab_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
            else:
                sub_layout = item.layout()
                if sub_layout:
                    self._clear_layout_content(sub_layout)

    def _setup_log_sub_tabs(self):
        """设置「传送日志」页：按参考图分上下两块（实时日志 / 历史记录）。"""
        splitter = QSplitter(Qt.Vertical)
        splitter.setChildrenCollapsible(False)
        self.log_tab_layout.addWidget(splitter)

        # 上半区：实时日志
        realtime = QWidget()
        realtime_layout = QVBoxLayout(realtime)
        header = QHBoxLayout()
        header.addWidget(QLabel("实时日志："))
        clear_button = QPushButton("清除日志")
        clear_button.clicked.connect(self.clear_log)
        header.addWidget(clear_button)
        header.addStretch()
        header_widget = QWidget()
        header_widget.setLayout(header)
        realtime_layout.addWidget(header_widget)

        self.log_text_edit = QTextEdit()
        self.log_text_edit.setReadOnly(True)
        # 长期运行：限制 UI 日志行数，避免 QTextEdit 无限增长导致卡顿/内存增长
        try:
            max_lines = int(self._settings_get_int("ui_log_max_lines", int(UI_REALTIME_LOG_MAX_LINES)))
            max_lines = max(200, min(50000, max_lines))
            self.log_text_edit.document().setMaximumBlockCount(max_lines)
        except Exception:
            pass
        # 尽量贴近参考图的深色区域
        # 简约浅色日志区（不压抑）
        self.log_text_edit.setStyleSheet(
            "QTextEdit { background: #FFFFFF; color: #1F2328; border: 1px solid #DADDE1; border-radius: 6px; }"
        )
        realtime_layout.addWidget(self.log_text_edit)

        splitter.addWidget(realtime)

        # 下半区：历史记录
        history = QWidget()
        history_layout = QVBoxLayout(history)

        title = QHBoxLayout()
        title.addWidget(QLabel("历史记录："))
        title.addStretch()
        title_widget = QWidget()
        title_widget.setLayout(title)
        history_layout.addWidget(title_widget)

        filters = QHBoxLayout()
        filters.addWidget(QLabel("筛选："))

        self.history_task_combo = QComboBox()
        self.history_task_combo.setMinimumWidth(140)
        filters.addWidget(self.history_task_combo)

        self.history_status_combo = QComboBox()
        self.history_status_combo.setMinimumWidth(140)
        filters.addWidget(self.history_status_combo)

        refresh_btn = QPushButton("刷新")
        refresh_btn.clicked.connect(self.refresh_transfer_history)
        filters.addWidget(refresh_btn)
        filters.addStretch()
        filters_widget = QWidget()
        filters_widget.setLayout(filters)
        history_layout.addWidget(filters_widget)

        self.history_table = QTableWidget(0, 5)
        self.history_table.setHorizontalHeaderLabels(["时间", "任务ID", "文件路径", "状态", "备注"])
        self.history_table.horizontalHeader().setStretchLastSection(True)
        self.history_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.history_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.history_table.setAlternatingRowColors(True)
        self.history_table.verticalHeader().setVisible(False)
        history_layout.addWidget(self.history_table)

        bottom = QHBoxLayout()
        refresh2_btn = QPushButton("刷新历史记录")
        refresh2_btn.clicked.connect(self.refresh_transfer_history)
        bottom.addWidget(refresh2_btn)
        clear_history_btn = QPushButton("清除记录")
        clear_history_btn.clicked.connect(self.clear_transfer_history_filtered)
        bottom.addWidget(clear_history_btn)
        bottom.addStretch()
        bottom_widget = QWidget()
        bottom_widget.setLayout(bottom)
        history_layout.addWidget(bottom_widget)

        splitter.addWidget(history)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)

        # 绑定筛选事件
        self.history_task_combo.currentIndexChanged.connect(self._refresh_history_table)
        self.history_status_combo.currentIndexChanged.connect(self._refresh_history_table)

        self.refresh_transfer_history()

    def clear_log(self):
        """清空日志"""
        if hasattr(self, 'log_text_edit'):
            self.log_text_edit.clear()

    def _reload_history_task_combo(self):
        """从 tasks 表填充任务筛选下拉框。"""
        if not hasattr(self, "history_task_combo"):
            return
        saved = self.history_task_combo.currentData()
        self.history_task_combo.blockSignals(True)
        self.history_task_combo.clear()
        self.history_task_combo.addItem("任务ID", None)
        try:
            conn = connect_db()
            cur = conn.cursor()
            cur.execute("SELECT id, name FROM tasks ORDER BY id")
            for rid, name in cur.fetchall():
                self.history_task_combo.addItem(str(rid), rid)
            conn.close()
        except Exception as e:
            logger.warning("_reload_history_task_combo: %s", e)

        idx = 0
        if saved is not None:
            for i in range(self.history_task_combo.count()):
                if self.history_task_combo.itemData(i) == saved:
                    idx = i
                    break
        self.history_task_combo.setCurrentIndex(idx)
        self.history_task_combo.blockSignals(False)

    def _reload_history_status_combo(self):
        """填充状态筛选下拉框。"""
        if not hasattr(self, "history_status_combo"):
            return
        saved = self.history_status_combo.currentData()
        self.history_status_combo.blockSignals(True)
        self.history_status_combo.clear()
        self.history_status_combo.addItem("全部状态", None)
        self.history_status_combo.addItem("成功", "success")
        self.history_status_combo.addItem("失败", "error")
        self.history_status_combo.addItem("跳过", "skipped")
        self.history_status_combo.addItem("其它", "unknown")
        idx = 0
        if saved is not None:
            for i in range(self.history_status_combo.count()):
                if self.history_status_combo.itemData(i) == saved:
                    idx = i
                    break
        self.history_status_combo.setCurrentIndex(idx)
        self.history_status_combo.blockSignals(False)

    def _fetch_transfer_history_rows(self, task_id_filter, status_filter, limit):
        """查询传送历史行：(时间, 任务ID, 文件路径, 状态, 备注)。"""
        where = []
        params = []
        if task_id_filter is not None:
            where.append("l.task_id = ?")
            params.append(task_id_filter)
        if status_filter is not None:
            where.append("l.status = ?")
            params.append(status_filter)
        where_sql = (" WHERE " + " AND ".join(where)) if where else ""

        try:
            conn = connect_db(3)
            cur = conn.cursor()
            try:
                cur.execute(
                    f"""SELECT l.timestamp, l.task_id, l.file_path, l.status, l.detail
                        FROM transfer_logs l
                        {where_sql}
                        ORDER BY l.id DESC LIMIT ?""",
                    tuple(params + [limit]),
                )
                rows = cur.fetchall()
            except sqlite3.OperationalError as e:
                # 兼容旧库或异常库：缺少 detail 列时降级查询
                if "no such column" in str(e).lower() and "detail" in str(e).lower():
                    cur.execute(
                        f"""SELECT l.timestamp, l.task_id, l.file_path, l.status, '' as detail
                            FROM transfer_logs l
                            {where_sql}
                            ORDER BY l.id DESC LIMIT ?""",
                        tuple(params + [limit]),
                    )
                    rows = cur.fetchall()
                else:
                    raise
            conn.close()
            return rows
        except Exception as e:
            logger.warning("_fetch_transfer_history_rows 失败（已降级为空表）: %s", e)
            return []

    def _refresh_history_table(self):
        """按当前筛选与条数限制刷新历史表格。"""
        if not hasattr(self, "history_table"):
            return
        tid = self.history_task_combo.currentData() if hasattr(self, "history_task_combo") else None
        st = self.history_status_combo.currentData() if hasattr(self, "history_status_combo") else None
        rows = self._fetch_transfer_history_rows(tid, st, 5000)
        self.history_table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            ts, task_id, fpath, st_val, det = row
            vals = [
                ts or "",
                "" if task_id is None else str(task_id),
                fpath or "",
                self._status_to_cn(st_val),
                det or "",
            ]
            for c, val in enumerate(vals):
                it = QTableWidgetItem(val)
                it.setToolTip(val)
                self.history_table.setItem(r, c, it)

    def _status_to_cn(self, status):
        m = {"success": "成功", "error": "失败", "skipped": "跳过", "unknown": "其它"}
        return m.get(status or "", status or "")

    def refresh_transfer_history(self):
        """刷新任务列表并加载历史表格。"""
        try:
            self._reload_history_task_combo()
            self._reload_history_status_combo()
            self._refresh_history_table()
        except Exception as e:
            logger.warning("refresh_transfer_history 异常（已忽略）: %s", e)

    def export_transfer_history_csv(self):
        """将当前筛选条件下的历史记录导出为 CSV（UTF-8 BOM，便于 Excel 打开）。"""
        if not hasattr(self, "history_table"):
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出传送历史", "", "CSV 文件 (*.csv);;所有文件 (*.*)")
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        try:
            tid = self.history_task_combo.currentData() if hasattr(self, "history_task_combo") else None
            st = self.history_status_combo.currentData() if hasattr(self, "history_status_combo") else None
            rows = self._fetch_transfer_history_rows(tid, st, 20000)
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["时间", "任务ID", "文件路径", "状态", "备注"])
                for row in rows:
                    ts, task_id, fpath, st_val, det = row
                    w.writerow(
                        [
                            ts or "",
                            "" if task_id is None else str(task_id),
                            fpath or "",
                            self._status_to_cn(st_val),
                            det or "",
                        ]
                    )
            QMessageBox.information(self, "导出完成", f"已导出至:\n{path}")
        except Exception as e:
            logger.error("export_transfer_history_csv: %s", e, exc_info=True)
            QMessageBox.critical(self, "导出失败", str(e))

    def clear_transfer_history_filtered(self):
        """按当前筛选条件清除历史记录（你选择的 B）。"""
        if not hasattr(self, "history_task_combo") or not hasattr(self, "history_status_combo"):
            return
        tid = self.history_task_combo.currentData()
        st = self.history_status_combo.currentData()

        if tid is None and st is None:
            QMessageBox.information(self, "提示", "当前筛选为“全部”，请先选择任务ID或状态再清除。")
            return

        reply = QMessageBox.question(
            self,
            "确认清除",
            "将清除当前筛选条件下的历史记录，是否继续？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return

        where = []
        params = []
        if tid is not None:
            where.append("task_id = ?")
            params.append(tid)
        if st is not None:
            where.append("status = ?")
            params.append(st)

        where_sql = (" WHERE " + " AND ".join(where)) if where else ""
        try:
            conn = connect_db()
            cur = conn.cursor()
            cur.execute(f"DELETE FROM transfer_logs{where_sql}", tuple(params))
            conn.commit()
            conn.close()
            self.refresh_transfer_history()
        except Exception as e:
            logger.error("clear_transfer_history_filtered: %s", e, exc_info=True)
            QMessageBox.critical(self, "清除失败", str(e))
    
    def _setup_config_file_display(self):
        """设置配置文件显示"""
        # 创建水平布局用于显示配置文件信息
        config_layout = QHBoxLayout()
        # 设置布局的间距和边距，使行间距更协调
        config_layout.setSpacing(8)  # 控件之间的间距 slightly increased
        config_layout.setContentsMargins(0, 4, 0, 4)  # 增加上下边距，使行间距更协调
        
        # 添加标签
        config_label = QLabel("当前配置文件:")
        config_label.setStyleSheet("QLabel { font-weight: bold; font-size: 10pt; }")
        config_layout.addWidget(config_label)
        
        # 添加配置文件路径显示标签
        self.config_file_display = QLabel("无")
        self.config_file_display.setWordWrap(False)  # 不换行
        self.config_file_display.setTextInteractionFlags(Qt.TextSelectableByMouse)  # 可选择文本
        self.config_file_display.setStyleSheet("""
            QLabel { 
                color: #0066cc; 
                background-color: #e6f3ff; 
                padding: 4px 8px; 
                border-radius: 4px;
                font-family: Consolas, 'Courier New', monospace;
                font-size: 10pt;
            }
        """)
        # 设置最小宽度以确保有足够的空间显示路径
        self.config_file_display.setMinimumWidth(300)
        # 设置尺寸策略以允许水平扩展
        self.config_file_display.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        config_layout.addWidget(self.config_file_display)
        
        # 添加刷新按钮
        refresh_btn = QPushButton("刷新")
        refresh_btn.setToolTip("刷新配置文件显示")
        refresh_btn.clicked.connect(self._update_config_file_display)
        refresh_btn.setMaximumWidth(60)
        refresh_btn.setStyleSheet("""
            QPushButton {
                padding: 3px 6px;
                font-size: 9pt;
            }
        """)
        config_layout.addWidget(refresh_btn)
        
        # 添加水平伸展以将控件推到左侧
        config_layout.addStretch()
        
        # 创建容器并设置布局
        config_widget = QWidget()
        config_widget.setLayout(config_layout)
        # 优化容器的间距，使整体布局更协调
        config_widget.setStyleSheet("""
            QWidget { 
                margin: 2px 0px 5px 0px;  /* 上、右、下、左 */
                padding: 0px;
            }
        """)
        
        # 将配置文件显示添加到任务标签页布局
        self.task_tab_layout.addWidget(config_widget)
        
        # 更新显示
        self._update_config_file_display()
    
    def _update_config_file_display(self):
        """更新配置文件显示"""
        if hasattr(self, 'config_file_display'):
            if self.current_config_file:
                # 显示配置文件路径和名称
                self.config_file_display.setText(self.current_config_file)
            else:
                # 显示默认文本
                self.config_file_display.setText("无")
    
    def _clear_task_tab_content(self):
        """清理任务标签页的旧内容"""
        while self.task_tab_layout.count():
            item = self.task_tab_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
            else:
                sub_layout = item.layout()
                if sub_layout:
                    self._clear_layout_content(sub_layout)
    
    def _clear_layout_content(self, layout):
        """清理布局中的所有内容"""
        while layout.count():
            sub_item = layout.takeAt(0)
            sub_widget = sub_item.widget()
            if sub_widget:
                sub_widget.deleteLater()
    
    def _setup_task_table(self):
        """设置任务表格"""
        # 添加上传状态筛选控件
        self._setup_upload_status_filter()

        # QTableView + Model/Proxy（更适合大量任务，滚动/筛选更稳）
        self.task_model = TaskTableModel(self)
        self.task_proxy_model = TaskFilterProxyModel(self)
        self.task_proxy_model.setSourceModel(self.task_model)

        self.task_table = QTableView()
        self.task_table.setModel(self.task_proxy_model)
        self.task_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.task_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        # 任务顺序由 sort_order 持久化管理（置顶/上移/下移），启用列排序会让顺序操作“看起来没变化”
        self.task_table.setSortingEnabled(False)
        self.task_table.setAlternatingRowColors(True)
        self.task_table.verticalHeader().setDefaultSectionSize(30)
        self.task_table.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.task_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.task_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.task_table.horizontalHeader().setSectionResizeMode(11, QHeaderView.ResizeToContents)

        column_widths = [50, 150, 200, 150, 200, 100, 100, 120, 120, 80, 120, 60, 100]
        for i, w in enumerate(column_widths):
            self.task_table.setColumnWidth(i, w)

        self.task_table.setStyleSheet("""
            QTableView::item:selected {
                background-color: #90EE90;
                color: #000000;
            }
            QTableView::item:selected:!active {
                background-color: #90EE90;
                color: #000000;
            }
        """)

        self.task_tab_layout.addWidget(self.task_table)
    
    def _setup_upload_status_filter(self):
        """设置上传状态筛选控件"""
        filter_layout = QHBoxLayout()
        # 设置布局的间距和边距，使行间距更协调
        filter_layout.setSpacing(8)  # 控件之间的间距
        filter_layout.setContentsMargins(0, 4, 0, 4)  # 增加上下边距，使行间距更协调
        
        # 添加筛选标签
        filter_label = QLabel("上传状态筛选:")
        filter_label.setStyleSheet("QLabel { font-weight: bold; font-size: 10pt; }")
        filter_layout.addWidget(filter_label)
        
        # 添加上传状态下拉框
        self.upload_status_filter = QComboBox()
        self.upload_status_filter.addItem("全部状态", -1)
        self.upload_status_filter.addItem("未上传", 0)
        self.upload_status_filter.addItem("上传中", 1)
        self.upload_status_filter.addItem("上传完成", 2)
        self.upload_status_filter.addItem("上传失败", 3)
        self.upload_status_filter.currentIndexChanged.connect(self._filter_tasks_by_upload_status)
        self.upload_status_filter.setStyleSheet("""
            QComboBox {
                padding: 4px 8px;
                font-size: 10pt;
            }
        """)
        filter_layout.addWidget(self.upload_status_filter)

        # 置顶/上移/下移（对齐参考图）
        self.pin_top_btn = QPushButton("置顶")
        self.move_up_btn = QPushButton("上移")
        self.move_down_btn = QPushButton("下移")
        self.pin_top_btn.clicked.connect(self.pin_task_top)
        self.move_up_btn.clicked.connect(self.move_task_up)
        self.move_down_btn.clicked.connect(self.move_task_down)
        # 未登录/非管理员：禁止移动顺序（避免误操作）
        try:
            is_admin = self.current_user_role == "admin"
            for b in (self.pin_top_btn, self.move_up_btn, self.move_down_btn):
                b.setEnabled(bool(is_admin))
        except Exception:
            pass
        filter_layout.addWidget(self.pin_top_btn)
        filter_layout.addWidget(self.move_up_btn)
        filter_layout.addWidget(self.move_down_btn)
        
        # 添加水平伸展以将控件推到左侧
        filter_layout.addStretch()
        
        # 创建容器并设置布局
        filter_widget = QWidget()
        filter_widget.setLayout(filter_layout)
        # 优化容器的间距，使整体布局更协调
        filter_widget.setStyleSheet("""
            QWidget { 
                margin: 2px 0px 5px 0px;  /* 上、右、下、左 */
                padding: 0px;
            }
        """)
        
        # 将筛选控件添加到任务标签页布局
        self.task_tab_layout.addWidget(filter_widget)

    def _renormalize_sort_orders(self, ids_in_order):
        """把 ids_in_order 重新写入 sort_order=1..N，保证顺序持久化且无重复。"""
        try:
            conn = self._get_db_connection()
            if conn is None:
                return
            cur = conn.cursor()
            for idx, tid in enumerate(ids_in_order, start=1):
                cur.execute("UPDATE tasks SET sort_order=? WHERE id=?", (idx, int(tid)))
            conn.commit()
        except Exception as e:
            logger.warning("_renormalize_sort_orders 失败: %s", e)

    def _restore_task_selection(self, task_ids):
        """重排/刷新后恢复选中项，避免连续操作丢失目标。"""
        if not task_ids or not self.task_table or not self.task_model or not self.task_proxy_model:
            return
        try:
            sel = self.task_table.selectionModel()
            if sel is None:
                return
            sel.clearSelection()
            first_proxy_ix = None
            for tid in task_ids:
                src_row = self.task_model.row_for_task_id(int(tid))
                if src_row is None:
                    continue
                src_ix = self.task_model.index(src_row, 0)
                proxy_ix = self.task_proxy_model.mapFromSource(src_ix)
                if not proxy_ix.isValid():
                    continue
                if first_proxy_ix is None:
                    first_proxy_ix = proxy_ix
                sel.select(proxy_ix, sel.Select | sel.Rows)
            if first_proxy_ix is not None:
                self.task_table.scrollTo(first_proxy_ix, QAbstractItemView.PositionAtCenter)
        except Exception as e:
            logger.debug("_restore_task_selection: %s", e)

    def pin_task_top(self):
        """将选中任务置顶（顺序写库）。"""
        ids = self._get_selected_task_ids()
        if not ids:
            QMessageBox.warning(self, "警告", "请先选择任务。")
            return
        if not self.task_model or not self.task_proxy_model:
            return
        # 使用当前视图顺序（proxy）作为基准：多选时按当前顺序整体置顶（块内顺序不变）
        order = []
        try:
            for r in range(self.task_proxy_model.rowCount()):
                src = self.task_proxy_model.mapToSource(self.task_proxy_model.index(r, 0))
                v = self.task_model.task_id_at_row(src.row())
                if v is not None:
                    order.append(int(v))
        except Exception:
            order = self.task_model.tasks_in_order()
        selected = set(ids)
        if not selected:
            return
        picked = [x for x in order if x in selected]
        rest = [x for x in order if x not in selected]
        order = picked + rest
        self._renormalize_sort_orders(order)
        self.load_tasks()
        self._restore_task_selection(ids)

    def move_task_up(self):
        """选中任务上移一位（顺序写库）。"""
        ids = self._get_selected_task_ids()
        if not ids:
            QMessageBox.warning(self, "警告", "请先选择任务。")
            return
        if not self.task_model or not self.task_proxy_model:
            return
        order = []
        try:
            for r in range(self.task_proxy_model.rowCount()):
                src = self.task_proxy_model.mapToSource(self.task_proxy_model.index(r, 0))
                v = self.task_model.task_id_at_row(src.row())
                if v is not None:
                    order.append(int(v))
        except Exception:
            order = self.task_model.tasks_in_order()

        selected = set(ids)
        if not selected:
            return
        # 多选：用“逐项交换”算法上移一格，保持相对顺序（连续选中表现为块整体上移）
        moved = False
        for i in range(1, len(order)):
            if order[i] in selected and order[i - 1] not in selected:
                order[i - 1], order[i] = order[i], order[i - 1]
                moved = True
        if not moved:
            return
        self._renormalize_sort_orders(order)
        self.load_tasks()
        self._restore_task_selection(ids)

    def move_task_down(self):
        """选中任务下移一位（顺序写库）。"""
        ids = self._get_selected_task_ids()
        if not ids:
            QMessageBox.warning(self, "警告", "请先选择任务。")
            return
        if not self.task_model or not self.task_proxy_model:
            return
        order = []
        try:
            for r in range(self.task_proxy_model.rowCount()):
                src = self.task_proxy_model.mapToSource(self.task_proxy_model.index(r, 0))
                v = self.task_model.task_id_at_row(src.row())
                if v is not None:
                    order.append(int(v))
        except Exception:
            order = self.task_model.tasks_in_order()

        selected = set(ids)
        if not selected:
            return
        moved = False
        for i in range(len(order) - 2, -1, -1):
            if order[i] in selected and order[i + 1] not in selected:
                order[i + 1], order[i] = order[i], order[i + 1]
                moved = True
        if not moved:
            return
        self._renormalize_sort_orders(order)
        self.load_tasks()
        self._restore_task_selection(ids)
    
    def _filter_tasks_by_upload_status(self):
        """根据上传状态筛选任务"""
        try:
            status_index = self.upload_status_filter.currentIndex()
            status_value = self.upload_status_filter.itemData(status_index)
            if self.task_proxy_model:
                self.task_proxy_model.set_upload_status(status_value)
        except Exception as e:
            self.log(f"筛选任务时出错: {e}")

    def _get_selected_task_ids(self):
        """从 QTableView 选中行中提取任务ID（经过 proxy 映射）。"""
        ids = []
        if not self.task_table or not self.task_proxy_model or not self.task_model:
            return ids
        try:
            rows = self.task_table.selectionModel().selectedRows(0)
            for proxy_index in rows:
                src_index = self.task_proxy_model.mapToSource(proxy_index)
                tid = self.task_model.task_id_at_row(src_index.row())
                if tid is not None:
                    ids.append(int(tid))
        except Exception:
            return []
        # 去重保持顺序
        seen = set()
        out = []
        for x in ids:
            if x not in seen:
                seen.add(x)
                out.append(x)
        return out
    
    def _setup_task_buttons(self):
        """设置任务按钮"""
        # 创建按钮布局
        button_layout = QHBoxLayout()
        button_layout.setSpacing(10)
        
        # 检查是否为管理员
        is_admin = self.current_user_role == 'admin'

        # 统一按钮尺寸（底部按钮 + 触屏常用按钮单独加大）
        btn_min_h = 34
        btn_font_css = "font-size: 10.5pt; padding: 5px 10px;"
        big_min_h = 48
        big_font_css = "font-size: 12.5pt; padding: 8px 14px;"

        def _apply_btn_style(btn, bg=None, fg="#ffffff", border="#666", big=False, min_w=None, hover_bg=None, pressed_bg=None):
            btn.setMinimumHeight(big_min_h if big else btn_min_h)
            if min_w:
                btn.setMinimumWidth(int(min_w))
            if bg:
                hb = hover_bg or bg
                pb = pressed_bg or bg
                font_w = "600" if big else "500"
                btn.setStyleSheet(
                    # 轻立体：渐变 + 下边框加深；按下：反转渐变 + 内凹
                    f"QPushButton {{ {(big_font_css if big else btn_font_css)} font-weight: {font_w}; "
                    f"background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {hb}, stop:1 {bg}); "
                    f"color: {fg}; border: 1px solid {border}; border-bottom: 2px solid {border}; border-radius: 6px; }}"
                    f"QPushButton:hover {{ background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {hb}, stop:1 {bg}); }}"
                    f"QPushButton:pressed {{ "
                    f"background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {pb}, stop:1 {bg}); "
                    f"border-bottom: 1px solid {border}; padding-top: 9px; padding-bottom: 7px; }}"
                    f"QPushButton:disabled {{ background-color: #d9d9d9; color: #888; border: 1px solid #c0c0c0; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ {(big_font_css if big else btn_font_css)} }}"
                    f"QPushButton:disabled {{ color: #888; }}"
                )
        
        # 非常用按钮：低调配色（浅灰底 + 深色字）
        subtle_bg = "#f3f5f7"
        subtle_hover = "#e9eef2"
        subtle_pressed = "#dde5ea"
        subtle_fg = "#253238"
        subtle_border = "#c7d1d9"

        # 添加任务按钮
        add_btn = QPushButton("添加任务")
        add_btn.clicked.connect(self.add_task)
        add_btn.setEnabled(is_admin)  # 只有管理员可以添加任务
        _apply_btn_style(add_btn, bg=subtle_bg, fg=subtle_fg, border=subtle_border, hover_bg=subtle_hover, pressed_bg=subtle_pressed)
        button_layout.addWidget(add_btn)
        
        # 编辑任务按钮
        edit_btn = QPushButton("编辑任务")
        edit_btn.clicked.connect(self.edit_task)
        edit_btn.setEnabled(is_admin)  # 只有管理员可以编辑任务
        # 方案C：低饱和浅绿（不刺眼但一眼能看出“编辑”）
        _apply_btn_style(edit_btn, bg="#DCEFE6", fg="#1F4D3A", border="#B8D9C9", big=True, min_w=120, hover_bg="#D1E8DE", pressed_bg="#C5E0D6")
        button_layout.addWidget(edit_btn)
        
        # 删除任务按钮
        delete_btn = QPushButton("删除任务")
        delete_btn.clicked.connect(self.delete_task)
        delete_btn.setEnabled(is_admin)  # 只有管理员可以删除任务
        # 低调但危险提示：灰底+红边框/红字，避免误触又保留警示
        _apply_btn_style(delete_btn, bg=subtle_bg, fg="#b71c1c", border="#ef9a9a", hover_bg=subtle_hover, pressed_bg=subtle_pressed)
        button_layout.addWidget(delete_btn)
        
        # 立即运行按钮 - 普通用户也可以运行任务
        run_btn = QPushButton("立即运行")
        run_btn.clicked.connect(self.run_selected_tasks)
        # 方案C：柔和灰蓝（主操作，醒目但不“荧光”）
        _apply_btn_style(run_btn, bg="#5D8FD6", fg="#ffffff", border="#4B79BB", big=True, min_w=120, hover_bg="#5487D0", pressed_bg="#4B7FC7")
        button_layout.addWidget(run_btn)
        
        # 暂停任务按钮 - 普通用户也可以暂停任务
        pause_btn = QPushButton("暂停任务")
        pause_btn.clicked.connect(self.pause_selected_tasks)
        _apply_btn_style(pause_btn, bg=subtle_bg, fg=subtle_fg, border=subtle_border, hover_bg=subtle_hover, pressed_bg=subtle_pressed)
        button_layout.addWidget(pause_btn)
        
        # 停止任务按钮 - 普通用户也可以停止任务
        stop_btn = QPushButton("停止任务")
        stop_btn.clicked.connect(self.stop_selected_tasks)
        # 方案C：停止按钮改为更柔和的“暖灰棕”（降低突兀感，但依旧醒目）
        _apply_btn_style(stop_btn, bg="#B08A6B", fg="#ffffff", border="#9A775C", big=True, min_w=120, hover_bg="#A88467", pressed_bg="#9F7C61")
        button_layout.addWidget(stop_btn)
        
        # 启用/禁用任务按钮
        toggle_btn = QPushButton("启用/禁用")
        toggle_btn.clicked.connect(self.toggle_tasks)
        toggle_btn.setEnabled(is_admin)  # 只有管理员可以启用/禁用任务
        _apply_btn_style(toggle_btn, bg=subtle_bg, fg=subtle_fg, border=subtle_border, hover_bg=subtle_hover, pressed_bg=subtle_pressed)
        button_layout.addWidget(toggle_btn)
        
        # 复制任务按钮
        copy_btn = QPushButton("复制任务")
        copy_btn.clicked.connect(self.copy_task)
        copy_btn.setEnabled(is_admin)  # 只有管理员可以复制任务
        _apply_btn_style(copy_btn, bg=subtle_bg, fg=subtle_fg, border=subtle_border, hover_bg=subtle_hover, pressed_bg=subtle_pressed)
        button_layout.addWidget(copy_btn)
        
        # 批量编辑按钮 - 只有管理员可以使用
        batch_edit_btn = QPushButton("批量编辑")
        batch_edit_btn.clicked.connect(self.batch_edit_tasks)
        batch_edit_btn.setEnabled(is_admin)  # 只有管理员可以使用批量编辑功能
        _apply_btn_style(batch_edit_btn, bg=subtle_bg, fg=subtle_fg, border=subtle_border, hover_bg=subtle_hover, pressed_bg=subtle_pressed)
        button_layout.addWidget(batch_edit_btn)
        
        # 重新上传失败文件按钮 - 普通用户也可以重新上传
        retry_btn = QPushButton("重新上传失败文件")
        retry_btn.clicked.connect(self.retry_failed_files)
        _apply_btn_style(retry_btn, bg=subtle_bg, fg=subtle_fg, border=subtle_border, hover_bg=subtle_hover, pressed_bg=subtle_pressed)
        button_layout.addWidget(retry_btn)

        # 传送指定文件（对齐参考图）
        send_files_btn = QPushButton("传送指定文件")
        send_files_btn.clicked.connect(self.transfer_specified_files)
        _apply_btn_style(send_files_btn, bg=subtle_bg, fg=subtle_fg, border=subtle_border, hover_bg=subtle_hover, pressed_bg=subtle_pressed)
        button_layout.addWidget(send_files_btn)

        # 添加水平伸展：把“退出”推到最右下角
        button_layout.addStretch()

        # 退出（明确退出入口；如启用托盘隐藏，需要用户点这里才真正退出）
        exit_btn = QPushButton("退出")
        exit_btn.clicked.connect(self._tray_exit_app if hasattr(self, "_tray_exit_app") else self.close)
        # 方案C：柔和红（高辨识，避免刺眼；触屏也更稳）
        _apply_btn_style(exit_btn, bg="#D76B73", fg="#ffffff", border="#C45A62", big=True, min_w=140, hover_bg="#D0646D", pressed_bg="#C85D66")
        button_layout.addWidget(exit_btn)
        
        # 将按钮布局添加到任务标签页布局
        self.task_tab_layout.addLayout(button_layout)

    def transfer_specified_files(self):
        """对选中的任务，手动选择文件并立即传送（不改变任务本身配置）。"""
        if getattr(self, "_db_maintenance_in_progress", False):
            QMessageBox.warning(self, "维护中", "数据库维护进行中，请稍后再传送指定文件。")
            return
        ids = self._get_selected_task_ids()
        if not ids:
            QMessageBox.warning(self, "警告", "请先选择任务。")
            return
        if len(ids) != 1:
            QMessageBox.warning(self, "警告", "传送指定文件一次只支持选择一个任务。")
            return
        task_id = ids[0]

        try:
            conn = self._get_db_connection()
            if conn is None:
                QMessageBox.warning(self, "提示", "数据库连接失败。")
                return
            cur = conn.cursor()
            cur.execute(
                """SELECT source_path, destination_path, file_filter, date_filter,
                          start_date_filter, end_date_filter, duplicate_handling, copy_mode,
                          delete_source_after_transfer
                   FROM tasks WHERE id=?""",
                (task_id,),
            )
            row = cur.fetchone()
            if not row:
                QMessageBox.warning(self, "提示", "未找到该任务。")
                return
            (
                source_path,
                destination_path,
                file_filter,
                date_filter_days,
                start_date,
                end_date,
                repeat_handling,
                copy_mode,
                del_src,
            ) = row
        except Exception as e:
            logger.error("transfer_specified_files: %s", e, exc_info=True)
            QMessageBox.critical(self, "错误", str(e))
            return

        start_dir = source_path if source_path and os.path.isdir(source_path) else ""
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "选择要传送的文件（可多选）",
            start_dir,
            "所有文件 (*.*)",
        )
        if not files:
            return

        try:
            debounce_ms = int(self._settings_get_int("realtime_debounce_ms", 300))
            stable_sec = int(self._settings_get_int("realtime_stable_seconds", 2))
        except Exception:
            debounce_ms, stable_sec = 300, 2
        try:
            cmp_timeout = int(self._settings_get_int("content_compare_timeout_sec", 20))
            sample_kb = int(self._settings_get_int("content_compare_sample_kb", 64))
        except Exception:
            cmp_timeout, sample_kb = 20, 64

        worker = TransferWorker(
            task_id,
            source_path,
            destination_path,
            file_filter,
            int(date_filter_days) if date_filter_days is not None else -1,
            start_date,
            end_date,
            repeat_handling or "skip",
            copy_mode or "keep_structure",
            del_src or 0,
            cmp_timeout,
            sample_kb,
            debounce_ms,
            stable_sec,
            list(files),
            **self._transfer_perf_kwargs(),
        )
        self._start_transfer_worker(worker)
    
    def setup_settings_tab(self):
        """设置设置标签页"""
        if not hasattr(self, "settings_tab_layout") or self.settings_tab_layout is None:
            self._setup_settings_tab_layout()
            self._setup_login_section()
            self._setup_user_info_section()
            self._setup_password_section()
            self._setup_transfer_perf_section()
            self._setup_config_management_section()
        else:
            self._remove_config_management_section()
            self._setup_config_management_section()
            self._apply_settings_admin_permissions()
        
    def _remove_config_management_section(self):
        """移除配置管理部分"""
        # 遍历布局中的所有控件
        for i in reversed(range(self.settings_tab_layout.count())):
            widget = self.settings_tab_layout.itemAt(i).widget()
            if widget and isinstance(widget, QGroupBox):
                title = widget.title()
                if title in ("配置文件管理", "FTP设置", "网络路径访问", "存储凭据（多组）", "其他设置", "Windows计划任务"):
                    # 移除并删除控件
                    self.settings_tab_layout.removeWidget(widget)
                    widget.deleteLater()
    
    def _setup_settings_tab_layout(self):
        """设置设置标签页的主布局"""
        # 小屏幕友好：设置页内容放入滚动区域，右侧可拖动滚动条
        root = QVBoxLayout(self.settings_tab)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.settings_scroll_area = QScrollArea()
        self.settings_scroll_area.setWidgetResizable(True)
        self.settings_scroll_area.setFrameShape(QFrame.NoFrame)
        # 右侧始终显示滚动条，便于触屏拖拽
        self.settings_scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.settings_scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        root.addWidget(self.settings_scroll_area)

        self.settings_scroll_content = QWidget()
        self.settings_scroll_area.setWidget(self.settings_scroll_content)

        self.settings_tab_layout = QVBoxLayout(self.settings_scroll_content)
        self.settings_tab_layout.setAlignment(Qt.AlignTop)
        self.settings_tab_layout.setContentsMargins(16, 12, 16, 16)
        self.settings_tab_layout.setSpacing(10)
    
    def _setup_login_section(self):
        """设置用户登录/登出区域"""
        self.login_group = QGroupBox("用户登录")
        self.login_layout = QFormLayout(self.login_group)
        
        self._create_login_controls()
        self._connect_login_signals()
        
        self.settings_tab_layout.addWidget(self.login_group)
    
    def _create_login_controls(self):
        """创建登录相关控件"""
        self.username_edit = QLineEdit()
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.password_edit.returnPressed.connect(self.login_action)
        try:
            self.username_edit.setText(self._settings_get_str(SETTINGS_LAST_LOGIN_USERNAME, ""))
        except Exception:
            pass
        
        self.login_btn = QPushButton("登录")
        self.logout_btn = QPushButton("登出")
        self.logout_btn.setVisible(False)
        
        self.login_layout.addRow("用户名:", self.username_edit)
        self.login_layout.addRow("密码:", self.password_edit)
        self.login_layout.addRow(self.login_btn)
        self.login_layout.addRow(self.logout_btn)
    
    def _connect_login_signals(self):
        """连接登录相关信号"""
        self.login_btn.clicked.connect(self.login_action)
        self.logout_btn.clicked.connect(self.logout_action)
    
    def _setup_user_info_section(self):
        """设置当前用户信息显示区域"""
        self.user_info_layout = QHBoxLayout()
        self.user_info_layout.addWidget(QLabel("当前登录用户: "))
        self.current_user_label = QLabel("未登录")
        self.user_info_layout.addWidget(self.current_user_label)
        self.user_info_layout.addStretch()

        self.change_password_quick_btn = QPushButton("修改密码")
        self.change_password_quick_btn.clicked.connect(self._toggle_password_group_visible)
        self.change_password_quick_btn.setVisible(False)
        self.user_info_layout.addWidget(self.change_password_quick_btn)
        
        # 添加管理员登出按钮
        self.admin_logout_btn = QPushButton("登出管理员")
        self.admin_logout_btn.clicked.connect(self.logout_action)
        self.admin_logout_btn.setVisible(False)
        self.user_info_layout.addWidget(self.admin_logout_btn)
        
        self.user_info_widget = QWidget()
        self.user_info_widget.setLayout(self.user_info_layout)
        self.user_info_widget.setVisible(True)
        self.user_info_widget.setStyleSheet(
            "QWidget { background-color: #fafafa; border: 1px solid #e0e0e0;"
            " border-radius: 4px; padding: 4px 8px; }"
        )
        
        self.settings_tab_layout.addWidget(self.user_info_widget)
    
    def _setup_password_section(self):
        """设置密码修改相关区域"""
        self.password_group = QGroupBox("密码修改")
        self.password_layout = QFormLayout(self.password_group)
        
        self.old_pass_edit = QLineEdit()
        self.old_pass_edit.setEchoMode(QLineEdit.Password)
        self.new_pass_edit = QLineEdit()
        self.new_pass_edit.setEchoMode(QLineEdit.Password)
        self.confirm_pass_edit = QLineEdit()
        self.confirm_pass_edit.setEchoMode(QLineEdit.Password)
        
        self.password_layout.addRow("旧密码:", self.old_pass_edit)
        self.password_layout.addRow("新密码:", self.new_pass_edit)
        self.password_layout.addRow("确认新密码:", self.confirm_pass_edit)
        
        self.change_pass_btn = QPushButton("修改密码")
        self.change_pass_btn.clicked.connect(self.change_password)
        self.password_layout.addRow(self.change_pass_btn)
        
        self.password_group.setVisible(False)
        self.settings_tab_layout.addWidget(self.password_group)

    def _toggle_password_group_visible(self):
        """显示/隐藏密码修改区域（对齐参考图的快捷入口）。"""
        try:
            if not hasattr(self, "password_group"):
                return
            new_state = not self.password_group.isVisible()
            self.password_group.setVisible(new_state)
            if new_state:
                self.old_pass_edit.setFocus()
        except Exception as e:
            logger.debug("_toggle_password_group_visible: %s", e)

    def _setup_transfer_perf_section(self):
        """传送性能快捷配置（仅初始化一次，避免登录刷新时重复创建）。"""
        if getattr(self, "_transfer_perf_section_built", False):
            return

        perf_quick_group = QGroupBox("传送性能快捷配置")
        perf_quick_layout = QVBoxLayout(perf_quick_group)
        perf_quick_layout.setSpacing(8)

        preset_grid = QGridLayout()
        preset_grid.setHorizontalSpacing(16)
        preset_grid.setVerticalSpacing(6)
        self._transfer_perf_preset_radios = {}
        self._transfer_perf_preset_button_group = QButtonGroup(perf_quick_group)
        for idx, (pid, label) in enumerate(
            (
                ("small", "小文件优先"),
                ("medium", "中文件均衡"),
                ("large", "大文件优先"),
                ("custom", "自定义"),
            )
        ):
            rb = QRadioButton(label)
            self._transfer_perf_preset_radios[pid] = rb
            self._transfer_perf_preset_button_group.addButton(rb)
            preset_grid.addWidget(rb, idx // 2, idx % 2)
            rb.toggled.connect(
                lambda checked, p=pid: checked and self._on_transfer_perf_preset_selected(p)
            )
        perf_quick_layout.addLayout(preset_grid)

        self.transfer_perf_preset_hint = QLabel("")
        self.transfer_perf_preset_hint.setWordWrap(True)
        self.transfer_perf_preset_hint.setStyleSheet(_SETTINGS_HINT_STYLE)
        perf_quick_layout.addWidget(self.transfer_perf_preset_hint)

        self.transfer_perf_preset_summary = QLabel("")
        self.transfer_perf_preset_summary.setWordWrap(True)
        self.transfer_perf_preset_summary.setStyleSheet(_SETTINGS_SUMMARY_STYLE)
        perf_quick_layout.addWidget(self.transfer_perf_preset_summary)

        self.settings_tab_layout.addWidget(perf_quick_group)

        perf_detail_group = QGroupBox("性能详细参数")
        perf_detail_group.setCheckable(True)
        perf_detail_group.setChecked(False)
        perf_detail_layout = QVBoxLayout(perf_detail_group)
        perf_detail_form = QFormLayout()
        perf_detail_form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        perf_detail_form.setFormAlignment(Qt.AlignLeft | Qt.AlignTop)
        perf_detail_form.setHorizontalSpacing(12)
        perf_detail_form.setVerticalSpacing(8)

        self.max_concurrent_tasks_spin = QSpinBox()
        self.max_concurrent_tasks_spin.setRange(1, 50)
        self.max_concurrent_tasks_spin.setValue(1)
        self.max_concurrent_tasks_spin.setMinimumWidth(100)
        perf_detail_form.addRow("最大同时运行:", self.max_concurrent_tasks_spin)

        self.transfer_copy_buffer_kb_spin = QSpinBox()
        self.transfer_copy_buffer_kb_spin.setRange(64, 8192)
        self.transfer_copy_buffer_kb_spin.setSingleStep(256)
        self.transfer_copy_buffer_kb_spin.setValue(int(DEFAULT_TRANSFER_COPY_BUFFER_KB))
        self.transfer_copy_buffer_kb_spin.setSuffix(" KB")
        self.transfer_copy_buffer_kb_spin.setMinimumWidth(100)
        perf_detail_form.addRow("复制块大小:", self.transfer_copy_buffer_kb_spin)

        self.transfer_progress_emit_ms_spin = QSpinBox()
        self.transfer_progress_emit_ms_spin.setRange(100, 2000)
        self.transfer_progress_emit_ms_spin.setSingleStep(50)
        self.transfer_progress_emit_ms_spin.setValue(int(DEFAULT_TRANSFER_PROGRESS_EMIT_MS))
        self.transfer_progress_emit_ms_spin.setSuffix(" ms")
        self.transfer_progress_emit_ms_spin.setMinimumWidth(100)
        perf_detail_form.addRow("进度刷新节流:", self.transfer_progress_emit_ms_spin)

        self.transfer_parallel_files_spin = QSpinBox()
        self.transfer_parallel_files_spin.setRange(1, 4)
        self.transfer_parallel_files_spin.setValue(int(DEFAULT_TRANSFER_PARALLEL_FILES))
        self.transfer_parallel_files_spin.setMinimumWidth(100)
        perf_detail_form.addRow("单任务并行文件数:", self.transfer_parallel_files_spin)

        self.realtime_stable_seconds_spin = QSpinBox()
        self.realtime_stable_seconds_spin.setRange(0, 3600)
        self.realtime_stable_seconds_spin.setValue(2)
        self.realtime_stable_seconds_spin.setSuffix(" s")
        self.realtime_stable_seconds_spin.setMinimumWidth(100)
        perf_detail_form.addRow("文件稳定等待:", self.realtime_stable_seconds_spin)

        perf_detail_hint = QLabel(
            "批量传送历史文件时建议稳定等待为 0；仅「边生成边传」的实时监控任务可适当加大。"
        )
        perf_detail_hint.setWordWrap(True)
        perf_detail_hint.setStyleSheet(_SETTINGS_HINT_STYLE)
        perf_detail_layout.addLayout(perf_detail_form)
        perf_detail_layout.addWidget(perf_detail_hint)

        perf_detail_group.toggled.connect(
            lambda checked: _set_group_layout_visible(perf_detail_layout, checked)
        )
        _set_group_layout_visible(perf_detail_layout, perf_detail_group.isChecked())
        self.settings_tab_layout.addWidget(perf_detail_group)

        self._applying_transfer_perf_preset = False
        self._transfer_perf_section_built = True

        if not getattr(self, "_transfer_perf_signals_connected", False):
            self.max_concurrent_tasks_spin.valueChanged.connect(self._on_transfer_perf_detail_changed)
            self.transfer_copy_buffer_kb_spin.valueChanged.connect(self._on_transfer_perf_detail_changed)
            self.transfer_progress_emit_ms_spin.valueChanged.connect(self._on_transfer_perf_detail_changed)
            self.transfer_parallel_files_spin.valueChanged.connect(self._on_transfer_perf_detail_changed)
            self.realtime_stable_seconds_spin.valueChanged.connect(self._on_transfer_perf_detail_changed)
            self._transfer_perf_signals_connected = True

    def _apply_settings_admin_permissions(self):
        """刷新设置页管理员可编辑权限（登录/登出后调用）。"""
        is_admin = self.current_user_role == "admin"
        for name in (
            "auto_login_checkbox",
            "require_password_close",
            "enable_data_transfer_app_file_log_checkbox",
            "autostart_enabled",
            "autostart_minimize",
        ):
            w = getattr(self, name, None)
            if w is not None:
                w.setEnabled(is_admin)
        for w in getattr(self, "_transfer_perf_preset_radios", {}).values():
            w.setEnabled(is_admin)
        for name in (
            "max_concurrent_tasks_spin",
            "transfer_copy_buffer_kb_spin",
            "transfer_progress_emit_ms_spin",
            "transfer_parallel_files_spin",
            "realtime_stable_seconds_spin",
            "transfer_logs_max_rows_spin",
            "ui_log_max_lines_spin",
            "ui_log_flush_interval_ms_spin",
            "realtime_pending_max_files_spin",
            "realtime_seen_max_keys_spin",
            "update_source_path_edit",
            "realtime_debounce_ms_spin",
            "missing_check_interval_sec_spin",
            "missing_fill_mode_combo",
            "pre_fill_kill_processes_edit",
            "win_task_register_btn",
            "win_task_unregister_btn",
        ):
            w = getattr(self, name, None)
            if w is not None:
                w.setEnabled(is_admin)
    
    def _setup_config_management_section(self):
        """设置配置文件管理部分"""
        config_group = QGroupBox("配置文件管理")
        config_layout = QVBoxLayout(config_group)
        config_layout.setSpacing(8)

        # 当前配置文件显示（对齐参考图）
        current_layout = QHBoxLayout()
        current_layout.addWidget(QLabel("当前配置文件:"))
        self.current_config_label = QLabel(self.current_config_file or "无")
        self.current_config_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.current_config_label.setWordWrap(False)
        self.current_config_label.setStyleSheet("QLabel { background-color:#e6f3ff; padding:4px 8px; border-radius:4px; }")
        current_layout.addWidget(self.current_config_label, 1)
        self.current_config_refresh_btn = QPushButton("刷新")
        self.current_config_refresh_btn.setMaximumWidth(60)
        self.current_config_refresh_btn.clicked.connect(self._update_current_config_display)
        current_layout.addWidget(self.current_config_refresh_btn)
        current_widget = QWidget()
        current_widget.setLayout(current_layout)
        config_layout.addWidget(current_widget)
        
        # 历史配置列表（默认收起，避免占用空间）
        self.show_config_history_checkbox = QCheckBox("展开历史配置列表")
        config_layout.addWidget(self.show_config_history_checkbox)
        self.config_list = QListWidget()
        self.config_list.itemDoubleClicked.connect(self._load_selected_config)
        self.config_list.setVisible(False)
        config_layout.addWidget(self.config_list)
        self.show_config_history_checkbox.stateChanged.connect(
            lambda _: self.config_list.setVisible(self.show_config_history_checkbox.isChecked())
        )
        
        # 检查是否为管理员
        is_admin = self.current_user_role == 'admin'
        
        # 配置文件操作按钮
        config_btn_layout = QHBoxLayout()
        new_config_btn = QPushButton("新建配置")
        new_config_btn.clicked.connect(self._create_new_config)
        new_config_btn.setEnabled(is_admin)  # 只有管理员可以新建配置
        
        load_config_btn = QPushButton("加载配置")
        load_config_btn.clicked.connect(self._load_config)
        load_config_btn.setEnabled(True)  # 普通用户也可以加载配置
        
        save_config_btn = QPushButton("保存配置")
        save_config_btn.clicked.connect(self._save_config)
        save_config_btn.setEnabled(is_admin)  # 只有管理员可以保存配置
        
        delete_config_btn = QPushButton("删除配置")
        delete_config_btn.clicked.connect(self._delete_config)
        delete_config_btn.setEnabled(is_admin)  # 只有管理员可以删除配置
        
        config_btn_layout.addWidget(new_config_btn)
        config_btn_layout.addWidget(load_config_btn)
        config_btn_layout.addWidget(save_config_btn)
        config_btn_layout.addWidget(delete_config_btn)
        config_btn_layout.addStretch()
        
        config_layout.addLayout(config_btn_layout)
        self.settings_tab_layout.addWidget(config_group)
        
        # 添加FTP设置部分
        ftp_group = QGroupBox("FTP设置")
        ftp_group.setCheckable(True)
        ftp_group.setChecked(False)
        ftp_layout = QFormLayout(ftp_group)

        ftp_tip = QLabel("提示：当前版本传送线程不支持 FTP 传送（仅预留配置）。")
        ftp_tip.setWordWrap(True)
        ftp_tip.setStyleSheet("QLabel { color: #8B0000; }")
        ftp_layout.addRow(ftp_tip)
        
        self.ftp_server_edit = QLineEdit()
        self.ftp_port_edit = QSpinBox()
        self.ftp_port_edit.setRange(1, 65535)
        self.ftp_port_edit.setValue(21)
        self.ftp_username_edit = QLineEdit()
        self.ftp_password_edit = QLineEdit()
        self.ftp_password_edit.setEchoMode(QLineEdit.Password)
        
        # 检查是否为管理员，设置FTP控件的可用性
        is_admin = self.current_user_role == 'admin'
        self.ftp_server_edit.setEnabled(is_admin)
        self.ftp_port_edit.setEnabled(is_admin)
        self.ftp_username_edit.setEnabled(is_admin)
        self.ftp_password_edit.setEnabled(is_admin)
        
        ftp_layout.addRow("FTP服务器:", self.ftp_server_edit)
        ftp_layout.addRow("端口:", self.ftp_port_edit)
        ftp_layout.addRow("用户名:", self.ftp_username_edit)
        ftp_layout.addRow("密码:", self.ftp_password_edit)

        ftp_group.toggled.connect(lambda checked: _set_group_layout_visible(ftp_layout, checked))
        _set_group_layout_visible(ftp_layout, ftp_group.isChecked())

        # 兼容旧版：FTP 单组配置与「存储凭据（多组）」功能重叠，默认隐藏避免占用空间。
        ftp_group.setVisible(False)
        self.settings_tab_layout.addWidget(ftp_group)

        # 网络路径访问（对齐参考图）
        net_group = QGroupBox("网络路径访问")
        net_group.setCheckable(True)
        net_group.setChecked(False)
        net_layout = QFormLayout(net_group)

        self.net_username_edit = QLineEdit()
        self.net_password_edit = QLineEdit()
        self.net_password_edit.setEchoMode(QLineEdit.Password)

        # 用户名/密码输入区：改短点（平时不需要占满整行）
        try:
            self.net_username_edit.setFixedWidth(220)
            self.net_password_edit.setFixedWidth(220)
        except Exception:
            pass

        net_layout.addRow("用户名:", self.net_username_edit)
        net_layout.addRow("密码:", self.net_password_edit)

        net_btns = QHBoxLayout()
        self.net_import_btn = QPushButton("从文件导入")
        self.net_export_btn = QPushButton("导出到文件")
        self.net_import_btn.clicked.connect(self.import_network_config_from_file)
        self.net_export_btn.clicked.connect(self.export_network_config_to_file)
        net_btns.addWidget(self.net_import_btn)
        net_btns.addWidget(self.net_export_btn)
        net_btns.addStretch()
        net_btn_widget = QWidget()
        net_btn_widget.setLayout(net_btns)
        net_layout.addRow(net_btn_widget)

        net_help = QLabel("用于访问 \\\\服务器共享 等路径。程序目录存在 network_path_config.json 时启动自动加载。")
        net_help.setWordWrap(True)
        net_help.setStyleSheet("QLabel { color: #555; }")
        net_layout.addRow(net_help)

        # 普通用户可查看但不可修改（稳定优先，避免误配置）
        for w in (self.net_username_edit, self.net_password_edit, self.net_import_btn, self.net_export_btn):
            w.setEnabled(is_admin)

        net_group.toggled.connect(lambda checked: _set_group_layout_visible(net_layout, checked))
        _set_group_layout_visible(net_layout, net_group.isChecked())
        # 兼容旧版：该块与「存储凭据（多组）」功能重叠，默认隐藏避免出现两套凭据入口。
        # 旧数据仍会在进入设置页时自动迁移到 storage_credentials。
        net_group.setVisible(False)
        self.settings_tab_layout.addWidget(net_group)

        # 多组存储凭据：SMB（net use）/ FTP 与云存储（后两者先存表与映射，传送逻辑后续再接）
        cred_group = QGroupBox("存储凭据（多组）")
        cred_group.setCheckable(True)
        cred_group.setChecked(False)
        cred_layout = QVBoxLayout(cred_group)
        cred_tip = QLabel(
            "按「协议+主机+共享」匹配任务路径。SMB：任务运行前对 \\\\主机\\共享 执行 net use；"
            "FTP/云存储：当前版本仅保存凭据与扩展字段，便于后续接入。"
        )
        cred_tip.setWordWrap(True)
        cred_tip.setStyleSheet("QLabel { color: #555; }")
        cred_layout.addWidget(cred_tip)

        self.cred_table = QTableWidget(0, 10)
        self.cred_table.setHorizontalHeaderLabels([
            "名称", "协议", "主机", "共享/桶", "路径前缀", "用户名", "密码", "优先级", "启用", "扩展JSON",
        ])
        self.cred_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.cred_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.cred_table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        cred_layout.addWidget(self.cred_table)

        cred_btn_row = QHBoxLayout()
        self.cred_add_btn = QPushButton("新增行")
        self.cred_del_btn = QPushButton("删除选中")
        self.cred_save_btn = QPushButton("保存到数据库")
        self.cred_test_btn = QPushButton("测试连接")
        self.cred_import_btn = QPushButton("从文件导入")
        self.cred_export_btn = QPushButton("导出到文件")
        self.cred_add_btn.clicked.connect(self._credentials_add_row)
        self.cred_del_btn.clicked.connect(self._credentials_delete_selected_rows)
        self.cred_save_btn.clicked.connect(self._credentials_save_from_table)
        self.cred_test_btn.clicked.connect(self._credentials_test_connection_selected)
        self.cred_import_btn.clicked.connect(self.import_credentials_from_file)
        self.cred_export_btn.clicked.connect(self.export_credentials_to_file)
        cred_btn_row.addWidget(self.cred_add_btn)
        cred_btn_row.addWidget(self.cred_del_btn)
        cred_btn_row.addWidget(self.cred_save_btn)
        cred_btn_row.addWidget(self.cred_test_btn)
        cred_btn_row.addWidget(self.cred_import_btn)
        cred_btn_row.addWidget(self.cred_export_btn)
        cred_btn_row.addStretch()
        cred_layout.addLayout(cred_btn_row)

        for w in (
            self.cred_table, self.cred_add_btn, self.cred_del_btn, self.cred_save_btn,
            self.cred_test_btn, self.cred_import_btn, self.cred_export_btn,
        ):
            w.setEnabled(is_admin)

        cred_group.toggled.connect(lambda checked: _set_group_layout_visible(cred_layout, checked))
        _set_group_layout_visible(cred_layout, cred_group.isChecked())
        self.settings_tab_layout.addWidget(cred_group)

        try:
            self._load_credentials_table()
        except Exception as e:
            logger.warning("_load_credentials_table 初始加载失败（已忽略）: %s", e)
        # 兼容迁移：旧版 network_path_config.json -> storage_credentials（仅在凭据表为空时执行一次）
        try:
            self._migrate_legacy_network_config_to_credentials_if_needed()
        except Exception as e:
            logger.warning("_migrate_legacy_network_config_to_credentials_if_needed 失败（已忽略）: %s", e)

        # 添加其他设置
        other_group = QGroupBox("其他设置")
        other_group.setCheckable(True)
        other_group.setChecked(False)
        other_layout = QVBoxLayout(other_group)
        other_layout.setSpacing(8)
        
        # 选项（对齐参考图）
        options_row1 = QHBoxLayout()
        self.auto_login_checkbox = QCheckBox("自动登录")
        self.require_password_close = QCheckBox("关闭时需要密码")
        self.enable_data_transfer_app_file_log_checkbox = QCheckBox("启用传送日志文件(data_transfer_app.log)")
        options_row1.addWidget(self.auto_login_checkbox)
        options_row1.addWidget(self.require_password_close)
        options_row1.addWidget(self.enable_data_transfer_app_file_log_checkbox)
        options_row1.addStretch()
        other_layout.addLayout(options_row1)
        
        options_row2 = QHBoxLayout()
        self.autostart_enabled = QCheckBox("开机自动启动")
        self.autostart_minimize = QCheckBox("开机时最小化到托盘")
        options_row2.addWidget(self.autostart_enabled)
        options_row2.addWidget(self.autostart_minimize)
        options_row2.addStretch()
        other_layout.addLayout(options_row2)
        autostart_mutex_tip = QLabel(
            "与下方「Windows计划任务」二选一；若同时开启，程序将自动只保留计划任务（含看门狗）。"
        )
        autostart_mutex_tip.setWordWrap(True)
        autostart_mutex_tip.setStyleSheet(_SETTINGS_HINT_STYLE)
        other_layout.addWidget(autostart_mutex_tip)

        # 其他高级参数（日志、实时队列、缺失补充等）
        params_form = QFormLayout()
        params_form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        params_form.setHorizontalSpacing(12)
        params_form.setVerticalSpacing(8)
        self.transfer_logs_max_rows_spin = QSpinBox()
        self.transfer_logs_max_rows_spin.setRange(10000, 2000000)
        self.transfer_logs_max_rows_spin.setSingleStep(10000)
        self.transfer_logs_max_rows_spin.setValue(int(TRANSFER_LOGS_MAX_ROWS))
        params_form.addRow("历史记录保留(条):", self.transfer_logs_max_rows_spin)

        self.ui_log_max_lines_spin = QSpinBox()
        self.ui_log_max_lines_spin.setRange(200, 50000)
        self.ui_log_max_lines_spin.setSingleStep(200)
        self.ui_log_max_lines_spin.setValue(int(UI_REALTIME_LOG_MAX_LINES))
        params_form.addRow("实时日志显示(行):", self.ui_log_max_lines_spin)

        self.ui_log_flush_interval_ms_spin = QSpinBox()
        self.ui_log_flush_interval_ms_spin.setRange(50, 2000)
        self.ui_log_flush_interval_ms_spin.setSingleStep(50)
        self.ui_log_flush_interval_ms_spin.setValue(int(UI_LOG_FLUSH_INTERVAL_MS))
        params_form.addRow("日志刷新节流(ms):", self.ui_log_flush_interval_ms_spin)

        self.realtime_pending_max_files_spin = QSpinBox()
        self.realtime_pending_max_files_spin.setRange(200, 100000)
        self.realtime_pending_max_files_spin.setSingleStep(500)
        self.realtime_pending_max_files_spin.setValue(int(REALTIME_PENDING_MAX_FILES_PER_TASK))
        params_form.addRow("实时待传队列上限:", self.realtime_pending_max_files_spin)

        self.realtime_seen_max_keys_spin = QSpinBox()
        self.realtime_seen_max_keys_spin.setRange(1000, 200000)
        self.realtime_seen_max_keys_spin.setSingleStep(2000)
        self.realtime_seen_max_keys_spin.setValue(int(REALTIME_SEEN_MAX_KEYS_PER_TASK))
        params_form.addRow("实时去重集合上限:", self.realtime_seen_max_keys_spin)

        # 更新（内网共享路径）
        self.update_source_path_edit = QLineEdit()
        self.update_source_path_edit.setPlaceholderText(r"例如: \\172.30.62.250\share\updates")
        params_form.addRow("更新源共享路径:", self.update_source_path_edit)

        realtime_layout = QHBoxLayout()
        self.realtime_debounce_ms_spin = QSpinBox()
        self.realtime_debounce_ms_spin.setRange(0, 60000)
        self.realtime_debounce_ms_spin.setValue(500)
        realtime_layout.addWidget(QLabel("去抖(ms)"))
        realtime_layout.addWidget(self.realtime_debounce_ms_spin)
        realtime_widget = QWidget()
        realtime_widget.setLayout(realtime_layout)
        params_form.addRow("实时传送去抖:", realtime_widget)

        missing_layout = QHBoxLayout()
        self.missing_check_interval_sec_spin = QSpinBox()
        self.missing_check_interval_sec_spin.setRange(1, 86400)
        self.missing_check_interval_sec_spin.setValue(300)
        missing_layout.addWidget(QLabel("检测间隔(秒)"))
        missing_layout.addWidget(self.missing_check_interval_sec_spin)
        self.missing_fill_mode_combo = QComboBox()
        self.missing_fill_mode_combo.addItems(["按文件数量", "按时间"])
        missing_layout.addWidget(QLabel("缺失方式"))
        missing_layout.addWidget(self.missing_fill_mode_combo)
        missing_widget = QWidget()
        missing_widget.setLayout(missing_layout)
        params_form.addRow("目标缺失补充:", missing_widget)

        self.pre_fill_kill_processes_edit = QLineEdit()
        self.pre_fill_kill_processes_edit.setPlaceholderText("进程名A.exe;进程名B.exe")
        params_form.addRow("补充前关闭程序:", self.pre_fill_kill_processes_edit)

        params_widget = QWidget()
        params_widget.setLayout(params_form)
        other_layout.addWidget(params_widget)
        
        self._apply_settings_admin_permissions()
        
        other_group.toggled.connect(lambda checked: _set_group_layout_visible(other_layout, checked))
        _set_group_layout_visible(other_layout, other_group.isChecked())
        self.settings_tab_layout.addWidget(other_group)

        # Windows 计划任务（按参考图）
        win_group = QGroupBox("Windows计划任务")
        win_layout = QVBoxLayout(win_group)
        win_tip = QLabel(
            "登录时自动启动主程序与看门狗。与「开机自动启动」二选一；"
            "注册计划任务后将自动关闭注册表自启，避免登录时启动两次。"
        )
        win_tip.setWordWrap(True)
        win_tip.setStyleSheet(_SETTINGS_HINT_STYLE)
        win_layout.addWidget(win_tip)
        win_btns = QHBoxLayout()
        self.win_task_register_btn = QPushButton("注册到Windows计划任务")
        self.win_task_unregister_btn = QPushButton("从Windows计划任务注销")
        self.win_task_register_btn.clicked.connect(self.register_windows_scheduled_task)
        self.win_task_unregister_btn.clicked.connect(self.unregister_windows_scheduled_task)
        win_btns.addWidget(self.win_task_register_btn)
        win_btns.addWidget(self.win_task_unregister_btn)
        win_btns.addStretch()
        win_btn_widget = QWidget()
        win_btn_widget.setLayout(win_btns)
        win_layout.addWidget(win_btn_widget)
        self.settings_tab_layout.addWidget(win_group)

        self.settings_tab_layout.addStretch()
        
        # 加载现有配置文件列表
        self._load_config_list()
        self._update_current_config_display()
        
        # 加载设置
        self._load_settings()
        self._load_network_path_config()
        
        if not getattr(self, "_settings_signals_connected", False):
            self.require_password_close.stateChanged.connect(self._save_settings)
            self.enable_data_transfer_app_file_log_checkbox.stateChanged.connect(self._save_settings)
            self.autostart_enabled.stateChanged.connect(self._toggle_autostart)
            self.autostart_minimize.stateChanged.connect(self._save_settings)
            self.auto_login_checkbox.stateChanged.connect(self._save_settings)
            self.transfer_logs_max_rows_spin.valueChanged.connect(lambda _: self._save_settings(0))
            self.ui_log_max_lines_spin.valueChanged.connect(lambda _: self._save_settings(0))
            self.ui_log_flush_interval_ms_spin.valueChanged.connect(lambda _: self._save_settings(0))
            self.realtime_pending_max_files_spin.valueChanged.connect(lambda _: self._save_settings(0))
            self.realtime_seen_max_keys_spin.valueChanged.connect(lambda _: self._save_settings(0))
            self.update_source_path_edit.editingFinished.connect(lambda: self._save_settings(0))
            self.realtime_debounce_ms_spin.valueChanged.connect(lambda _: self._save_settings(0))
            self.missing_check_interval_sec_spin.valueChanged.connect(lambda _: self._save_settings(0))
            self.missing_fill_mode_combo.currentIndexChanged.connect(lambda _: self._save_settings(0))
            self.pre_fill_kill_processes_edit.editingFinished.connect(lambda: self._save_settings(0))
            self._settings_signals_connected = True
    
    def _load_config_list(self):
        """加载配置文件列表"""
        self.config_list.clear()
        if not self.conn:
            self.conn = connect_db()
        cursor = self.conn.cursor()
        cursor.execute("SELECT id, file_path, last_used FROM config_files ORDER BY last_used DESC")
        configs = cursor.fetchall()
        for config in configs:
            item = QListWidgetItem(f"{config[1]} (最后使用: {config[2]})")
            item.setData(Qt.UserRole, config[0])  # 存储配置ID
            self.config_list.addItem(item)
    
    def _load_settings(self):
        """加载设置"""
        try:
            # 加载复选项
            self.require_password_close.setChecked(self._settings_get_bool("require_password_close", False))
            self.enable_data_transfer_app_file_log_checkbox.setChecked(
                self._settings_get_bool(SETTINGS_ENABLE_DATA_TRANSFER_APP_FILE_LOG, False)
            )
            self.autostart_enabled.setChecked(self._settings_get_bool("autostart_enabled", False))
            self.autostart_minimize.setChecked(self._settings_get_bool("autostart_minimize", False))
            self.auto_login_checkbox.setChecked(self._settings_get_bool("auto_login", False))

            # 加载数值项
            self.max_concurrent_tasks_spin.setValue(self._settings_get_int("max_concurrent_tasks", 1))
            self.transfer_copy_buffer_kb_spin.setValue(
                self._settings_get_int("transfer_copy_buffer_kb", int(DEFAULT_TRANSFER_COPY_BUFFER_KB))
            )
            self.transfer_progress_emit_ms_spin.setValue(
                self._settings_get_int("transfer_progress_emit_ms", int(DEFAULT_TRANSFER_PROGRESS_EMIT_MS))
            )
            self.transfer_parallel_files_spin.setValue(
                self._settings_get_int("transfer_parallel_files", int(DEFAULT_TRANSFER_PARALLEL_FILES))
            )
            self.transfer_logs_max_rows_spin.setValue(self._settings_get_int("transfer_logs_max_rows", int(TRANSFER_LOGS_MAX_ROWS)))
            self.ui_log_max_lines_spin.setValue(self._settings_get_int("ui_log_max_lines", int(UI_REALTIME_LOG_MAX_LINES)))
            self.ui_log_flush_interval_ms_spin.setValue(self._settings_get_int("ui_log_flush_interval_ms", int(UI_LOG_FLUSH_INTERVAL_MS)))
            self.realtime_pending_max_files_spin.setValue(self._settings_get_int("realtime_pending_max_files", int(REALTIME_PENDING_MAX_FILES_PER_TASK)))
            self.realtime_seen_max_keys_spin.setValue(self._settings_get_int("realtime_seen_max_keys", int(REALTIME_SEEN_MAX_KEYS_PER_TASK)))
            self.update_source_path_edit.setText(self._settings_get_str("update_source_path", ""))
            self.realtime_debounce_ms_spin.setValue(self._settings_get_int("realtime_debounce_ms", 500))
            self.realtime_stable_seconds_spin.setValue(self._settings_get_int("realtime_stable_seconds", 2))
            self.missing_check_interval_sec_spin.setValue(self._settings_get_int("missing_check_interval_sec", 300))
            mode = self._settings_get_str("missing_fill_mode", "按文件数量")
            idx = self.missing_fill_mode_combo.findText(mode)
            self.missing_fill_mode_combo.setCurrentIndex(idx if idx >= 0 else 0)
            self.pre_fill_kill_processes_edit.setText(self._settings_get_str("pre_fill_kill_processes", ""))
            self._sync_transfer_perf_preset_ui()
        except Exception as e:
            logger.warning("_load_settings 异常（已忽略）: %s", e)
    
    def _transfer_perf_current_values(self):
        return {
            "max_concurrent_tasks": self.max_concurrent_tasks_spin.value(),
            "transfer_copy_buffer_kb": self.transfer_copy_buffer_kb_spin.value(),
            "transfer_progress_emit_ms": self.transfer_progress_emit_ms_spin.value(),
            "transfer_parallel_files": self.transfer_parallel_files_spin.value(),
            "realtime_stable_seconds": self.realtime_stable_seconds_spin.value(),
        }

    def _update_transfer_perf_summary_label(self):
        v = self._transfer_perf_current_values()
        self.transfer_perf_preset_summary.setText(
            "当前：并行 {parallel} | 块 {buf} KB | 节流 {emit} ms | 稳定 {stable} s | 最大同时运行 {maxc}".format(
                parallel=v["transfer_parallel_files"],
                buf=v["transfer_copy_buffer_kb"],
                emit=v["transfer_progress_emit_ms"],
                stable=v["realtime_stable_seconds"],
                maxc=v["max_concurrent_tasks"],
            )
        )

    def _update_transfer_perf_hint(self, preset_id):
        if preset_id == "custom":
            self.transfer_perf_preset_hint.setText(
                "自定义：可在下方「性能详细参数」中逐项调整；修改后将保持自定义。"
            )
            return
        p = TRANSFER_PERF_PRESETS.get(preset_id)
        if p:
            self.transfer_perf_preset_hint.setText(p.get("hint", ""))

    def _transfer_perf_set_preset_radio(self, preset_id):
        rb = self._transfer_perf_preset_radios.get(preset_id)
        if rb is None:
            return
        rb.blockSignals(True)
        rb.setChecked(True)
        rb.blockSignals(False)

    def _apply_transfer_perf_preset(self, preset_id, save=True):
        if preset_id == "custom":
            self._update_transfer_perf_hint("custom")
            self._update_transfer_perf_summary_label()
            return
        preset = TRANSFER_PERF_PRESETS.get(preset_id)
        if not preset:
            return
        self._applying_transfer_perf_preset = True
        try:
            self.max_concurrent_tasks_spin.setValue(int(preset["max_concurrent_tasks"]))
            self.transfer_copy_buffer_kb_spin.setValue(int(preset["transfer_copy_buffer_kb"]))
            self.transfer_progress_emit_ms_spin.setValue(int(preset["transfer_progress_emit_ms"]))
            self.transfer_parallel_files_spin.setValue(int(preset["transfer_parallel_files"]))
            self.realtime_stable_seconds_spin.setValue(int(preset["realtime_stable_seconds"]))
        finally:
            self._applying_transfer_perf_preset = False
        self._update_transfer_perf_hint(preset_id)
        self._update_transfer_perf_summary_label()
        if save:
            self._settings_set_str(SETTINGS_TRANSFER_PERF_PRESET, preset_id)
            self._save_settings(0)

    def _on_transfer_perf_preset_selected(self, preset_id):
        if preset_id == "custom":
            self._update_transfer_perf_hint("custom")
            self._update_transfer_perf_summary_label()
            self._settings_set_str(SETTINGS_TRANSFER_PERF_PRESET, "custom")
            return
        self._apply_transfer_perf_preset(preset_id, save=True)

    def _on_transfer_perf_detail_changed(self, _value=None):
        if getattr(self, "_applying_transfer_perf_preset", False):
            self._save_settings(0)
            return
        self._transfer_perf_set_preset_radio("custom")
        self._update_transfer_perf_hint("custom")
        self._update_transfer_perf_summary_label()
        self._settings_set_str(SETTINGS_TRANSFER_PERF_PRESET, "custom")
        self._save_settings(0)

    def _sync_transfer_perf_preset_ui(self):
        """加载设置后：按数值匹配档位并刷新摘要。"""
        try:
            values = self._transfer_perf_current_values()
            detected = _detect_transfer_perf_preset(values)
            stored = (self._settings_get_str(SETTINGS_TRANSFER_PERF_PRESET, "") or "").strip()
            if detected != "custom":
                preset_id = detected
            elif stored in TRANSFER_PERF_PRESETS:
                preset_id = stored
            else:
                preset_id = "custom"
            self._transfer_perf_set_preset_radio(preset_id)
            self._update_transfer_perf_hint(preset_id)
            self._update_transfer_perf_summary_label()
        except Exception as e:
            logger.warning("_sync_transfer_perf_preset_ui 失败（已忽略）: %s", e)
    
    def _save_settings(self, state):
        """保存设置"""
        try:
            self._settings_set_bool("require_password_close", self.require_password_close.isChecked())
            self._settings_set_bool(SETTINGS_ENABLE_DATA_TRANSFER_APP_FILE_LOG, self.enable_data_transfer_app_file_log_checkbox.isChecked())
            self._settings_set_bool("autostart_minimize", self.autostart_minimize.isChecked())
            self._settings_set_bool("auto_login", self.auto_login_checkbox.isChecked())

            self._settings_set_int("max_concurrent_tasks", self.max_concurrent_tasks_spin.value())
            self._settings_set_int("transfer_copy_buffer_kb", self.transfer_copy_buffer_kb_spin.value())
            self._settings_set_int("transfer_progress_emit_ms", self.transfer_progress_emit_ms_spin.value())
            self._settings_set_int("transfer_parallel_files", self.transfer_parallel_files_spin.value())
            self._settings_set_int("transfer_logs_max_rows", self.transfer_logs_max_rows_spin.value())
            self._settings_set_int("ui_log_max_lines", self.ui_log_max_lines_spin.value())
            self._settings_set_int("ui_log_flush_interval_ms", self.ui_log_flush_interval_ms_spin.value())
            self._settings_set_int("realtime_pending_max_files", self.realtime_pending_max_files_spin.value())
            self._settings_set_int("realtime_seen_max_keys", self.realtime_seen_max_keys_spin.value())
            self._settings_set_str("update_source_path", self.update_source_path_edit.text().strip())
            self._settings_set_int("realtime_debounce_ms", self.realtime_debounce_ms_spin.value())
            self._settings_set_int("realtime_stable_seconds", self.realtime_stable_seconds_spin.value())
            self._settings_set_int("missing_check_interval_sec", self.missing_check_interval_sec_spin.value())
            self._settings_set_str("missing_fill_mode", self.missing_fill_mode_combo.currentText())
            self._settings_set_str("pre_fill_kill_processes", self.pre_fill_kill_processes_edit.text().strip())
            pid = "custom"
            for k, rb in getattr(self, "_transfer_perf_preset_radios", {}).items():
                if rb.isChecked():
                    pid = k
                    break
            self._settings_set_str(SETTINGS_TRANSFER_PERF_PRESET, pid)
        except Exception as e:
            logger.warning("_save_settings 异常（已忽略）: %s", e)

        # 日志文件开关：按需动态启用/禁用（默认保持关闭，避免长期占用空间）
        try:
            self._apply_data_transfer_app_file_logging()
        except Exception:
            pass

        # 可能影响缺失补充定时器
        try:
            self._setup_missing_fill_timer()
        except Exception:
            pass

        # UI 日志参数变更：立即应用最大行数（节流间隔会在下一次 log 时生效）
        try:
            if hasattr(self, "log_text_edit") and self.log_text_edit is not None:
                ml = int(self._settings_get_int("ui_log_max_lines", int(UI_REALTIME_LOG_MAX_LINES)))
                ml = max(200, min(50000, ml))
                self.log_text_edit.document().setMaximumBlockCount(ml)
        except Exception:
            pass

    def _setup_missing_fill_timer(self):
        """按设置启动/更新缺失补充定时器。"""
        try:
            interval_sec = self._settings_get_int("missing_check_interval_sec", 300)
            if interval_sec <= 0:
                if self._missing_timer:
                    self._missing_timer.stop()
                return
            if self._missing_timer is None:
                self._missing_timer = QTimer(self)
                self._missing_timer.timeout.connect(self._missing_fill_tick)
            self._missing_timer.start(int(max(5, interval_sec) * 1000))
        except Exception as e:
            logger.warning("_setup_missing_fill_timer 失败（已忽略）: %s", e)

    def _setup_realtime_monitor_timer(self):
        """按设置启动/更新实时文件监控定时器（稳定优先：失败降级不影响主流程）。"""
        try:
            interval_sec = self._settings_get_int("realtime_monitor_interval_sec", 2)
            interval_sec = max(1, int(interval_sec or 2))
            if self._realtime_timer is None:
                self._realtime_timer = QTimer(self)
                self._realtime_timer.timeout.connect(self._realtime_monitor_tick)
            self._realtime_timer.stop()
            self._realtime_timer.start(interval_sec * 1000)
        except Exception as e:
            logger.warning("_setup_realtime_monitor_timer 失败（已忽略）: %s", e)

    def _realtime_monitor_tick(self):
        """轮询扫描源端，发现新文件后立即传送（按任务开关 enable_realtime_monitor）。
        每次触发只扫描一个任务（轮转），避免多任务全目录 walk 阻塞 UI 导致「未响应」。"""
        try:
            if getattr(self, "_db_maintenance_in_progress", False):
                return
            conn = self._get_db_connection()
            if conn is None:
                return
            cur = conn.cursor()
            cur.execute(
                """SELECT id, name, source_path, destination_path, file_filter, date_filter,
                          start_date_filter, end_date_filter, duplicate_handling, copy_mode,
                          delete_source_after_transfer
                   FROM tasks WHERE is_enabled = 1 AND enable_realtime_monitor = 1"""
            )
            tasks = cur.fetchall()
            if not tasks:
                return

            # 每次 tick 只扫描一个任务（轮转），避免 N 个任务 × 全目录 walk 卡死 UI 线程
            valid_rows = []
            for row in tasks:
                tid, tname, src, dst, ff, df_days, sd, ed, dup, copy_mode, del_src = row
                try:
                    tid = int(tid)
                except Exception:
                    continue
                if not src or not dst:
                    continue
                if not os.path.exists(src):
                    continue
                valid_rows.append(row)

            if not valid_rows:
                return

            idx = int(getattr(self, "_realtime_rr_index", 0)) % len(valid_rows)
            self._realtime_rr_index = idx + 1
            tid, tname, src, dst, ff, df_days, sd, ed, dup, copy_mode, del_src = valid_rows[idx]
            try:
                tid = int(tid)
            except Exception:
                return

            running_ids = {int(w.task_id) for w in self.running_workers if hasattr(w, "task_id")}
            debounce_ms = self._settings_get_int("realtime_debounce_ms", 500)
            stable_sec = self._settings_get_int("realtime_stable_seconds", 2)
            cmp_timeout = self._settings_get_int("content_compare_timeout_sec", 20)
            sample_kb = self._settings_get_int("content_compare_sample_kb", 64)

            seen = self._realtime_seen.setdefault(tid, set())
            pending = self._realtime_pending.setdefault(tid, [])
            try:
                seen_limit = int(self._settings_get_int("realtime_seen_max_keys", int(REALTIME_SEEN_MAX_KEYS_PER_TASK)))
                pending_limit = int(self._settings_get_int("realtime_pending_max_files", int(REALTIME_PENDING_MAX_FILES_PER_TASK)))
                seen_limit = max(1000, min(200000, seen_limit))
                pending_limit = max(200, min(100000, pending_limit))
                if len(seen) > seen_limit:
                    seen.clear()
                if len(pending) > pending_limit:
                    del pending[: max(0, len(pending) - pending_limit)]
            except Exception:
                pass

            try:
                w = TransferWorker(
                    tid,
                    src,
                    dst,
                    ff,
                    int(df_days) if df_days is not None else -1,
                    sd,
                    ed,
                    dup,
                    copy_mode or "keep_structure",
                    del_src or 0,
                    cmp_timeout,
                    sample_kb,
                    debounce_ms,
                    stable_sec,
                    None,
                )
                candidates = w._get_files_to_transfer()
            except Exception:
                candidates = []

            new_files = []
            for fp in candidates:
                try:
                    st = os.stat(fp)
                    key = (fp, int(st.st_size), int(st.st_mtime))
                except Exception:
                    key = (fp, 0, 0)
                if key in seen:
                    continue
                seen.add(key)
                new_files.append(fp)

            if not new_files:
                return

            if tid in running_ids:
                pending.extend(new_files)
                try:
                    limit = int(self._settings_get_int("realtime_pending_max_files", int(REALTIME_PENDING_MAX_FILES_PER_TASK)))
                    limit = max(200, min(100000, limit))
                    if limit > 0 and len(pending) > limit:
                        del pending[: len(pending) - limit]
                except Exception:
                    pass
                return

            if pending:
                new_files = pending + new_files
                pending.clear()

            self._start_realtime_worker(
                task_id=tid,
                task_name=str(tname or ""),
                source_path=src,
                destination_path=dst,
                file_filter=ff,
                date_filter_days=int(df_days) if df_days is not None else -1,
                start_date_filter=sd,
                end_date_filter=ed,
                duplicate_handling=dup,
                copy_mode=copy_mode or "keep_structure",
                delete_source_after_transfer=del_src or 0,
                override_files=new_files,
                debounce_ms=debounce_ms,
                stable_sec=stable_sec,
                cmp_timeout=cmp_timeout,
                sample_kb=sample_kb,
            )
        except Exception as e:
            logger.warning("_realtime_monitor_tick 异常（已忽略）: %s", e)

    def _start_realtime_worker(
        self,
        task_id,
        task_name,
        source_path,
        destination_path,
        file_filter,
        date_filter_days,
        start_date_filter,
        end_date_filter,
        duplicate_handling,
        copy_mode,
        delete_source_after_transfer,
        override_files,
        debounce_ms,
        stable_sec,
        cmp_timeout,
        sample_kb,
    ):
        """启动一个“实时监控触发”的 worker（只传指定文件列表）。"""
        try:
            if getattr(self, "_db_maintenance_in_progress", False):
                return
            worker = TransferWorker(
                int(task_id),
                source_path,
                destination_path,
                file_filter,
                int(date_filter_days) if date_filter_days is not None else -1,
                start_date_filter,
                end_date_filter,
                duplicate_handling,
                copy_mode or "keep_structure",
                delete_source_after_transfer or 0,
                cmp_timeout,
                sample_kb,
                debounce_ms,
                stable_sec,
                list(override_files) if override_files else None,
                **self._transfer_perf_kwargs(),
            )
            if self.task_model:
                self.task_model.set_task_progress(int(task_id), f"实时监控: {len(override_files)} 个")
            self.log(f"任务 '{task_name}' (ID: {task_id}) 实时监控触发：{len(override_files)} 个文件")
            self._start_transfer_worker(worker)
        except Exception as e:
            logger.warning("_start_realtime_worker 失败（已忽略）: %s", e)

    def _kill_processes_before_fill(self):
        """补充前关闭程序：按进程名执行 taskkill（失败忽略）。"""
        try:
            names = self._settings_get_str("pre_fill_kill_processes", "").strip()
            if not names:
                return
            proc_list = [x.strip() for x in names.split(";") if x.strip()]
            for p in proc_list:
                try:
                    subprocess.run(["taskkill", "/F", "/T", "/IM", p], capture_output=True, text=True, timeout=10)
                except Exception:
                    continue
        except Exception:
            pass

    def _missing_fill_tick(self):
        """周期检查目标缺失并补充（稳定优先：只在无运行中的同任务时触发）。
        每次触发只处理一个任务（轮转），减轻主线程长时间占用。"""
        try:
            if getattr(self, "_db_maintenance_in_progress", False):
                return
            # 仅 Windows / 本地路径场景更常用；其它平台不阻塞但也不做
            if sys.platform != "win32":
                return

            mode = self._settings_get_str("missing_fill_mode", "按文件数量")
            interval_sec = self._settings_get_int("missing_check_interval_sec", 300)

            conn = self._get_db_connection()
            if conn is None:
                return
            cur = conn.cursor()
            cur.execute(
                """SELECT id, name, source_path, destination_path, file_filter, date_filter,
                          start_date_filter, end_date_filter, duplicate_handling, copy_mode,
                          delete_source_after_transfer, enable_realtime_monitor, enable_missing_fill, is_enabled
                   FROM tasks WHERE is_enabled = 1 AND enable_missing_fill = 1"""
            )
            tasks = cur.fetchall()
            if not tasks:
                return

            running_ids = {int(w.task_id) for w in self.running_workers if hasattr(w, "task_id")}

            eligible = []
            for tid, tname, src, dst, ff, df_days, sd, ed, dup, copy_mode, del_src, rt_mon, miss_fill, is_enabled in tasks:
                if int(tid) in running_ids:
                    continue
                if not src or not dst:
                    continue
                if str(dst).lower().startswith("ftp:") or str(dst).lower().startswith("ftps:"):
                    continue
                if not os.path.exists(src) or not os.path.exists(dst):
                    continue
                eligible.append(
                    (tid, tname, src, dst, ff, df_days, sd, ed, dup, copy_mode, del_src)
                )

            if not eligible:
                return

            ei = int(getattr(self, "_missing_fill_rr_index", 0)) % len(eligible)
            self._missing_fill_rr_index = ei + 1
            tid, tname, src, dst, ff, df_days, sd, ed, dup, copy_mode, del_src = eligible[ei]

            # 源侧枚举 + 筛选（不读 transfer_progress）；再与目标 exists 求交得到缺失列表
            try:
                debounce_ms = self._settings_get_int("realtime_debounce_ms", 500)
                stable_sec = self._settings_get_int("realtime_stable_seconds", 2)
                cmp_timeout = self._settings_get_int("content_compare_timeout_sec", 20)
                sample_kb = self._settings_get_int("content_compare_sample_kb", 64)
                w = TransferWorker(
                    int(tid),
                    src,
                    dst,
                    ff,
                    int(df_days) if df_days is not None else -1,
                    sd,
                    ed,
                    dup,
                    copy_mode or "keep_structure",
                    del_src or 0,
                    cmp_timeout,
                    sample_kb,
                    debounce_ms,
                    stable_sec,
                    None,
                )
                candidates = w._list_source_files_for_missing_fill()
            except Exception:
                candidates = []

            if not candidates:
                return

            missing = []
            now = time.time()
            for fp in candidates:
                try:
                    dest_fp = w._compute_dest_path_for_file(fp)
                except Exception:
                    dest_fp = os.path.join(dst, os.path.basename(fp))

                try:
                    rel_key = os.path.relpath(dest_fp, dst).replace("\\", "/")
                except Exception:
                    rel_key = os.path.basename(dest_fp)

                if os.path.exists(dest_fp):
                    self._missing_first_seen.pop((int(tid), rel_key), None)
                    continue
                missing.append(fp)
                self._missing_first_seen.setdefault((int(tid), rel_key), now)

            if not missing:
                return

            if mode == "按时间":
                ready = []
                for fp in missing:
                    try:
                        dest_fp = w._compute_dest_path_for_file(fp)
                    except Exception:
                        dest_fp = os.path.join(dst, os.path.basename(fp))
                    try:
                        rel_key = os.path.relpath(dest_fp, dst).replace("\\", "/")
                    except Exception:
                        rel_key = os.path.basename(dest_fp)
                    first = self._missing_first_seen.get((int(tid), rel_key), now)
                    if (now - first) >= max(5, interval_sec):
                        ready.append(fp)
                missing = ready
                if not missing:
                    return

            self._kill_processes_before_fill()

            debounce_ms = self._settings_get_int("realtime_debounce_ms", 500)
            stable_sec = self._settings_get_int("realtime_stable_seconds", 2)
            cmp_timeout = self._settings_get_int("content_compare_timeout_sec", 20)
            sample_kb = self._settings_get_int("content_compare_sample_kb", 64)
            worker = TransferWorker(
                int(tid),
                src,
                dst,
                ff,
                int(df_days) if df_days is not None else -1,
                sd,
                ed,
                dup,
                copy_mode or "keep_structure",
                del_src or 0,
                cmp_timeout,
                sample_kb,
                debounce_ms,
                stable_sec,
                missing,
                **self._transfer_perf_kwargs(),
            )
            if self.task_model:
                self.task_model.set_task_progress(int(tid), f"补充缺失: {len(missing)} 个")
            self.log(f"任务 '{tname}' (ID: {tid}) 目标缺失补充启动：{len(missing)} 个")
            self._start_transfer_worker(worker)
        except Exception as e:
            logger.warning("_missing_fill_tick 异常（已忽略）: %s", e)

    def _settings_get_str(self, key, default=""):
        try:
            conn = self._get_db_connection()
            if conn is None:
                return default
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM settings WHERE key=?", (key,))
            row = cursor.fetchone()
            return default if not row or row[0] is None else str(row[0])
        except Exception:
            return default

    def _settings_get_int(self, key, default=0):
        try:
            return int(self._settings_get_str(key, str(default)))
        except Exception:
            return default

    def _transfer_perf_kwargs(self):
        """从设置读取传送性能参数，供 TransferWorker 使用。"""
        return {
            "copy_buffer_kb": max(
                64,
                min(
                    8192,
                    self._settings_get_int(
                        "transfer_copy_buffer_kb", int(DEFAULT_TRANSFER_COPY_BUFFER_KB)
                    ),
                ),
            ),
            "progress_emit_interval_ms": max(
                100,
                min(
                    2000,
                    self._settings_get_int(
                        "transfer_progress_emit_ms", int(DEFAULT_TRANSFER_PROGRESS_EMIT_MS)
                    ),
                ),
            ),
            "parallel_files": max(
                1,
                min(
                    4,
                    self._settings_get_int(
                        "transfer_parallel_files", int(DEFAULT_TRANSFER_PARALLEL_FILES)
                    ),
                ),
            ),
        }

    def _count_running_workers(self):
        """统计仍在运行的传送线程（并剔除已结束的引用）。"""
        alive = []
        for w in self.running_workers:
            try:
                if w is not None and w.isRunning():
                    alive.append(w)
            except Exception:
                pass
        self.running_workers = alive
        return len(alive)

    def _start_transfer_worker(self, worker):
        """连接信号并启动 worker；超过最大同时运行数则入队。"""
        worker.progress.connect(self.update_task_progress)
        worker.finished_signal.connect(self.on_task_finished)
        worker.log_signal.connect(self.log)
        max_c = max(1, self._settings_get_int("max_concurrent_tasks", 1))
        tid = int(worker.task_id)
        if self._count_running_workers() >= max_c:
            self._transfer_worker_queue.append(worker)
            if self.task_model:
                self.task_model.set_task_progress(tid, "排队中...")
            self.log(
                f"任务 {worker.task_id} 已排队（最大同时运行 {max_c}，当前已满）"
            )
            self._filter_tasks_by_upload_status()
            return False
        self.running_workers.append(worker)
        if self.task_model:
            self.task_model.set_task_progress(tid, "运行中...")
        worker.start()
        self._filter_tasks_by_upload_status()
        return True

    def _try_start_queued_transfer_workers(self):
        """有空闲槽位时启动排队中的 worker。"""
        if not self._transfer_worker_queue:
            return
        max_c = max(1, self._settings_get_int("max_concurrent_tasks", 1))
        while self._transfer_worker_queue and self._count_running_workers() < max_c:
            w = self._transfer_worker_queue.pop(0)
            self.running_workers.append(w)
            if self.task_model:
                self.task_model.set_task_progress(int(w.task_id), "运行中...")
            w.start()
            self.log(f"任务 {w.task_id} 从队列启动")
        self._filter_tasks_by_upload_status()

    def _settings_get_bool(self, key, default=False):
        v = self._settings_get_str(key, "1" if default else "0")
        return str(v).strip() in ("1", "true", "True", "yes", "on")

    def _settings_set_str(self, key, value):
        try:
            conn = self._get_db_connection()
            if conn is None:
                return
            cursor = conn.cursor()
            cursor.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))
            conn.commit()
        except Exception as e:
            logger.warning("_settings_set_str 失败: %s", e)

    def _settings_set_int(self, key, value):
        self._settings_set_str(key, int(value))

    def _settings_set_bool(self, key, value):
        self._settings_set_str(key, "1" if bool(value) else "0")

    def _update_current_config_display(self):
        """刷新当前配置文件显示（对齐参考图）。"""
        try:
            if hasattr(self, "current_config_label"):
                self.current_config_label.setText(self.current_config_file or "无")
        except Exception as e:
            logger.debug("_update_current_config_display: %s", e)

    def _network_config_secret(self):
        seed = "DATA-UPLOAD|network-path|" + (os.environ.get("COMPUTERNAME") or "") + "|" + (os.environ.get("USERNAME") or "")
        return hashlib.sha256(seed.encode("utf-8", errors="ignore")).digest()

    def _obfuscate_text(self, plain):
        if plain is None:
            return ""
        data = plain.encode("utf-8", errors="ignore")
        key = self._network_config_secret()
        out = bytes([b ^ key[i % len(key)] for i, b in enumerate(data)])
        return base64.b64encode(out).decode("ascii")

    def _deobfuscate_text(self, obf):
        if not obf:
            return ""
        try:
            data = base64.b64decode(obf.encode("ascii"), validate=False)
            key = self._network_config_secret()
            out = bytes([b ^ key[i % len(key)] for i, b in enumerate(data)])
            return out.decode("utf-8", errors="ignore")
        except Exception:
            return ""

    def _get_network_config_path(self):
        """优先程序目录，失败则降级到用户目录。"""
        fname = "network_path_config.json"
        try:
            base_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
            return os.path.join(base_dir, fname)
        except Exception:
            return os.path.join(os.path.expanduser("~"), fname)

    def _load_network_path_config(self):
        """启动/进入设置页时自动加载网络路径配置（失败可降级）。"""
        try:
            path = self._get_network_config_path()
            if not os.path.exists(path):
                return
            with open(path, "r", encoding="utf-8") as f:
                obj = json.load(f)
            username = str(obj.get("username", "") or "")
            password = self._deobfuscate_text(str(obj.get("password", "") or ""))
            if hasattr(self, "net_username_edit"):
                self.net_username_edit.setText(username)
            if hasattr(self, "net_password_edit"):
                self.net_password_edit.setText(password)
        except Exception as e:
            logger.warning("_load_network_path_config 失败（已忽略）: %s", e)

    def _migrate_legacy_network_config_to_credentials_if_needed(self):
        """兼容旧版：若存在 network_path_config.json 且 storage_credentials 为空，则迁移为一条 smb 默认凭据。"""
        try:
            conn = self._get_db_connection()
            if conn is None:
                return
            cur = conn.cursor()
            cur.execute("SELECT COUNT(1) FROM storage_credentials")
            n = int(cur.fetchone()[0] or 0)
            if n > 0:
                return

            # 读取旧配置（优先控件，其次文件）
            username = ""
            password = ""
            try:
                if hasattr(self, "net_username_edit"):
                    username = (self.net_username_edit.text() or "").strip()
                if hasattr(self, "net_password_edit"):
                    password = (self.net_password_edit.text() or "").strip()
            except Exception:
                pass
            if not username and not password:
                try:
                    path = self._get_network_config_path()
                    if os.path.exists(path):
                        with open(path, "r", encoding="utf-8") as f:
                            obj = json.load(f)
                        username = str(obj.get("username", "") or "").strip()
                        password = self._deobfuscate_text(str(obj.get("password", "") or "")).strip()
                except Exception:
                    pass

            if not username and not password:
                return

            pw_obf = self._obfuscate_text(password)
            cur.execute(
                """INSERT INTO storage_credentials
                   (name,protocol,host,share,base_path,username,password_obf,extra_json,priority,enabled)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                ("旧版网络路径默认账号(迁移)", "smb", "", "", "", username, pw_obf, "", 999, 1),
            )
            conn.commit()

            # 刷新表格显示
            try:
                self._load_credentials_table()
            except Exception:
                pass
        except Exception:
            raise

    def _save_network_path_config(self):
        """保存网络路径配置到程序目录（失败则降级到用户目录）。"""
        try:
            obj = {
                "username": self.net_username_edit.text().strip() if hasattr(self, "net_username_edit") else "",
                "password": self._obfuscate_text(self.net_password_edit.text() if hasattr(self, "net_password_edit") else ""),
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            path = self._get_network_config_path()
            try:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(obj, f, ensure_ascii=False, indent=2)
            except Exception:
                path = os.path.join(os.path.expanduser("~"), "network_path_config.json")
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(obj, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.warning("_save_network_path_config 失败（已忽略）: %s", e)

    def import_network_config_from_file(self):
        """从文件导入网络路径访问配置。"""
        try:
            file_path, _ = QFileDialog.getOpenFileName(self, "导入网络路径配置", "", "JSON 文件 (*.json);;所有文件 (*.*)")
            if not file_path:
                return
            with open(file_path, "r", encoding="utf-8") as f:
                obj = json.load(f)
            username = str(obj.get("username", "") or "")
            password = self._deobfuscate_text(str(obj.get("password", "") or ""))
            self.net_username_edit.setText(username)
            self.net_password_edit.setText(password)
            self._save_network_path_config()
            QMessageBox.information(self, "成功", "已导入并保存网络路径配置。")
        except Exception as e:
            QMessageBox.critical(self, "导入失败", str(e))

    def export_network_config_to_file(self):
        """导出网络路径访问配置到文件。"""
        try:
            file_path, _ = QFileDialog.getSaveFileName(self, "导出网络路径配置", "", "JSON 文件 (*.json);;所有文件 (*.*)")
            if not file_path:
                return
            if not file_path.lower().endswith(".json"):
                file_path += ".json"
            obj = {
                "username": self.net_username_edit.text().strip(),
                "password": self._obfuscate_text(self.net_password_edit.text()),
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(obj, f, ensure_ascii=False, indent=2)
            QMessageBox.information(self, "导出完成", f"已导出至:\n{file_path}")
        except Exception as e:
            QMessageBox.critical(self, "导出失败", str(e))

    def _get_credentials_config_path(self):
        fname = "storage_credentials.json"
        try:
            base_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
            return os.path.join(base_dir, fname)
        except Exception:
            return os.path.join(os.path.expanduser("~"), fname)

    def _credentials_row_from_db(self, r):
        """r: (id,name,protocol,host,share,base_path,username,password_obf,extra_json,priority,enabled)"""
        rid, name, protocol, host, share, base_path, username, password_obf, extra_json, priority, enabled = r
        pw_plain = self._deobfuscate_text(password_obf or "")
        return {
            "id": rid,
            "name": name or "",
            "protocol": (protocol or "smb").strip(),
            "host": host or "",
            "share": share or "",
            "base_path": base_path or "",
            "username": username or "",
            "password": pw_plain,
            "extra_json": extra_json or "",
            "priority": int(priority) if priority is not None else 100,
            "enabled": 1 if int(enabled or 0) else 0,
        }

    def _load_credentials_table(self):
        if not hasattr(self, "cred_table") or self.cred_table is None:
            return
        conn = self._get_db_connection()
        if conn is None:
            return
        cur = conn.cursor()
        cur.execute(
            """SELECT id,name,protocol,host,share,base_path,username,password_obf,extra_json,priority,enabled
               FROM storage_credentials ORDER BY priority ASC, id ASC"""
        )
        rows = cur.fetchall()
        self.cred_table.setRowCount(0)
        for r in rows:
            d = self._credentials_row_from_db(r)
            self._credentials_append_row_dict(d)

    def _credentials_append_row_dict(self, d):
        r = self.cred_table.rowCount()
        self.cred_table.insertRow(r)

        def _set_password_widget(row: int, col: int, password_plain: str):
            """密码列：默认不显示明文，点击按钮切换显示/隐藏。"""
            try:
                wrap = QWidget()
                lay = QHBoxLayout(wrap)
                lay.setContentsMargins(0, 0, 0, 0)
                lay.setSpacing(4)

                edit = QLineEdit()
                edit.setText(password_plain or "")
                edit.setEchoMode(QLineEdit.Password)
                edit.setPlaceholderText("（点击右侧显示）")

                btn = QToolButton()
                btn.setText("显示")
                btn.setToolTip("显示/隐藏密码")
                btn.setCheckable(True)
                btn.setChecked(False)
                btn.setFixedWidth(44)

                def _toggle(checked: bool):
                    try:
                        edit.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
                        btn.setText("隐藏" if checked else "显示")
                    except Exception:
                        pass

                btn.toggled.connect(_toggle)

                lay.addWidget(edit, 1)
                lay.addWidget(btn, 0)
                self.cred_table.setCellWidget(row, col, wrap)
            except Exception:
                # 兜底：异常时退回为普通单元格（避免影响主流程）
                it = QTableWidgetItem(str(password_plain or ""))
                self.cred_table.setItem(row, col, it)

        def _set(c, text):
            it = QTableWidgetItem(str(text))
            self.cred_table.setItem(r, c, it)

        _set(0, d.get("name", ""))
        # 协议：下拉可选，避免手填出错
        proto = (d.get("protocol", "smb") or "smb").strip().lower()
        combo = QComboBox()
        combo.addItems(["smb", "ftp", "ftps", "s3(占位)", "webdav(占位)", "other"])
        # 允许历史数据：unc/share/lan 统一映射为 smb
        if proto in ("unc", "share", "lan"):
            proto = "smb"
        idx = combo.findText(proto)
        combo.setCurrentIndex(idx if idx >= 0 else 0)
        # 协议变化时，若该行还在使用示例文本，则自动切换示例用法
        try:
            combo.currentIndexChanged.connect(lambda _=None, row=r: self._credentials_apply_default_hints_by_protocol(row))
        except Exception:
            pass
        self.cred_table.setCellWidget(r, 1, combo)
        _set(2, d.get("host", ""))
        _set(3, d.get("share", ""))
        _set(4, d.get("base_path", ""))
        _set(5, d.get("username", ""))
        _set_password_widget(r, 6, d.get("password", ""))
        _set(7, d.get("priority", 100))
        _set(8, "1" if int(d.get("enabled", 1) or 0) else "0")
        _set(9, d.get("extra_json", ""))

        # 初次插入后按协议填默认示例（仅在字段为空/示例时生效）
        try:
            self._credentials_apply_default_hints_by_protocol(r)
        except Exception:
            pass

    def _credentials_apply_default_hints_by_protocol(self, row: int):
        """根据协议为该行未填写字段填入示例提示（以“例如:”开头，保存时会自动忽略）。"""
        try:
            w = self.cred_table.cellWidget(row, 1)
            proto = (w.currentText() if isinstance(w, QComboBox) else "smb") or "smb"
            proto = proto.strip().lower()

            def _get(c):
                it = self.cred_table.item(row, c)
                return (it.text() if it is not None else "").strip()

            def _set_if_empty_or_hint(c, val):
                cur = _get(c)
                if (not cur) or cur.startswith("例如:") or cur.startswith("例如："):
                    self.cred_table.setItem(row, c, QTableWidgetItem(val))

            if proto == "smb":
                _set_if_empty_or_hint(2, "例如: 172.30.62.250")
                _set_if_empty_or_hint(3, "例如: 数据备份请勿删除")
                _set_if_empty_or_hint(4, "例如: 子目录A\\子目录B (可留空)")
                _set_if_empty_or_hint(5, "例如: DOMAIN\\user 或 user")
                _set_if_empty_or_hint(9, "例如: {}")
            elif proto in ("ftp", "ftps"):
                _set_if_empty_or_hint(2, "例如: ftp.example.com")
                _set_if_empty_or_hint(3, "例如: /upload (可留空)")
                _set_if_empty_or_hint(4, "例如: /子目录 (可留空)")
                _set_if_empty_or_hint(5, "例如: 用户名 或 anonymous")
                if proto == "ftps":
                    _set_if_empty_or_hint(9, '例如: {"port":990,"timeout":20,"passive":true,"tls":true}')
                else:
                    _set_if_empty_or_hint(9, '例如: {"port":21,"timeout":20,"passive":true}')
            else:
                _set_if_empty_or_hint(2, "例如: 目标主机/服务地址")
                _set_if_empty_or_hint(3, "例如: 桶/共享名/容器名")
                _set_if_empty_or_hint(4, "例如: 路径前缀 (可留空)")
                _set_if_empty_or_hint(5, "例如: 访问密钥/用户名")
                _set_if_empty_or_hint(9, "例如: {}")
        except Exception:
            pass

    def _credentials_add_row(self):
        # 新增行默认提示（用“例如:”前缀，保存时会自动忽略这些示例值）
        self._credentials_append_row_dict(
            {
                "name": "新凭据",
                "protocol": "smb",
                "host": "例如: 172.30.62.250",
                "share": "例如: 数据备份请勿删除",
                "base_path": "例如: 子目录A\\子目录B (可留空)",
                "username": "例如: DOMAIN\\user 或 user",
                "password": "",
                "priority": 100,
                "enabled": 1,
                "extra_json": "例如: {}",
            }
        )

    def _credentials_delete_selected_rows(self):
        sel = self.cred_table.selectionModel().selectedRows()
        if not sel:
            return
        rows = sorted({ix.row() for ix in sel}, reverse=True)
        for rr in rows:
            self.cred_table.removeRow(rr)

    def _credentials_save_from_table(self):
        """将表格写入数据库（全量替换，保持简单可靠）。"""
        try:
            conn = self._get_db_connection()
            if conn is None:
                QMessageBox.warning(self, "提示", "数据库连接失败")
                return
            cur = conn.cursor()
            cur.execute("DELETE FROM storage_credentials")
            for r in range(self.cred_table.rowCount()):

                def _cell(c):
                    # 协议列使用下拉框
                    if c == 1:
                        w = self.cred_table.cellWidget(r, c)
                        if isinstance(w, QComboBox):
                            return (w.currentText() or "").strip()
                    # 密码列使用“输入框+显示按钮”控件
                    if c == 6:
                        w = self.cred_table.cellWidget(r, c)
                        if isinstance(w, QWidget):
                            le = w.findChild(QLineEdit)
                            if isinstance(le, QLineEdit):
                                return (le.text() or "").strip()
                    it = self.cred_table.item(r, c)
                    return (it.text() if it is not None else "").strip()

                def _clean_hint(s: str) -> str:
                    s = (s or "").strip()
                    if s.startswith("例如:") or s.startswith("例如：") or s.startswith("<") or s.endswith("(可留空)"):
                        # 避免把示例文本写入数据库
                        return ""
                    return s

                name = _cell(0)
                protocol = (_cell(1) or "smb").lower()
                host = _clean_hint(_cell(2))
                share = _clean_hint(_cell(3))
                base_path = _clean_hint(_cell(4))
                username = _clean_hint(_cell(5))
                password_plain = _cell(6)
                try:
                    priority = int(_cell(7) or "100")
                except Exception:
                    priority = 100
                enabled = 1 if _cell(8) in ("1", "是", "启用", "true", "True", "yes") else 0
                extra_json = _clean_hint(_cell(9))
                pw_obf = self._obfuscate_text(password_plain)
                cur.execute(
                    """INSERT INTO storage_credentials
                       (name,protocol,host,share,base_path,username,password_obf,extra_json,priority,enabled)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (name, protocol, host, share, base_path, username, pw_obf, extra_json or "", priority, enabled),
                )
            conn.commit()
            QMessageBox.information(self, "成功", "凭据已保存到数据库。")
        except Exception as e:
            QMessageBox.critical(self, "保存失败", str(e))

    def _credentials_test_connection_selected(self):
        """对选中行执行连接测试（当前主要支持 FTP/FTPS；其它协议暂提示）。"""
        try:
            sel = self.cred_table.selectionModel().selectedRows()
            if not sel:
                QMessageBox.warning(self, "提示", "请先选择要测试的凭据行。")
                return
            r = sel[0].row()

            def _cell(c):
                # 协议列下拉框
                if c == 1:
                    w = self.cred_table.cellWidget(r, c)
                    if isinstance(w, QComboBox):
                        return (w.currentText() or "").strip()
                # 密码列控件
                if c == 6:
                    w = self.cred_table.cellWidget(r, c)
                    if isinstance(w, QWidget):
                        le = w.findChild(QLineEdit)
                        if isinstance(le, QLineEdit):
                            return (le.text() or "").strip()
                it = self.cred_table.item(r, c)
                return (it.text() if it is not None else "").strip()

            protocol = (_cell(1) or "smb").lower()
            host = _cell(2)
            username = _cell(5)
            password = _cell(6)
            extra = _cell(9)
            name = _cell(0) or host or "凭据"

            if protocol in ("ftp", "ftps"):
                try:
                    import ftplib
                    import socket

                    port = 21
                    timeout = 8
                    passive = True
                    use_tls = protocol == "ftps"
                    if extra:
                        try:
                            j = json.loads(extra)
                            if isinstance(j, dict):
                                port = int(j.get("port", port) or port)
                                timeout = int(j.get("timeout", timeout) or timeout)
                                passive = bool(j.get("passive", passive))
                                use_tls = bool(j.get("tls", use_tls))
                        except Exception:
                            # 兼容用户乱填：忽略
                            pass

                    if not host:
                        QMessageBox.warning(self, "提示", "FTP 主机不能为空。")
                        return

                    socket.setdefaulttimeout(timeout)
                    if use_tls:
                        ftp = ftplib.FTP_TLS()
                    else:
                        ftp = ftplib.FTP()
                    ftp.connect(host=host, port=port, timeout=timeout)
                    ftp.login(user=username or "anonymous", passwd=password or "")
                    try:
                        if use_tls and isinstance(ftp, ftplib.FTP_TLS):
                            ftp.prot_p()
                    except Exception:
                        pass
                    try:
                        ftp.set_pasv(bool(passive))
                    except Exception:
                        pass
                    try:
                        ftp.quit()
                    except Exception:
                        try:
                            ftp.close()
                        except Exception:
                            pass

                    QMessageBox.information(
                        self,
                        "测试成功",
                        f"连接成功：{name}\n协议: {protocol}\n主机: {host}:{port}\n用户: {username or 'anonymous'}",
                    )
                    return
                except Exception as e:
                    QMessageBox.critical(self, "测试失败", f"连接失败：{name}\n原因: {e}")
                    return

            QMessageBox.information(self, "提示", f"当前仅支持测试 FTP/FTPS。\n选中协议: {protocol}")
        except Exception as e:
            QMessageBox.critical(self, "错误", str(e))

    def import_credentials_from_file(self):
        try:
            file_path, _ = QFileDialog.getOpenFileName(self, "导入存储凭据", "", "JSON 文件 (*.json);;所有文件 (*.*)")
            if not file_path:
                return
            with open(file_path, "r", encoding="utf-8") as f:
                obj = json.load(f)
            rows = obj.get("credentials") if isinstance(obj, dict) else None
            if not isinstance(rows, list):
                QMessageBox.warning(self, "格式错误", "JSON 需包含 credentials 数组")
                return
            self.cred_table.setRowCount(0)
            for row in rows:
                if not isinstance(row, dict):
                    continue
                self._credentials_append_row_dict(
                    {
                        "name": row.get("name", ""),
                        "protocol": row.get("protocol", "smb"),
                        "host": row.get("host", ""),
                        "share": row.get("share", ""),
                        "base_path": row.get("base_path", ""),
                        "username": row.get("username", ""),
                        "password": self._deobfuscate_text(str(row.get("password", "") or "")),
                        "extra_json": row.get("extra_json", "") if isinstance(row.get("extra_json", ""), str) else json.dumps(row.get("extra_json", {}), ensure_ascii=False),
                        "priority": int(row.get("priority", 100) or 100),
                        "enabled": 1 if str(row.get("enabled", 1)).strip() in ("1", "true", "True", "yes", "是") else 0,
                    }
                )
            QMessageBox.information(self, "成功", "已导入到表格，请点击「保存到数据库」生效。")
        except Exception as e:
            QMessageBox.critical(self, "导入失败", str(e))

    def export_credentials_to_file(self):
        try:
            file_path, _ = QFileDialog.getSaveFileName(self, "导出存储凭据", "", "JSON 文件 (*.json);;所有文件 (*.*)")
            if not file_path:
                return
            if not file_path.lower().endswith(".json"):
                file_path += ".json"
            creds = []
            for r in range(self.cred_table.rowCount()):

                def _cell(c):
                    # 协议列下拉框
                    if c == 1:
                        w = self.cred_table.cellWidget(r, c)
                        if isinstance(w, QComboBox):
                            return (w.currentText() or "").strip()
                    # 密码列控件
                    if c == 6:
                        w = self.cred_table.cellWidget(r, c)
                        if isinstance(w, QWidget):
                            le = w.findChild(QLineEdit)
                            if isinstance(le, QLineEdit):
                                return (le.text() or "").strip()
                    it = self.cred_table.item(r, c)
                    return (it.text() if it is not None else "").strip()

                pw_plain = _cell(6)
                creds.append(
                    {
                        "name": _cell(0),
                        "protocol": (_cell(1) or "smb").lower(),
                        "host": _cell(2),
                        "share": _cell(3),
                        "base_path": _cell(4),
                        "username": _cell(5),
                        "password": self._obfuscate_text(pw_plain),
                        "priority": _cell(7) or "100",
                        "enabled": _cell(8) or "1",
                        "extra_json": _cell(9),
                    }
                )
            obj = {"version": 1, "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "credentials": creds}
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(obj, f, ensure_ascii=False, indent=2)
            QMessageBox.information(self, "导出完成", f"已导出至:\n{file_path}")
        except Exception as e:
            QMessageBox.critical(self, "导出失败", str(e))
    
    def check_autostart_minimize(self):
        """检查是否需要在开机启动时最小化到后台"""
        try:
            autostart_minimize = self._settings_get_bool("autostart_minimize", False)
            if autostart_minimize:
                # 对齐参考：最小化到托盘常驻（若托盘不可用则降级为最小化）
                if getattr(self, "tray_icon", None) and self.tray_icon.isVisible():
                    logger.info("开机启动时最小化到托盘，隐藏窗口")
                    self.hide()
                else:
                    logger.info("托盘不可用，降级为最小化窗口")
                    self.showMinimized()
        except Exception as e:
            logger.warning("check_autostart_minimize 失败（已忽略）: %s", e)

    def _init_system_tray(self):
        """初始化系统托盘：显示/退出（托盘不可用则不启用）。"""
        try:
            if not QSystemTrayIcon.isSystemTrayAvailable():
                self.tray_icon = None
                logger.info("系统托盘不可用，跳过托盘常驻功能")
                return

            icon = self.windowIcon()
            if icon.isNull():
                icon = QApplication.style().standardIcon(QStyle.SP_ComputerIcon)

            self.tray_icon = QSystemTrayIcon(icon, self)
            self.tray_icon.setToolTip("数据传送软件")

            menu = QMenu()
            act_show = QAction("显示主界面", self)
            act_exit = QAction("退出", self)
            act_show.triggered.connect(self._tray_restore_window)
            act_exit.triggered.connect(self._tray_exit_app)
            menu.addAction(act_show)
            menu.addSeparator()
            menu.addAction(act_exit)
            self.tray_icon.setContextMenu(menu)
            self.tray_icon.activated.connect(self._on_tray_activated)
            self.tray_icon.show()
        except Exception as e:
            self.tray_icon = None
            logger.warning("_init_system_tray 失败（已降级）: %s", e)

    def _on_tray_activated(self, reason):
        try:
            if reason in (QSystemTrayIcon.DoubleClick, QSystemTrayIcon.Trigger):
                self._tray_restore_window()
        except Exception:
            pass

    def _tray_restore_window(self):
        """从托盘恢复窗口。"""
        try:
            self.showNormal()
            self.raise_()
            self.activateWindow()
        except Exception as e:
            logger.debug("_tray_restore_window: %s", e)

    def _tray_exit_app(self):
        """从托盘退出（走 closeEvent 的密码校验）。"""
        try:
            self._force_quit = True
            self.close()
        except Exception as e:
            logger.debug("_tray_exit_app: %s", e)
        
    def _toggle_autostart(self, state):
        """切换开机自启状态（与 Windows 计划任务互斥）。"""
        is_enabled = state == Qt.Checked
        if is_enabled and _is_windows_scheduled_task_registered():
            ans = QMessageBox.question(
                self,
                "自启方式互斥",
                "已注册 Windows 计划任务（含看门狗）。\n\n"
                "开启「开机自动启动」将自动注销计划任务，仅保留注册表自启。\n\n是否继续？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if ans != QMessageBox.Yes:
                self.autostart_enabled.blockSignals(True)
                self.autostart_enabled.setChecked(False)
                self.autostart_enabled.blockSignals(False)
                return
            ok, err = self._unregister_windows_scheduled_task_silent()
            if not ok:
                QMessageBox.warning(
                    self,
                    "提示",
                    "注销 Windows 计划任务未完全成功：%s\n已取消开启注册表自启。" % (err or "未知错误"),
                )
                self.autostart_enabled.blockSignals(True)
                self.autostart_enabled.setChecked(False)
                self.autostart_enabled.blockSignals(False)
                return
            self.log("已注销 Windows 计划任务，改用注册表开机自启。")

        if not self.conn:
            self.conn = connect_db()
        cursor = self.conn.cursor()

        value = "1" if is_enabled else "0"
        cursor.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            ("autostart_enabled", value),
        )
        self.conn.commit()

        if is_enabled:
            self._add_autostart_entry()
        else:
            self._remove_autostart_entry()

    def _disable_registry_autostart_silent(self, update_db=True):
        """关闭注册表自启并同步 UI/数据库（不弹成功框）。"""
        self._remove_autostart_entry(silent=True)
        if update_db:
            try:
                if not self.conn:
                    self.conn = connect_db()
                self.conn.cursor().execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                    ("autostart_enabled", "0"),
                )
                self.conn.commit()
            except Exception as e:
                logger.warning("_disable_registry_autostart_silent db: %s", e)
        if hasattr(self, "autostart_enabled"):
            self.autostart_enabled.blockSignals(True)
            self.autostart_enabled.setChecked(False)
            self.autostart_enabled.blockSignals(False)

    def _unregister_windows_scheduled_task_silent(self):
        """注销计划任务（不弹成功框）。返回 (是否成功, 错误摘要)。"""
        if sys.platform != "win32":
            return True, ""
        errors = []
        for name in (self._windows_task_name(), self._windows_watchdog_task_name()):
            try:
                r = subprocess.run(
                    ["schtasks", "/Delete", "/F", "/TN", name],
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
                if r.returncode == 0:
                    continue
                out = (r.stderr or r.stdout or "").lower()
                if (
                    "cannot find" in out
                    or "找不到" in out
                    or "does not exist" in out
                ):
                    continue
                errors.append(
                    "%s: %s"
                    % (name, (r.stderr or r.stdout or "").strip() or r.returncode)
                )
            except Exception as e:
                errors.append("%s: %s" % (name, e))
        return (len(errors) == 0, "; ".join(errors))

    def _reconcile_autostart_exclusive(self, source="startup"):
        """
        保证「注册表开机自启」与「Windows 计划任务」不同时生效。
        两者并存时优先保留计划任务（含看门狗），关闭注册表自启。
        """
        if sys.platform != "win32":
            return
        reg_on = _is_registry_autostart_enabled()
        task_on = _is_windows_scheduled_task_registered()
        if not (reg_on and task_on):
            return

        if getattr(self, "current_user_role", None) != "admin":
            self.log(
                "警告：同时检测到注册表开机自启与 Windows 计划任务，请管理员登录后只保留一种。"
            )
            return

        self._disable_registry_autostart_silent()
        msg = (
            "检测到同时启用了「开机自动启动」和 Windows 计划任务。\n\n"
            "已自动关闭注册表自启，保留计划任务（含看门狗），"
            "避免登录时启动多个实例、引发数据库锁冲突。"
        )
        self.log(msg.replace("\n\n", " "))
        if source == "startup":
            try:
                QMessageBox.information(self, "自启方式已调整", msg)
            except Exception:
                pass

    def _windows_task_name(self):
        return _WINDOWS_TASK_MAIN_NAME

    def _windows_task_command(self):
        """构造 schtasks /TR 命令（兼容脚本运行与打包）。"""
        try:
            if getattr(sys, "frozen", False):
                # 打包后的 exe
                return f"\"{sys.executable}\""
            # 源码运行：python + 脚本路径
            script_path = os.path.abspath(__file__)
            return f"\"{sys.executable}\" \"{script_path}\""
        except Exception:
            return f"\"{sys.executable}\""

    def _windows_watchdog_task_name(self):
        return _WINDOWS_TASK_WATCHDOG_NAME

    def _windows_watchdog_task_command(self):
        """schtasks /TR 命令：以 --watchdog 模式启动本程序。"""
        try:
            if getattr(sys, "frozen", False):
                return f"\"{sys.executable}\" --watchdog"
            script_path = os.path.abspath(__file__)
            # 优先 pythonw，避免后台守护弹出控制台
            py = sys.executable
            cand = os.path.join(os.path.dirname(py), "pythonw.exe")
            if os.path.exists(cand):
                py = cand
            return f"\"{py}\" \"{script_path}\" --watchdog"
        except Exception:
            return f"\"{sys.executable}\" --watchdog"

    def register_windows_scheduled_task(self):
        """注册到 Windows 计划任务（失败可降级，不影响主流程）。"""
        try:
            if sys.platform != "win32":
                QMessageBox.warning(self, "不支持", "仅支持 Windows 系统。")
                return
            tn = self._windows_task_name()
            tr = self._windows_task_command()
            wtn = self._windows_watchdog_task_name()
            wtr = self._windows_watchdog_task_command()

            # GUI 程序需要在用户会话中运行：使用 ONLOGON 更稳定（不会跑到 Session0）
            tr = _wrap_schtasks_tr_for_app_dir(tr)
            wtr = _wrap_schtasks_tr_for_app_dir(wtr)
            cmds = [
                ["schtasks", "/Create", "/F", "/SC", "ONLOGON", "/TN", tn, "/TR", tr],
                ["schtasks", "/Create", "/F", "/SC", "ONLOGON", "/TN", wtn, "/TR", wtr],
            ]
            for cmd in cmds:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
                if r.returncode != 0:
                    msg = (r.stderr or r.stdout or "").strip() or f"返回码: {r.returncode}"
                    QMessageBox.critical(self, "注册失败", msg)
                    return

            extra = ""
            if _is_registry_autostart_enabled() or self._settings_get_bool(
                "autostart_enabled", False
            ):
                self._disable_registry_autostart_silent()
                extra = (
                    "\n\n已自动关闭「开机自动启动」（注册表），"
                    "避免与计划任务重复登录启动。"
                )
            QMessageBox.information(
                self,
                "成功",
                "已注册到 Windows 计划任务（主程序 + 看门狗）。" + extra,
            )
        except Exception as e:
            QMessageBox.critical(self, "注册失败", str(e))

    def unregister_windows_scheduled_task(self):
        """从 Windows 计划任务注销。"""
        try:
            if sys.platform != "win32":
                QMessageBox.warning(self, "不支持", "仅支持 Windows 系统。")
                return
            ok, err = self._unregister_windows_scheduled_task_silent()
            if not ok:
                QMessageBox.critical(self, "注销失败", err or "未知错误")
                return
            QMessageBox.information(self, "成功", "已从 Windows 计划任务注销（主程序 + 看门狗）。")
        except Exception as e:
            QMessageBox.critical(self, "注销失败", str(e))
    
    def _create_new_config(self):
        """创建新配置"""
        # 检查是否为管理员
        is_admin = self.current_user_role == 'admin'
        if not is_admin:
            # 不是管理员，不执行创建操作，也不显示任何提示
            return
            
        file_path, filter = QFileDialog.getSaveFileName(self, "保存配置文件", "", "Excel文件 (*.xlsx *.xls);;CSV文件 (*.csv);;所有文件 (*.*)")
        if file_path:
            # 保存当前任务到配置文件
            self._save_tasks_to_file(file_path)
            # 更新数据库
            self._save_config_to_db(file_path)
            # 更新配置文件列表
            self._load_config_list()
            # 更新当前配置文件显示
            self.current_config_file = file_path
            self._update_config_file_display()
            QMessageBox.information(self, "成功", "配置文件已创建并保存。")
    
    def _load_config(self):
        """加载配置"""
        # 检查是否已登录
        if not self.current_user:
            # 未登录状态，不执行加载操作，也不显示任何提示
            return
            
        file_path, filter = QFileDialog.getOpenFileName(self, "加载配置文件", "", "Excel文件 (*.xlsx *.xls);;CSV文件 (*.csv);;所有文件 (*.*)")
        if file_path:
            try:
                # 从配置文件加载任务
                self._load_tasks_from_file(file_path)
                # 更新数据库
                self._save_config_to_db(file_path)
                # 更新当前配置文件显示
                self.current_config_file = file_path
                self._update_config_file_display()
                QMessageBox.information(self, "成功", "配置文件已加载。")
            except Exception as e:
                # 加载失败，显示错误信息
                QMessageBox.critical(self, "加载失败", f"无法加载配置文件: {str(e)}")
    
    def _save_config(self):
        """保存配置"""
        # 检查是否为管理员
        is_admin = self.current_user_role == 'admin'
        if not is_admin:
            # 不是管理员，不执行保存操作，也不显示任何提示
            return
            
        if not self.current_config_file:
            self._create_new_config()
        else:
            # 保存当前任务到配置文件
            self._save_tasks_to_file(self.current_config_file)
            # 更新数据库
            self._save_config_to_db(self.current_config_file)
            QMessageBox.information(self, "成功", "配置文件已保存。")
    
    def _delete_config(self):
        """删除配置"""
        # 检查是否为管理员
        is_admin = self.current_user_role == 'admin'
        if not is_admin:
            # 不是管理员，不执行删除操作，也不显示任何提示
            return
            
        selected_item = self.config_list.currentItem()
        if not selected_item:
            # 没有选择配置文件，不显示任何提示
            return
        
        config_id = selected_item.data(Qt.UserRole)
        reply = QMessageBox.question(self, "确认删除", "确定要删除选中的配置文件吗？", 
                                     QMessageBox.Yes | QMessageBox.No)
        if reply == QMessageBox.Yes:
            # 从数据库删除
            if not self.conn:
                self.conn = connect_db()
            cursor = self.conn.cursor()
            cursor.execute("DELETE FROM config_files WHERE id = ?", (config_id,))
            self.conn.commit()
            # 更新配置文件列表
            self._load_config_list()
            QMessageBox.information(self, "成功", "配置文件已删除。")
    
    def _load_selected_config(self, item):
        """加载选中的配置"""
        config_id = item.data(Qt.UserRole)
        if not self.conn:
            self.conn = connect_db()
        cursor = self.conn.cursor()
        cursor.execute("SELECT file_path FROM config_files WHERE id = ?", (config_id,))
        result = cursor.fetchone()
        if result:
            file_path = result[0]
            # 从配置文件加载任务
            self._load_tasks_from_file(file_path)
            # 更新当前配置文件显示
            self.current_config_file = file_path
            self._update_config_file_display()
            QMessageBox.information(self, "成功", "配置文件已加载。")
    
    def _save_config_to_db(self, file_path):
        """将配置文件信息保存到数据库"""
        if not self.conn:
            self.conn = connect_db()
        cursor = self.conn.cursor()
        # 检查配置文件是否已存在
        cursor.execute("SELECT id FROM config_files WHERE file_path = ?", (file_path,))
        result = cursor.fetchone()
        if result:
            # 更新现有记录
            cursor.execute("UPDATE config_files SET last_used = ? WHERE file_path = ?", 
                          (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), file_path))
        else:
            # 插入新记录
            cursor.execute("INSERT INTO config_files (file_path, last_used) VALUES (?, ?)", 
                          (file_path, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        self.conn.commit()
    
    def _save_tasks_to_file(self, file_path):
        """将任务保存到文件"""
        try:
            tasks = []
            # 检查task_table是否存在
            if not self.task_table:
                logger.error("task_table is None, cannot save tasks to file")
                QMessageBox.critical(self, "错误", "任务表格未初始化，无法保存配置文件。")
                return
                
            # 检查task_table是否有行
            if self.task_table.rowCount() == 0:
                logger.warning("No tasks to save, creating empty dataframe")
                # 创建空的数据框，包含所有必要的列
                df = pd.DataFrame(columns=[
                    'task_name', 'source_path', 'destination_path', 'file_filter',
                    'date_filter_days', 'start_date', 'end_date', 'schedule_interval',
                    'cron_expression', 'is_enabled', 'repeat_handling'
                ])
            else:
                # 收集任务数据
                for row in range(self.task_table.rowCount()):
                    try:
                        # 检查每一行的单元格是否存在
                        task_name_item = self.task_table.item(row, 1)
                        source_path_item = self.task_table.item(row, 2)
                        destination_path_item = self.task_table.item(row, 4)
                        file_filter_item = self.task_table.item(row, 5)
                        date_filter_item = self.task_table.item(row, 6)
                        start_date_item = self.task_table.item(row, 7)
                        end_date_item = self.task_table.item(row, 8)
                        schedule_interval_item = self.task_table.item(row, 9)
                        cron_expression_item = self.task_table.item(row, 10)
                        is_enabled_item = self.task_table.item(row, 11)
                        repeat_handling_item = self.task_table.item(row, 12)
                        
                        # 确保所有必要的单元格都存在
                        if not all([task_name_item, source_path_item, destination_path_item]):
                            logger.warning(f"Row {row} has missing required fields, skipping")
                            continue
                            
                        task = {
                            'task_name': task_name_item.text(),
                            'source_path': source_path_item.text(),
                            'destination_path': destination_path_item.text(),
                            'file_filter': file_filter_item.text() if file_filter_item else '',
                            'date_filter_days': int(date_filter_item.text()) if date_filter_item and date_filter_item.text().isdigit() else -1,
                            'start_date': start_date_item.text() if start_date_item else '',
                            'end_date': end_date_item.text() if end_date_item else '',
                            'schedule_interval': int(schedule_interval_item.text()) if schedule_interval_item and schedule_interval_item.text().isdigit() else 0,
                            'cron_expression': cron_expression_item.text() if cron_expression_item else '',
                            'is_enabled': 1 if is_enabled_item and is_enabled_item.text() == '启用' else 0,
                            'repeat_handling': repeat_handling_item.text() if repeat_handling_item else 'skip'
                        }
                        tasks.append(task)
                    except Exception as row_e:
                        logger.error(f"Error processing row {row}: {row_e}")
                        continue
                
                # 创建数据框
                df = pd.DataFrame(tasks)
            
            # 根据文件扩展名选择保存格式
            file_ext = os.path.splitext(file_path)[1].lower()
            logger.debug(f"Saving tasks to file: {file_path}, format: {file_ext}")
            
            try:
                if file_ext in ['.csv']:
                    df.to_csv(file_path, index=False, encoding='utf-8')
                else:  # 默认保存为Excel格式
                    df.to_excel(file_path, index=False)
                logger.info(f"Tasks saved successfully to {file_path}")
            except Exception as save_e:
                logger.error(f"Error saving file {file_path}: {save_e}")
                QMessageBox.critical(self, "错误", f"保存配置文件时出错: {save_e}")
                return
                
        except Exception as e:
            logger.error(f"Unexpected error in _save_tasks_to_file: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"保存配置文件时发生意外错误: {e}")
    
    def _delete_task_related_rows(self, cursor, task_id=None):
        """删除任务前先清子表，避免 transfer_logs 外键导致 FOREIGN KEY constraint failed。"""
        if task_id is None:
            cursor.execute("DELETE FROM transfer_logs")
            cursor.execute("DELETE FROM transfer_progress")
            cursor.execute("DELETE FROM tasks")
        else:
            cursor.execute("DELETE FROM transfer_logs WHERE task_id = ?", (int(task_id),))
            cursor.execute("DELETE FROM transfer_progress WHERE task_id = ?", (int(task_id),))
            cursor.execute("DELETE FROM tasks WHERE id = ?", (int(task_id),))

    @staticmethod
    def _task_sync_key(name, source_path, destination_path):
        """加载配置时匹配已有任务，保留 task id（从而保留传送历史/断点）。"""
        def _norm(p):
            return (p or "").strip().replace("\\", "/").rstrip("/")

        return ((name or "").strip(), _norm(source_path), _norm(destination_path))

    @staticmethod
    def _normalize_duplicate_handling_import(raw):
        s = (raw or "").strip()
        mapping = {
            "日期大小一致跳过": "skip_by_size_date",
            "日期大小不一致覆盖": "overwrite_by_size_date",
            "文件内容一致跳过，不一致覆盖": "skip_by_content",
            "skip_by_size_date": "skip_by_size_date",
            "overwrite_by_size_date": "overwrite_by_size_date",
            "skip_by_content": "skip_by_content",
            "skip": "skip_by_size_date",
            "overwrite": "overwrite_by_size_date",
        }
        if s in mapping:
            return mapping[s]
        if s in ("skip_by_size_date", "overwrite_by_size_date", "skip_by_content"):
            return s
        return "skip_by_size_date"

    def _parse_task_row_from_import(self, row):
        """从配置表一行解析任务字段（支持中英文列名）。"""

        def safe_int(value, default=0):
            if pd.isna(value):
                return default
            try:
                return int(value)
            except (ValueError, TypeError):
                return default

        def safe_str(value, default=""):
            if pd.isna(value):
                return default
            return str(value)

        name = safe_str(row.get("任务名称", row.get("task_name", ""))).strip()
        if not name:
            return None
        return {
            "task_name": name,
            "source_path": safe_str(row.get("源路径", row.get("source_path", ""))),
            "destination_path": safe_str(row.get("目标路径", row.get("destination_path", ""))),
            "file_filter": safe_str(row.get("文件过滤器", row.get("file_filter", ""))),
            "date_filter_days": safe_int(row.get("日期过滤天数", row.get("date_filter_days", "-1")), -1),
            "start_date": safe_str(row.get("开始日期", row.get("start_date", ""))),
            "end_date": safe_str(row.get("结束日期", row.get("end_date", ""))),
            "schedule_interval": safe_int(row.get("定时间隔(分钟)", row.get("schedule_interval", "0"))),
            "cron_expression": safe_str(row.get("Cron表达式", row.get("cron_expression", ""))),
            "is_enabled": 1
            if safe_str(row.get("是否启用", row.get("is_enabled", "是")))
            in ["是", "启用", "1", "True", "true"]
            else 0,
            "repeat_handling": self._normalize_duplicate_handling_import(
                safe_str(row.get("重复处理", row.get("repeat_handling", "skip")))
            ),
            "copy_mode": safe_str(row.get("复制模式", row.get("copy_mode", "keep_structure"))),
            "delete_source_after_transfer": safe_int(
                row.get("传输完成后删除源文件", row.get("delete_source_after_transfer", 0)), 0
            ),
            "enable_realtime_monitor": safe_int(
                row.get("启用实时文件监控", row.get("enable_realtime_monitor", 0)), 0
            ),
            "enable_missing_fill": safe_int(
                row.get("启用目标路径缺失补充", row.get("enable_missing_fill", 0)), 0
            ),
        }

    def _task_row_db_values(self, task_data):
        return (
            task_data["task_name"],
            task_data["source_path"],
            task_data["destination_path"],
            task_data["file_filter"],
            task_data["date_filter_days"],
            task_data["start_date"],
            task_data["end_date"],
            task_data["schedule_interval"],
            task_data["cron_expression"],
            task_data["is_enabled"],
            task_data["repeat_handling"],
            task_data.get("copy_mode", "keep_structure"),
            int(task_data.get("delete_source_after_transfer", 0) or 0),
            int(task_data.get("enable_realtime_monitor", 0) or 0),
            int(task_data.get("enable_missing_fill", 0) or 0),
        )

    def _upsert_task_from_import(self, cursor, task_data, pool_by_key):
        """按同步键更新或插入；返回 (task_id, 'updated'|'inserted')。"""
        key = self._task_sync_key(
            task_data["task_name"],
            task_data["source_path"],
            task_data["destination_path"],
        )
        vals = self._task_row_db_values(task_data)
        ids = pool_by_key.get(key) or []
        if ids:
            task_id = int(ids.pop(0))
            cursor.execute(
                """UPDATE tasks SET
                    name=?, source_path=?, destination_path=?, file_filter=?, date_filter=?,
                    start_date_filter=?, end_date_filter=?, schedule_interval=?, cron_expression=?,
                    is_enabled=?, duplicate_handling=?, copy_mode=?,
                    delete_source_after_transfer=?, enable_realtime_monitor=?, enable_missing_fill=?
                   WHERE id=?""",
                vals + (task_id,),
            )
            return task_id, "updated"
        cursor.execute(
            """INSERT INTO tasks
                (name, source_path, destination_path, file_filter, date_filter,
                 start_date_filter, end_date_filter, schedule_interval, cron_expression,
                 is_enabled, duplicate_handling, copy_mode,
                 delete_source_after_transfer, enable_realtime_monitor, enable_missing_fill)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            vals,
        )
        task_id = int(cursor.lastrowid)
        cursor.execute("SELECT COALESCE(MAX(sort_order), 0) FROM tasks")
        max_so = int(cursor.fetchone()[0] or 0)
        cursor.execute("UPDATE tasks SET sort_order=? WHERE id=?", (max_so + 1, task_id))
        return task_id, "inserted"

    def _load_tasks_from_file(self, file_path):
        """从文件加载任务（增量同步：保留仍存在的任务 id，仅清除被移除任务的历史/进度）。"""
        try:
            file_ext = os.path.splitext(file_path)[1].lower()
            if file_ext in [".csv"]:
                df = pd.read_csv(file_path, encoding="utf-8")
            else:
                df = pd.read_excel(file_path)

            if not self.conn:
                self.conn = connect_db()
            cursor = self.conn.cursor()

            cursor.execute("SELECT id, name, source_path, destination_path FROM tasks")
            pool_by_key = {}
            all_ids = []
            for tid, name, src, dst in cursor.fetchall():
                all_ids.append(int(tid))
                key = self._task_sync_key(name, src, dst)
                pool_by_key.setdefault(key, []).append(int(tid))

            imported = []
            for _, row in df.iterrows():
                task_data = self._parse_task_row_from_import(row)
                if task_data:
                    imported.append(task_data)

            kept_ids = set()
            n_updated = n_inserted = 0
            for task_data in imported:
                task_id, action = self._upsert_task_from_import(cursor, task_data, pool_by_key)
                kept_ids.add(task_id)
                if action == "updated":
                    n_updated += 1
                else:
                    n_inserted += 1

            n_removed = 0
            for tid in all_ids:
                if tid not in kept_ids:
                    self._delete_task_related_rows(cursor, tid)
                    n_removed += 1

            self.conn.commit()
            self.load_tasks()
            self.setup_schedulers()
            self.log(
                f"配置已同步：更新 {n_updated} 个、新增 {n_inserted} 个、移除 {n_removed} 个"
                f"（仅移除的任务会清除传送历史与断点进度）"
            )
        except Exception as e:
            logger.error(f"加载配置文件时出错: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"加载配置文件时出错: {e}")

    def add_task(self):
        """添加新任务"""
        dialog = TaskDialog(self)
        if dialog.exec_() == QDialog.Accepted:
            task_data = dialog.get_task_data()
            self.save_task(task_data)
    
    def edit_task(self):
        """编辑任务"""
        try:
            task_ids = self._get_selected_task_ids()
            if not task_ids:
                QMessageBox.warning(self, "警告", "请先选择要编辑的任务。")
                return

            if len(task_ids) != 1:
                QMessageBox.warning(self, "警告", "编辑一次只支持选择一个任务。")
                return
            task_id = int(task_ids[0])
            
            # 直接从数据库取最新数据（避免 TableView/Model 列映射差异导致取错）
            conn = self._get_db_connection()
            if conn is None:
                QMessageBox.warning(self, "提示", "数据库连接失败。")
                return
            cursor = conn.cursor()
            cursor.execute(
                """SELECT name, source_path, destination_path, file_filter,
                          date_filter, start_date_filter, end_date_filter, schedule_interval,
                          cron_expression, is_enabled, duplicate_handling, copy_mode,
                          delete_source_after_transfer, enable_realtime_monitor, enable_missing_fill
                   FROM tasks WHERE id=?""",
                (task_id,),
            )
            row = cursor.fetchone()
            if not row:
                QMessageBox.warning(self, "警告", "选择的任务不存在。")
                return
            (name, source_path, destination_path, file_filter,
             date_filter, start_date, end_date, schedule_interval,
             cron_expression, is_enabled, dup_handling, copy_mode,
             del_src, rt_mon, miss_fill) = row
            task_data = {
                "id": task_id,
                "task_name": name or "",
                "source_path": source_path or "",
                "destination_path": destination_path or "",
                "file_filter": file_filter or "",
                "date_filter_days": int(date_filter) if date_filter is not None else -1,
                "start_date": start_date or "",
                "end_date": end_date or "",
                "schedule_interval": int(schedule_interval) if schedule_interval is not None else 0,
                "cron_expression": cron_expression or "",
                "is_enabled": int(is_enabled) if is_enabled is not None else 1,
                "repeat_handling": dup_handling or "skip",
                "copy_mode": copy_mode or "keep_structure",
                "delete_source_after_transfer": int(del_src) if del_src is not None else 0,
                "enable_realtime_monitor": int(rt_mon) if rt_mon is not None else 0,
                "enable_missing_fill": int(miss_fill) if miss_fill is not None else 0,
            }
            
            dialog = TaskDialog(self, task_data)
            if dialog.exec_() == QDialog.Accepted:
                updated_task_data = dialog.get_task_data()
                updated_task_data['id'] = task_id
                self.update_task(updated_task_data)
        except Exception as e:
            QMessageBox.critical(self, "错误", f"编辑任务时出错: {e}")
    
    def delete_task(self):
        """删除任务"""
        try:
            task_ids = self._get_selected_task_ids()
            if not task_ids:
                QMessageBox.warning(self, "警告", "请先选择要删除的任务。")
                return

            if len(task_ids) != 1:
                QMessageBox.warning(self, "警告", "删除一次只支持选择一个任务。")
                return
            task_id = int(task_ids[0])

            reply = QMessageBox.question(self, "确认删除", "确定要删除选中的任务吗？",
                                         QMessageBox.Yes | QMessageBox.No)
            if reply == QMessageBox.Yes:
                self.delete_task_by_id(task_id)
        except Exception as e:
            QMessageBox.critical(self, "错误", f"删除任务时出错: {e}")
    
    def copy_task(self):
        """复制任务"""
        try:
            task_ids = self._get_selected_task_ids()
            if not task_ids:
                QMessageBox.warning(self, "警告", "请先选择要复制的任务。")
                return

            if len(task_ids) != 1:
                QMessageBox.warning(self, "警告", "复制一次只支持选择一个任务。")
                return
            task_id = int(task_ids[0])

            # 从数据库读取完整任务（TableView/Model 不再包含全部列）
            conn = self._get_db_connection()
            if conn is None:
                QMessageBox.warning(self, "提示", "数据库连接失败。")
                return
            cursor = conn.cursor()
            cursor.execute(
                """SELECT name, source_path, destination_path, file_filter,
                          date_filter, start_date_filter, end_date_filter, schedule_interval,
                          cron_expression, is_enabled, duplicate_handling, copy_mode,
                          delete_source_after_transfer, enable_realtime_monitor, enable_missing_fill
                   FROM tasks WHERE id=?""",
                (task_id,),
            )
            r = cursor.fetchone()
            if not r:
                QMessageBox.warning(self, "警告", "选择的任务不存在。")
                return
            (name, source_path, destination_path, file_filter,
             date_filter, start_date, end_date, schedule_interval,
             cron_expression, is_enabled, dup_handling, copy_mode,
             del_src, rt_mon, miss_fill) = r

            task_data = {
                'task_name': (name or '') + " (副本)",
                'source_path': source_path or '',
                'destination_path': destination_path or '',
                'file_filter': file_filter or '',
                'date_filter_days': int(date_filter) if date_filter is not None else -1,
                'start_date': start_date or '',
                'end_date': end_date or '',
                'schedule_interval': int(schedule_interval) if schedule_interval is not None else 0,
                'cron_expression': cron_expression or '',
                'is_enabled': int(is_enabled) if is_enabled is not None else 1,
                'repeat_handling': dup_handling or 'skip',
                'copy_mode': (copy_mode or 'keep_structure'),
                'delete_source_after_transfer': int(del_src) if del_src is not None else 0,
                'enable_realtime_monitor': int(rt_mon) if rt_mon is not None else 0,
                'enable_missing_fill': int(miss_fill) if miss_fill is not None else 0,
            }
            
            # 保存复制的任务
            self.save_task(task_data)
        except Exception as e:
            QMessageBox.critical(self, "错误", f"复制任务时出错: {e}")
    
    def save_task(self, task_data):
        """保存任务到数据库"""
        try:
            conn = self._get_db_connection()
            if conn is None:
                logger.error("无法获取数据库连接，跳过加载任务")
                return
            cursor = conn.cursor()
            
            cursor.execute('''INSERT INTO tasks 
                (name, source_path, destination_path, file_filter, date_filter, 
                start_date_filter, end_date_filter, schedule_interval, cron_expression, is_enabled, duplicate_handling, copy_mode,
                delete_source_after_transfer, enable_realtime_monitor, enable_missing_fill) 
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (task_data['task_name'], task_data['source_path'], task_data['destination_path'],
                task_data['file_filter'], task_data['date_filter_days'], task_data['start_date'],
                task_data['end_date'], task_data['schedule_interval'], task_data['cron_expression'],
                task_data['is_enabled'], task_data.get('repeat_handling', 'skip'), task_data.get('copy_mode', 'keep_structure'),
                int(task_data.get('delete_source_after_transfer', 0) or 0),
                int(task_data.get('enable_realtime_monitor', 0) or 0),
                int(task_data.get('enable_missing_fill', 0) or 0)))

            # 让新任务自动排到最后（顺序持久化）
            new_id = cursor.lastrowid
            cursor.execute("SELECT COALESCE(MAX(sort_order), 0) FROM tasks")
            max_so = int(cursor.fetchone()[0] or 0)
            cursor.execute("UPDATE tasks SET sort_order=? WHERE id=?", (max_so + 1, int(new_id)))
            conn.commit()
            
            # 重新加载任务
            self.load_tasks()
            
            # 重新设置调度器
            self.setup_schedulers()
            
            self.log(f"任务 '{task_data['task_name']}' 已保存。")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"保存任务时出错: {e}")
    
    def update_task(self, task_data):
        """更新任务"""
        try:
            if not self.conn:
                self.conn = connect_db()
            cursor = self.conn.cursor()
            
            cursor.execute('''UPDATE tasks SET 
                name=?, source_path=?, destination_path=?, file_filter=?, date_filter=?, 
                start_date_filter=?, end_date_filter=?, schedule_interval=?, cron_expression=?, is_enabled=?, duplicate_handling=?, copy_mode=?,
                delete_source_after_transfer=?, enable_realtime_monitor=?, enable_missing_fill=?
                WHERE id=?''',
                (task_data['task_name'], task_data['source_path'], task_data['destination_path'],
                task_data['file_filter'], task_data['date_filter_days'], task_data['start_date'],
                task_data['end_date'], task_data['schedule_interval'], task_data['cron_expression'],
                task_data['is_enabled'], task_data.get('repeat_handling', 'skip'), task_data.get('copy_mode', 'keep_structure'),
                int(task_data.get('delete_source_after_transfer', 0) or 0),
                int(task_data.get('enable_realtime_monitor', 0) or 0),
                int(task_data.get('enable_missing_fill', 0) or 0),
                task_data['id']))
            
            self.conn.commit()
            
            # 重新加载任务
            self.load_tasks()
            
            # 重新设置调度器
            self.setup_schedulers()
            
            self.log(f"任务 '{task_data['task_name']}' 已更新。")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"更新任务时出错: {e}")
    
    def delete_task_by_id(self, task_id):
        """根据ID删除任务"""
        try:
            if not self.conn:
                self.conn = connect_db()
            cursor = self.conn.cursor()
            
            self._delete_task_related_rows(cursor, task_id)
            self.conn.commit()
            
            # 重新加载任务
            self.load_tasks()
            
            # 重新设置调度器
            self.setup_schedulers()
            
            self.log(f"任务 ID {task_id} 已删除。")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"删除任务时出错: {e}")
    
    def load_tasks(self):
        """从数据库加载任务"""
        # 检查task_table是否已创建
        if not self.task_table:
            logger.debug("task_table not initialized, skipping load_tasks")
            return
            
        try:
            conn = self._get_db_connection()
            if conn is None:
                return
            cursor = conn.cursor()
            
            # 使用数据库中实际存在的列名查询任务
            cursor.execute('''SELECT id, name, source_path, destination_path, file_filter, 
                date_filter, start_date_filter, end_date_filter, schedule_interval, cron_expression, 
                is_enabled, duplicate_handling, sort_order FROM tasks
                ORDER BY sort_order ASC, id ASC''')
            tasks = cursor.fetchall()
            
            # 重复处理方式映射：英文到中文
            repeat_handling_map = {
                'skip': '跳过',
                'overwrite': '覆盖',
                'rename': '重命名'
            }
            
            model_rows = []
            for task in tasks:
                repeat_handling = task[11] if task[11] else "skip"
                repeat_handling_cn = repeat_handling_map.get(repeat_handling, "跳过")
                model_rows.append({
                    "id": task[0],
                    "name": task[1],
                    "source_path": task[2],
                    "destination_path": task[3],
                    "file_filter": task[4] if task[4] else "",
                    "date_filter": task[5],
                    "start_date_filter": task[6] if task[6] else "",
                    "end_date_filter": task[7] if task[7] else "",
                    "schedule_interval": task[8],
                    "cron_expression": task[9] if task[9] else "",
                    "is_enabled": task[10],
                    "duplicate_handling": repeat_handling,
                    "duplicate_handling_cn": repeat_handling_cn,
                    "progress_text": "",
                    "sort_order": task[12],
                })

            if self.task_model:
                self.task_model.set_tasks(model_rows)

            # 任务列表更新后，同步刷新历史筛选下拉
            self._reload_history_task_combo()
        except Exception as e:
            logger.error(f"加载任务时出错: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"加载任务时出错: {e}")
    
    def setup_schedulers(self):
        """设置任务调度器"""
        try:
            # 清除现有的作业
            self.scheduler.remove_all_jobs()
            
            # 获取数据库连接
            conn = self._get_db_connection()
            if conn is None:
                logger.error("无法获取数据库连接，跳过设置调度器")
                return
            
            cursor = conn.cursor()
            
            # 获取所有启用的任务，使用数据库中实际存在的列名 name
            cursor.execute("SELECT id, name, schedule_interval, cron_expression FROM tasks WHERE is_enabled = 1")
            tasks = cursor.fetchall()
            
            if not tasks:
                logger.info("No enabled tasks found in database")
                return
            
            for task in tasks:
                task_id, task_name, interval, cron_expr = task
                
                if cron_expr:
                    # 使用cron表达式，支持多个表达式用分号分隔
                    cron_exprs = cron_expr.split(';')
                    for i, expr in enumerate(cron_exprs):
                        expr = expr.strip()
                        if not expr:
                            continue
                        
                        try:
                            job_id = f"task_{task_id}_{i}" if len(cron_exprs) > 1 else f"task_{task_id}"
                            job_name = f"任务 {task_name} ({i+1})" if len(cron_exprs) > 1 else f"任务 {task_name}"
                            
                            self.scheduler.add_job(
                                func=self.scheduler_bridge.run_task_signal.emit,
                                trigger=CronTrigger.from_crontab(expr),
                                id=job_id,
                                args=[task_id],
                                name=job_name,
                                replace_existing=True
                            )
                            logger.info(f"为任务 {task_id} ({task_name}) 设置了cron表达式: {expr}")
                        except Exception as e:
                            error_msg = f"任务 {task_id} ({task_name}) 的cron表达式无效: {e}"
                            self.log(error_msg)
                            logger.error(error_msg)
                elif interval and interval > 0:
                    # 使用间隔调度
                    try:
                        self.scheduler.add_job(
                            func=self.scheduler_bridge.run_task_signal.emit,
                            trigger=IntervalTrigger(minutes=interval),
                            id=f"task_{task_id}",
                            args=[task_id],
                            name=f"任务 {task_name}",
                            replace_existing=True
                        )
                        logger.info(f"为任务 {task_id} ({task_name}) 设置了间隔调度: {interval}分钟")
                    except Exception as e:
                        error_msg = f"为任务 {task_id} ({task_name}) 设置间隔调度时出错: {e}"
                        self.log(error_msg)
                        logger.error(error_msg)
        except Exception as e:
            error_msg = f"设置调度器时出错: {e}"
            self.log(error_msg)
            logger.error(error_msg, exc_info=True)
    
    def run_task_by_id(self, task_id):
        """根据任务ID运行任务"""
        try:
            # transfer_progress 维护期间不启动新任务（保证 VACUUM/DELETE 不与传输写冲突）
            if getattr(self, "_db_maintenance_in_progress", False):
                self.log(f"维护中：跳过启动任务 {task_id}")
                return
            if not self.conn:
                self.conn = connect_db()
            cursor = self.conn.cursor()
            
            # 使用数据库中实际存在的列名查询任务信息
            cursor.execute('''SELECT name, source_path, destination_path, file_filter, 
                date_filter, start_date_filter, end_date_filter, duplicate_handling, copy_mode,
                delete_source_after_transfer FROM tasks WHERE id=?''', (task_id,))
            task = cursor.fetchone()
            
            if task:
                # 变量顺序匹配数据库中实际的列名
                task_name, source_path, destination_path, file_filter, date_filter_days, start_date, end_date, repeat_handling, copy_mode, del_src = task
                
                # 读取实时传送参数（去抖/稳定）
                debounce_ms = self._settings_get_int("realtime_debounce_ms", 500)
                stable_sec = self._settings_get_int("realtime_stable_seconds", 2)
                cmp_timeout = self._settings_get_int("content_compare_timeout_sec", 20)
                sample_kb = self._settings_get_int("content_compare_sample_kb", 64)

                # 创建并启动传送工作线程
                worker = TransferWorker(
                    task_id, source_path, destination_path, file_filter, 
                    date_filter_days, start_date, end_date, repeat_handling, copy_mode or "keep_structure",
                    del_src or 0, cmp_timeout, sample_kb, debounce_ms, stable_sec,
                    None,
                    **self._transfer_perf_kwargs(),
                )
                if self._start_transfer_worker(worker):
                    self.log(f"任务 '{task_name}' (ID: {task_id}) 已启动。")
                else:
                    self.log(f"任务 '{task_name}' (ID: {task_id}) 已加入运行队列。")
            else:
                self.log(f"未找到任务 ID {task_id}。")
        except Exception as e:
            self.log(f"运行任务 {task_id} 时出错: {e}")
    
    def run_selected_tasks(self):
        """运行选中的任务"""
        try:
            task_ids = self._get_selected_task_ids()
            if not task_ids:
                QMessageBox.warning(self, "警告", "请先选择要运行的任务。")
                return

            # 当前筛选为「未上传」时，启动后进度非空会被过滤掉，看起来像任务消失
            switched_filter = False
            if getattr(self, "upload_status_filter", None) is not None:
                try:
                    if int(self.upload_status_filter.currentData()) == 0:
                        idx = self.upload_status_filter.findData(1)
                        if idx >= 0:
                            self.upload_status_filter.setCurrentIndex(idx)
                            switched_filter = True
                except Exception:
                    pass

            for task_id in task_ids:
                try:
                    # 读取显示字段（从 model）
                    row = self.task_model.row_for_task_id(task_id) if self.task_model else None
                    task_name = ""
                    status = ""
                    if row is not None and self.task_model:
                        task_name = self.task_model._rows[row].get("name", "")
                        status = "启用" if int(self.task_model._rows[row].get("is_enabled", 1) or 0) else "禁用"

                    if status == "禁用":
                        reply = QMessageBox.question(self, "任务已禁用", 
                            f"任务 '{task_name}' 已禁用，是否仍要运行？",
                            QMessageBox.Yes | QMessageBox.No)
                        if reply == QMessageBox.No:
                            continue

                    self.run_task_by_id(task_id)
                except Exception as e:
                    self.log(f"运行任务 {task_id} 时出错: {e}")
                    continue

            if switched_filter:
                self.log(
                    "提示：任务已开始或排队，上传状态筛选已自动切换到「上传中」；"
                    "选「全部状态」可查看所有任务。"
                )
            self._filter_tasks_by_upload_status()
        except Exception as e:
            # 捕获所有异常，确保程序不会崩溃
            self.log(f"运行选中任务时出错: {e}")
            QMessageBox.critical(self, "错误", f"运行选中任务时出错: {e}")
    
    def pause_selected_tasks(self):
        """暂停选中的任务"""
        try:
            task_ids = self._get_selected_task_ids()
            if not task_ids:
                QMessageBox.warning(self, "警告", "请先选择要暂停的任务。")
                return

            for task_id in task_ids:
                try:
                    # 查找对应的worker并暂停
                    for worker in self.running_workers:
                        if worker.task_id == task_id and not worker.is_paused and not worker.is_stopped:
                            worker.pause()
                            self.log(f"任务 ID {task_id} 已暂停。")
                            break
                except Exception as e:
                    # 忽略单个任务的错误，继续处理下一个任务
                    self.log(f"暂停任务 {task_id} 时出错: {e}")
                    continue
        except Exception as e:
            # 捕获所有异常，确保程序不会崩溃
            self.log(f"暂停选中任务时出错: {e}")
            QMessageBox.critical(self, "错误", f"暂停选中任务时出错: {e}")
    
    def stop_selected_tasks(self):
        """停止选中的任务"""
        try:
            task_ids = self._get_selected_task_ids()
            if not task_ids:
                QMessageBox.warning(self, "警告", "请先选择要停止的任务。")
                return

            for task_id in task_ids:
                try:
                    # 查找对应的worker并停止
                    for worker in self.running_workers:
                        if worker.task_id == task_id and not worker.is_stopped:
                            worker.stop()
                            self.log(f"任务 ID {task_id} 已停止。")
                            break
                except Exception as e:
                    # 忽略单个任务的错误，继续处理下一个任务
                    self.log(f"停止任务 {task_id} 时出错: {e}")
                    continue
        except Exception as e:
            # 捕获所有异常，确保程序不会崩溃
            self.log(f"停止选中任务时出错: {e}")
            QMessageBox.critical(self, "错误", f"停止选中任务时出错: {e}")
    
    def update_pause_stop_buttons_state(self):
        """更新暂停/停止按钮状态"""
        # 这个功能可以根据需要实现
        pass
    
    def toggle_tasks(self):
        """启用/禁用选中的任务"""
        try:
            task_ids = self._get_selected_task_ids()
            if not task_ids:
                QMessageBox.warning(self, "警告", "请先选择要启用/禁用的任务。")
                return

            conn = self._get_db_connection()
            if conn is None:
                QMessageBox.warning(self, "提示", "数据库连接失败。")
                return
            cursor = conn.cursor()

            for task_id in task_ids:
                try:
                    cursor.execute("SELECT is_enabled FROM tasks WHERE id=?", (task_id,))
                    r = cursor.fetchone()
                    if not r:
                        continue
                    current_enabled = int(r[0] or 0)
                    new_enabled = 0 if current_enabled == 1 else 1
                    cursor.execute("UPDATE tasks SET is_enabled=? WHERE id=?", (new_enabled, task_id))
                except Exception as e:
                    self.log(f"更新任务 {task_id} 状态时出错: {e}")
                    continue

            conn.commit()
            self.load_tasks()
            
            # 重新设置调度器
            self.setup_schedulers()
            
            self.log("任务状态已更新。")
        except Exception as e:
            # 捕获所有异常，确保程序不会崩溃
            self.log(f"更新任务状态时出错: {e}")
            QMessageBox.critical(self, "错误", f"更新任务状态时出错: {e}")
    
    def batch_edit_tasks(self):
        """批量编辑选中的任务"""
        try:
            task_ids = self._get_selected_task_ids()
            if not task_ids:
                QMessageBox.warning(self, "警告", "请先选择要批量编辑的任务。")
                return
            
            # 显示批量编辑对话框
            dialog = BatchEditDialog(self)
            if dialog.exec_() == QDialog.Accepted:
                # 获取要修改的属性和值
                modified_properties = dialog.get_modified_properties()
                
                if not modified_properties:
                    QMessageBox.warning(self, "警告", "请至少选择一个要修改的属性。")
                    return
                
                # 获取数据库连接
                conn = self._get_db_connection()
                if conn is None:
                    logger.error("无法获取数据库连接，跳过批量编辑")
                    return
                cursor = conn.cursor()
                
                updated_count = 0
                for task_id in task_ids:
                    try:
                        # 构建更新SQL
                        update_fields = []
                        update_values = []
                        
                        # 中文到数据库字段的映射
                        field_mapping = {
                            'file_filter': 'file_filter',
                            'date_filter_days': 'date_filter',
                            'schedule_interval': 'schedule_interval',
                            'cron_expression': 'cron_expression',
                            'duplicate_handling': 'duplicate_handling',
                            'is_enabled': 'is_enabled'
                        }
                        
                        # 添加要更新的字段
                        for prop_key, new_value in modified_properties.items():
                            db_field = field_mapping.get(prop_key)
                            if db_field:
                                update_fields.append(f"{db_field} = ?")
                                update_values.append(new_value)
                        
                        if not update_fields:
                            continue
                        
                        # 构建完整的SQL语句
                        sql = f"UPDATE tasks SET {', '.join(update_fields)} WHERE id = ?"
                        update_values.append(task_id)
                        
                        # 执行更新
                        cursor.execute(sql, update_values)
                        updated_count += 1
                        
                    except Exception as e:
                        # 忽略单个任务的错误，继续处理下一个任务
                        self.log(f"批量编辑任务 {task_id} 时出错: {e}")
                        continue
                
                conn.commit()
                
                # 重新加载任务列表
                self.load_tasks()
                
                # 重新设置调度器
                self.setup_schedulers()
                
                # 显示批量编辑结果
                QMessageBox.information(self, "成功", f"已成功批量编辑 {updated_count} 个任务。")
                
        except Exception as e:
            # 捕获所有异常，确保程序不会崩溃
            self.log(f"批量编辑任务时出错: {e}")
            QMessageBox.critical(self, "错误", f"批量编辑任务时出错: {e}")
    
    def retry_failed_files(self):
        """重新上传失败文件"""
        try:
            task_ids = self._get_selected_task_ids()
            if not task_ids:
                QMessageBox.warning(self, "警告", "请先选择要重新上传的任务。")
                return
            
            # 获取数据库连接
            conn = self._get_db_connection()
            if conn is None:
                logger.error("无法获取数据库连接，跳过重新上传")
                return
            cursor = conn.cursor()
            
            for task_id in task_ids:
                try:
                    # 清除该任务的所有传输进度记录，以便重新上传所有文件
                    cursor.execute("DELETE FROM transfer_progress WHERE task_id = ?", (task_id,))
                    conn.commit()
                    if self.task_model:
                        self.task_model.set_task_progress(task_id, "运行中...")
                    
                    # 重新运行任务
                    self.run_task_by_id(task_id)
                except Exception as e:
                    # 忽略单个任务的错误，继续处理下一个任务
                    self.log(f"重新上传任务 {task_id} 时出错: {e}")
                    continue
        except Exception as e:
            # 捕获所有异常，确保程序不会崩溃
            self.log(f"重新上传失败文件时出错: {e}")
            QMessageBox.critical(self, "错误", f"重新上传失败文件时出错: {e}")
    
    def update_task_progress(self, file_path, status, details, task_id):
        """更新任务进度，显示带有颜色和进度条的进度信息"""
        try:
            # Model 方式：仅更新进度文本（性能更稳），需要更丰富表现可后续加 Delegate
            tid = int(task_id) if task_id is not None and str(task_id).strip() != "" else None
            if tid is not None and self.task_model:
                if status == "progress":
                    self.task_model.set_task_progress(tid, f"进度: {details}")
                else:
                    self.task_model.set_task_progress(tid, str(details))

            # 写入「传送历史」（只记录最终结果类状态，避免进度刷屏）
            if status in ("success", "error", "skipped"):
                append_transfer_log(
                    task_id=task_id,
                    file_path=file_path if (file_path and str(file_path).strip()) else None,
                    status=status,
                    detail=details if (details and str(details).strip()) else None,
                )

            # 进度类（如每 1MB 一次）不刷新筛选：会反复 invalidateFilter 拖死 UI；终态/非进度再刷新
            if status != "progress":
                self._filter_tasks_by_upload_status()
        except Exception as e:
            self.log(f"更新任务进度时出错: {e}")
    
    def on_task_finished(self, task_id, status):
        """任务完成回调"""
        try:
            skip_start_next = getattr(self, "_db_maintenance_in_progress", False)
            # 从运行中的worker列表中移除已完成的 worker
            try:
                tid_done = int(task_id)
            except Exception:
                tid_done = None
            if tid_done is not None:
                self.running_workers = [
                    w for w in self.running_workers
                    if not (hasattr(w, "task_id") and int(w.task_id) == tid_done)
                ]
            self._try_start_queued_transfer_workers()

            status_text = status
            if status == "completed":
                status_text = "完成"
            elif status == "error":
                status_text = "失败"
            elif status == "interrupted":
                status_text = "上传中断"

            try:
                tid = int(task_id)
            except Exception:
                tid = None
            if tid is not None and self.task_model:
                self.task_model.set_task_progress(tid, status_text)
            
            # 任务完成后，重新应用上传状态过滤
            self._filter_tasks_by_upload_status()

            # 维护期间不启动下一批，但要保留 pending 队列
            if skip_start_next:
                return

            # 实时监控：如果该任务有待传队列，且当前无运行中，则继续启动下一批
            try:
                tid = int(task_id)
                pending = self._realtime_pending.get(tid) if hasattr(self, "_realtime_pending") else None
                if pending:
                    # 仅当任务当前没有运行中的 worker
                    running_ids = {int(w.task_id) for w in self.running_workers if hasattr(w, "task_id")}
                    if tid not in running_ids:
                        files = list(pending)
                        pending.clear()
                        # 读取任务最新配置后启动
                        conn = self._get_db_connection()
                        if conn is not None:
                            cur = conn.cursor()
                            cur.execute(
                                """SELECT name, source_path, destination_path, file_filter, date_filter,
                                          start_date_filter, end_date_filter, duplicate_handling, copy_mode,
                                          delete_source_after_transfer
                                   FROM tasks WHERE id=?""",
                                (tid,),
                            )
                            r = cur.fetchone()
                            if r:
                                (tname, src, dst, ff, df_days, sd, ed, dup, copy_mode, del_src) = r
                                debounce_ms = self._settings_get_int("realtime_debounce_ms", 500)
                                stable_sec = self._settings_get_int("realtime_stable_seconds", 2)
                                cmp_timeout = self._settings_get_int("content_compare_timeout_sec", 20)
                                sample_kb = self._settings_get_int("content_compare_sample_kb", 64)
                                self._start_realtime_worker(
                                    task_id=tid,
                                    task_name=str(tname or ""),
                                    source_path=src,
                                    destination_path=dst,
                                    file_filter=ff,
                                    date_filter_days=int(df_days) if df_days is not None else -1,
                                    start_date_filter=sd,
                                    end_date_filter=ed,
                                    duplicate_handling=dup,
                                    copy_mode=copy_mode or "keep_structure",
                                    delete_source_after_transfer=del_src or 0,
                                    override_files=files,
                                    debounce_ms=debounce_ms,
                                    stable_sec=stable_sec,
                                    cmp_timeout=cmp_timeout,
                                    sample_kb=sample_kb,
                                )
            except Exception:
                pass
            
            self.log(f"任务 {task_id} 已完成，状态: {status_text}")
        except Exception as e:
            self.log(f"处理任务完成时出错: {e}")
    
    def closeEvent(self, event):
        """关闭事件处理"""
        # 点击右上角 X：只隐藏/最小化，不退出程序（真正退出只能走“退出”入口）
        try:
            if not getattr(self, "_force_quit", False):
                # 优先隐藏到托盘；托盘不可用则最小化
                if getattr(self, "tray_icon", None) and self.tray_icon.isVisible():
                    self.hide()
                    try:
                        self.tray_icon.showMessage("数据传送软件", "程序仍在后台运行（托盘可右键退出）。", QSystemTrayIcon.Information, 2000)
                    except Exception:
                        pass
                else:
                    self.showMinimized()
                event.ignore()
                return
        except Exception:
            # 如果读取设置失败，按原逻辑继续关闭验证
            pass

        # 检查是否需要密码验证
        if not self.conn:
            self.conn = connect_db()
        cursor = self.conn.cursor()
        cursor.execute("SELECT value FROM settings WHERE key = 'require_password_close'")
        result = cursor.fetchone()
        
        if result and result[0] == '1':
            # 需要密码验证
            password, ok = QInputDialog.getText(
                self,
                "管理密钥验证",
                "请输入密码：",
                QLineEdit.Password,
            )
            if ok:
                # 支持两种方式（向后兼容）：
                # 1) 管理密钥（动态，严格当前分钟）
                # 2) 管理员密码
                if self._validate_management_key(password) or self._validate_password(password):
                    event.accept()
                else:
                    QMessageBox.warning(self, "错误", "管理密钥/密码错误，无法关闭软件")
                    event.ignore()
            else:
                # 用户取消输入，取消关闭
                event.ignore()
        else:
            # 不需要密码验证，直接关闭
            event.accept()
    
    def _validate_password(self, password):
        """验证密码"""
        if not self.conn:
            self.conn = connect_db()
        cursor = self.conn.cursor()
        cursor.execute("SELECT password_hash FROM users WHERE username = 'admin'")
        result = cursor.fetchone()
        if result:
            admin_hash = result[0]
            input_hash = hashlib.sha256(password.encode()).hexdigest()
            return input_hash == admin_hash
        return False
    
    def _add_autostart_entry(self):
        """添加开机自启项"""
        try:
            import winreg
            # 获取当前可执行文件路径
            if getattr(sys, 'frozen', False):
                # 打包后的EXE文件
                app_path = sys.executable
            else:
                # 开发环境下的Python脚本
                app_path = sys.argv[0]
            
            # 注册表键路径
            key_path = r'SOFTWARE\Microsoft\Windows\CurrentVersion\Run'
            
            # 打开注册表键
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)
            # 添加开机自启项
            winreg.SetValueEx(key, _AUTOSTART_REGISTRY_VALUE_NAME, 0, winreg.REG_SZ, app_path)
            # 关闭注册表键
            winreg.CloseKey(key)
            
            logger.info("开机自启项添加成功")
        except Exception as e:
            logger.error(f"添加开机自启项失败: {e}")
            QMessageBox.warning(self, "错误", f"添加开机自启项失败: {e}")
    
    def _remove_autostart_entry(self, silent=False):
        """移除开机自启项"""
        try:
            import winreg
            # 注册表键路径
            key_path = r'SOFTWARE\Microsoft\Windows\CurrentVersion\Run'
            
            # 打开注册表键
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)
            # 移除开机自启项
            winreg.DeleteValue(key, _AUTOSTART_REGISTRY_VALUE_NAME)
            # 关闭注册表键
            winreg.CloseKey(key)
            
            logger.info("开机自启项移除成功")
        except FileNotFoundError:
            # 自启项不存在，忽略错误
            logger.info("开机自启项不存在，无需移除")
        except Exception as e:
            logger.error(f"移除开机自启项失败: {e}")
            if not silent:
                QMessageBox.warning(self, "错误", f"移除开机自启项失败: {e}")


# 主函数入口
if __name__ == "__main__":
    _bootstrap_app_environment()

    # 看门狗：单实例 + 不写库（避免与主程序 init_db 争用 data_transfer.db）
    if "--watchdog" in sys.argv:
        if not _acquire_watchdog_instance_lock():
            sys.exit(0)
        _run_watchdog_loop()
        sys.exit(0)

    # 主程序：先单实例，再 init_db（避免第二进程启动时撞库崩溃）
    if not _acquire_single_instance_lock():
        sys.exit(0)

    if not init_db():
        logger.error("database init failed, exiting")
        sys.exit(0)

    # 创建应用程序实例
    app = QApplication(sys.argv)
    
    # 创建并显示主窗口
    main_window = DataTransferApp()
    main_window.show()
    
    # 启动应用程序事件循环
    sys.exit(app.exec_())





