# -*- mode: python ; coding: utf-8 -*-
#
# 32 位稳定优先打包方案（onedir）
# - 目的：提升 32 位 Python 环境下打包成功率（避免 onefile + 大依赖导致的内存峰值/无声退出）
# - 输出：dist\数据传送软件\数据传送软件.exe  （目录版）
#

block_cipher = None

# 尝试自动收集 numpy / pandas / dateutil 的依赖
try:
    from PyInstaller.utils.hooks import collect_all, copy_metadata

    numpy_datas, numpy_binaries, numpy_hiddenimports = collect_all("numpy")
    pandas_datas, pandas_binaries, pandas_hiddenimports = collect_all("pandas")

    dateutil_datas, dateutil_binaries, dateutil_hiddenimports = [], [], []
    for pkg_name in ("python-dateutil", "dateutil"):
        try:
            dateutil_datas, dateutil_binaries, dateutil_hiddenimports = collect_all(pkg_name)
            if dateutil_datas or dateutil_hiddenimports:
                print(f"信息: 已通过 {pkg_name} 收集 dateutil")
                break
        except Exception:
            continue
    try:
        dateutil_meta = copy_metadata("python-dateutil")
        dateutil_datas = list(dateutil_datas) + dateutil_meta
    except Exception:
        pass

    auto_hiddenimports = numpy_hiddenimports + pandas_hiddenimports + dateutil_hiddenimports
    auto_datas = numpy_datas + pandas_datas + dateutil_datas
    auto_binaries = numpy_binaries + pandas_binaries + dateutil_binaries
except Exception as e:
    auto_hiddenimports = []
    auto_datas = []
    auto_binaries = []
    print(f"警告: 自动收集依赖失败，使用手动列表: {e}")


hiddenimports = [
    # PyQt5 核心模块
    "PyQt5.QtCore",
    "PyQt5.QtGui",
    "PyQt5.QtWidgets",
    "PyQt5.QtPrintSupport",
    "PyQt5.sip",
    "PyQt5.QtCore.QFileSystemWatcher",
    "PyQt5.QtWidgets.QSystemTrayIcon",

    # APScheduler 调度器
    "apscheduler",
    "apscheduler.schedulers",
    "apscheduler.schedulers.background",
    "apscheduler.triggers",
    "apscheduler.triggers.cron",
    "apscheduler.triggers.interval",
    "apscheduler.jobstores",
    "apscheduler.executors",
    "apscheduler.events",

    # Watchdog 文件监控
    "watchdog",
    "watchdog.observers",
    "watchdog.observers.polling",
    "watchdog.events",
    "watchdog.utils",
    "watchdog.observers.winapi",
    "watchdog.observers.read_directory_changes",

    # 标准库/常用依赖
    "sqlite3",
    "hashlib",
    "logging",
    "datetime",
    "fnmatch",
    "re",
    "traceback",
    "winreg",
    "threading",
    "queue",
    "collections",
    "json",
    "urllib",
    "urllib.parse",

    # pandas 依赖
    "dateutil",
    "dateutil.parser",
    "dateutil.relativedelta",
    "dateutil.tz",
    "dateutil.easter",
    "dateutil.rrule",
    "dateutil.utils",
    "six",
    "pytz",
    "pytz.tzinfo",
    "pytz.exceptions",
] + auto_hiddenimports


a = Analysis(
    ["数据传送软件 (带多选和Cron定时).py"],
    pathex=[],
    binaries=auto_binaries,
    datas=auto_datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "matplotlib",
        "pytest",
        "IPython",
        "jupyter",
        "scipy",
        # 排除 pywin32/win32com：避免部署机触发 pyi_rth_win32comgenpy 并报 DLL load failed
        "win32com",
        "pythoncom",
        "pywintypes",
        "pywin32",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# 同 64 位 spec：去掉 win32com genpy 运行时钩子，避免与 excludes 冲突导致启动崩溃
try:
    from PyInstaller.building.datastruct import TOC

    _scripts_filtered = [e for e in a.scripts if e[0] != "pyi_rth_win32comgenpy"]
    a.scripts = TOC(_scripts_filtered)
except Exception:
    pass

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

# 关键：32 位采用 onedir，降低 onefile 的峰值内存/占用风险
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="数据传送软件",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="数据传送软件",
)

