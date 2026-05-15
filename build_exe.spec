# -*- mode: python ; coding: utf-8 -*-
# PyInstaller 打包配置文件
# 全面适配 Win7（目标部署电脑多为 Win7）
# 作者: TDG-TE:Shen.GM
#
# 必须使用 Python 3.7.9 打包，否则生成的 EXE 在 Win7 上可能无法运行
# requirements.txt 已含 Win7 版本约束（PyQt5≤5.15.9、APScheduler<3.11、numpy<1.24）

block_cipher = None

# 尝试自动收集 numpy 和 pandas 的所有依赖
try:
    from PyInstaller.utils.hooks import collect_all, copy_metadata
    # 收集 numpy 的所有子模块、数据文件和二进制文件
    numpy_datas, numpy_binaries, numpy_hiddenimports = collect_all('numpy')
    # 收集 pandas 的所有子模块、数据文件和二进制文件
    pandas_datas, pandas_binaries, pandas_hiddenimports = collect_all('pandas')
    # 收集 dateutil 的所有子模块、数据文件和二进制文件
    # 注意：pip 包名为 python-dateutil，导入名为 dateutil；PyInstaller 需用分发包名
    dateutil_datas, dateutil_binaries, dateutil_hiddenimports = [], [], []
    for pkg_name in ('python-dateutil', 'dateutil'):
        try:
            dateutil_datas, dateutil_binaries, dateutil_hiddenimports = collect_all(pkg_name)
            if dateutil_datas or dateutil_hiddenimports:
                print(f"信息: 已通过 {pkg_name} 收集 dateutil")
                break
        except Exception as e:
            continue
    if not dateutil_datas and not dateutil_hiddenimports:
        print("警告: 收集 dateutil 失败，请先执行: pip install python-dateutil")
    # 复制 python-dateutil 元数据（解决“未找到 dateutil 分发包”警告）
    try:
        dateutil_meta = copy_metadata('python-dateutil')
        dateutil_datas = list(dateutil_datas) + dateutil_meta
    except Exception:
        pass
    # 合并隐藏导入
    auto_hiddenimports = numpy_hiddenimports + pandas_hiddenimports + dateutil_hiddenimports
    # 合并数据文件（用于后面的 Analysis）
    auto_datas = numpy_datas + pandas_datas + dateutil_datas
    # 合并二进制文件（用于后面的 Analysis）
    auto_binaries = numpy_binaries + pandas_binaries + dateutil_binaries
except Exception as e:
    # 如果自动收集失败，使用手动列表
    auto_hiddenimports = []
    auto_datas = []
    auto_binaries = []
    print(f"警告: 自动收集依赖失败，使用手动列表: {e}")

# 收集所有必要的隐藏导入
hiddenimports = [
    # PyQt5 核心模块
    'PyQt5.QtCore',
    'PyQt5.QtGui',
    'PyQt5.QtWidgets',
    'PyQt5.QtPrintSupport',
    'PyQt5.sip',
    'PyQt5.QtCore.QFileSystemWatcher',
    'PyQt5.QtWidgets.QSystemTrayIcon',
    
    # APScheduler 调度器
    'apscheduler',
    'apscheduler.schedulers',
    'apscheduler.schedulers.background',
    'apscheduler.triggers',
    'apscheduler.triggers.cron',
    'apscheduler.triggers.interval',
    'apscheduler.jobstores',
    'apscheduler.executors',
    'apscheduler.events',
    
    # NumPy（Pandas 的依赖）
    'numpy',
    'numpy.core',
    'numpy.core._multiarray_umath',
    'numpy.core._multiarray_tests',
    'numpy.core.multiarray',
    'numpy.core.umath',
    'numpy.core.numeric',
    'numpy.core.arrayprint',
    'numpy.core.defchararray',
    'numpy.core.records',
    'numpy.core.memmap',
    'numpy.core.function_base',
    'numpy.core.machar',
    'numpy.core.getlimits',
    'numpy.core.shape_base',
    'numpy.core.stride_tricks',
    'numpy.linalg',
    'numpy.linalg.lapack_lite',
    'numpy.linalg._umath_linalg',
    'numpy.fft',
    'numpy.polynomial',
    'numpy.random',
    'numpy.random._pickle',
    'numpy.random._common',
    'numpy.random.bit_generator',
    'numpy.random.mtrand',
    'numpy.random._generator',
    'numpy.random._bounded_integers',
    'numpy.random._sfc64',
    'numpy.random._pcg64',
    'numpy.random._philox',
    'numpy.random._mt19937',
    
    # Pandas 数据处理
    'pandas',
    'pandas._libs',
    'pandas._libs.tslibs',
    'pandas._libs.tslibs.timedeltas',
    'pandas._libs.tslibs.nattype',
    'pandas._libs.tslibs.np_datetime',
    'pandas._libs.tslibs.offsets',
    'pandas._libs.writers',
    'pandas._libs.hashtable',
    'pandas._libs.index',
    'pandas._libs.indexing',
    'pandas._libs.internals',
    'pandas._libs.join',
    'pandas._libs.lib',
    'pandas._libs.missing',
    'pandas._libs.ops',
    'pandas._libs.parsers',
    'pandas._libs.reduction',
    'pandas._libs.reshape',
    'pandas._libs.sparse',
    'pandas._libs.testing',
    'pandas._libs.timedeltas',
    'pandas._libs.tslib',
    'pandas._libs.window',
    'pandas.io',
    'pandas.io.excel',
    'pandas.io.excel._base',
    'pandas.io.excel._openpyxl',
    'pandas.io.common',
    'pandas.io.formats',
    'pandas.io.formats.format',
    'pandas.io.formats.printing',
    
    # OpenPyXL Excel 支持
    'openpyxl',
    'openpyxl.cell',
    'openpyxl.workbook',
    'openpyxl.worksheet',
    
    # Watchdog 文件监控
    'watchdog',
    'watchdog.observers',
    'watchdog.observers.polling',
    'watchdog.events',
    'watchdog.utils',
    'watchdog.observers.winapi',
    'watchdog.observers.read_directory_changes',
    
    # Python 标准库
    'sqlite3',
    'hashlib',
    'logging',
    'datetime',
    'fnmatch',
    're',
    'traceback',
    'winreg',
    'threading',
    'queue',
    'collections',
    'json',
    'urllib',
    'urllib.parse',
    
    # pandas 依赖
    'dateutil',
    'dateutil.parser',
    'dateutil.relativedelta',
    'dateutil.tz',
    'dateutil.easter',
    'dateutil.rrule',
    'dateutil.utils',
    'six',  # dateutil 的依赖
    'pytz',
    'pytz.tzinfo',
    'pytz.exceptions',
] + auto_hiddenimports  # 添加自动收集的模块

a = Analysis(
    ['数据传送软件 (带多选和Cron定时).py'],
    pathex=[],
    binaries=auto_binaries,  # 包含 numpy 和 pandas 的二进制文件
    datas=auto_datas,  # 包含 numpy 和 pandas 的数据文件
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'matplotlib',  # 排除不需要的库以减小体积
        'pytest',
        'IPython',
        'jupyter',
        'scipy',  # 排除不需要的科学计算库
        # 排除 pywin32/win32com：部署机常因 DLL 缺失导致启动崩溃（pyi_rth_win32comgenpy）
        'win32com',
        'pythoncom',
        'pywintypes',
        'pywin32',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# excludes pywin32 后若仍打入 win32com 运行时钩子，启动期会执行 pyi_rth_win32comgenpy 并 DLL 加载失败
try:
    from PyInstaller.building.datastruct import TOC

    _scripts_filtered = [e for e in a.scripts if e[0] != "pyi_rth_win32comgenpy"]
    a.scripts = TOC(_scripts_filtered)
except Exception:
    pass

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='数据传送软件',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # Win7 兼容性：禁用 UPX 压缩
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # 不显示控制台窗口（GUI 程序）
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,  # 可以添加图标文件路径，例如: 'icon.ico'
    version_file=None,
    uac_admin=False,  # 不需要管理员权限（可根据需要修改）
)

