# -*- coding: utf-8 -*-
"""
启动主程序的辅助脚本
"""
import sys
import os
import importlib.util

# 设置工作目录
script_dir = os.path.dirname(os.path.abspath(__file__))
os.chdir(script_dir)

# Windows venv：避免 Qt 找不到 platform plugin windows（须在 exec 主程序前设置）
if sys.platform == 'win32' and not os.environ.get('QT_QPA_PLATFORM_PLUGIN_PATH'):
    try:
        spec = importlib.util.find_spec('PyQt5')
        if spec and getattr(spec, 'origin', None):
            root = os.path.dirname(spec.origin)
            for sub in ('Qt5', 'Qt'):
                plat = os.path.join(root, sub, 'plugins', 'platforms')
                if os.path.isdir(plat):
                    os.environ['QT_QPA_PLATFORM_PLUGIN_PATH'] = plat
                    break
    except Exception:
        pass

# 主程序文件名
main_file = "数据传送软件 (带多选和Cron定时).py"

# 检查文件是否存在
if not os.path.exists(main_file):
    print(f"错误：找不到文件 {main_file}")
    sys.exit(1)

# 运行主程序
print(f"正在启动主程序: {main_file}")
print("=" * 60)

try:
    # 读取并执行主程序
    with open(main_file, 'r', encoding='utf-8') as f:
        code = f.read()
    exec(compile(code, main_file, 'exec'), {'__name__': '__main__', '__file__': main_file})
except Exception as e:
    print(f"启动程序时出错: {e}")
    import traceback
    traceback.print_exc()
    input("\n按 Enter 键退出...")
