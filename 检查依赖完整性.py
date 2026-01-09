#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
依赖完整性检查工具
用于在打包前检查所有依赖是否已正确安装
"""

import sys
import subprocess
import importlib

def check_import(module_name, package_name=None):
    """检查模块是否可以导入"""
    try:
        importlib.import_module(module_name)
        return True, None
    except ImportError as e:
        return False, str(e)

def get_package_dependencies(package_name):
    """获取包的依赖列表"""
    try:
        result = subprocess.run(
            [sys.executable, '-m', 'pip', 'show', package_name],
            capture_output=True,
            text=True,
            encoding='utf-8'
        )
        if result.returncode != 0:
            return []
        
        requires = []
        for line in result.stdout.split('\n'):
            if line.startswith('Requires:'):
                deps = line.split(':', 1)[1].strip()
                if deps:
                    requires = [d.strip() for d in deps.split(',')]
                break
        return requires
    except Exception as e:
        print(f"获取 {package_name} 依赖时出错: {e}")
        return []

def check_all_dependencies():
    """检查所有依赖"""
    print("=" * 60)
    print("依赖完整性检查工具")
    print("=" * 60)
    print()
    
    # 从 requirements.txt 读取依赖
    try:
        with open('requirements.txt', 'r', encoding='utf-8') as f:
            requirements = f.readlines()
    except FileNotFoundError:
        print("错误: 找不到 requirements.txt 文件")
        return False
    
    # 解析依赖包名
    packages = []
    for line in requirements:
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        # 提取包名（移除版本号）
        package_name = line.split('>=')[0].split('==')[0].split('>')[0].split('<')[0].strip()
        packages.append(package_name)
    
    print(f"检查 {len(packages)} 个主要依赖包...")
    print()
    
    all_ok = True
    missing_packages = []
    missing_modules = []
    
    # 检查每个包
    for package in packages:
        # 尝试不同的导入名
        import_names = [
            package,
            package.replace('-', '_'),
            package.replace('_', '-'),
        ]
        
        # 特殊处理
        if package == 'python-dateutil':
            import_names = ['dateutil'] + import_names
        elif package == 'PyQt5':
            import_names = ['PyQt5'] + import_names
        elif package == 'pyinstaller':
            import_names = ['PyInstaller'] + import_names
        
        found = False
        for import_name in import_names:
            ok, error = check_import(import_name)
            if ok:
                print(f"✓ {package:20s} -> {import_name}")
                found = True
                break
        
        if not found:
            print(f"✗ {package:20s} -> 无法导入")
            missing_packages.append(package)
            all_ok = False
    
    print()
    print("=" * 60)
    print("检查传递依赖...")
    print("=" * 60)
    print()
    
    # 检查关键包的传递依赖
    critical_packages = ['pandas', 'numpy', 'python-dateutil']
    all_dependencies = set()
    
    for package in critical_packages:
        deps = get_package_dependencies(package)
        if deps:
            print(f"{package} 的依赖: {', '.join(deps)}")
            all_dependencies.update(deps)
    
    print()
    print("检查传递依赖的导入...")
    print()
    
    # 检查传递依赖是否可以导入
    dependency_map = {
        'python-dateutil': 'dateutil',
        'six': 'six',
        'pytz': 'pytz',
    }
    
    for dep in all_dependencies:
        import_name = dependency_map.get(dep, dep.replace('-', '_'))
        ok, error = check_import(import_name)
        if ok:
            print(f"✓ {dep:20s} -> {import_name}")
        else:
            print(f"✗ {dep:20s} -> 无法导入: {error}")
            missing_modules.append((dep, import_name))
            all_ok = False
    
    print()
    print("=" * 60)
    print("检查代码中使用的关键模块...")
    print("=" * 60)
    print()
    
    # 检查代码中实际使用的模块
    code_modules = [
        ('pandas', 'pd'),
        ('numpy', 'numpy'),
        ('dateutil.parser', 'dateutil.parser'),
        ('pytz', 'pytz'),
        ('PyQt5.QtWidgets', 'PyQt5.QtWidgets'),
        ('apscheduler', 'apscheduler'),
        ('watchdog', 'watchdog'),
        ('openpyxl', 'openpyxl'),
    ]
    
    for module_name, display_name in code_modules:
        ok, error = check_import(module_name)
        if ok:
            print(f"✓ {display_name:20s}")
        else:
            print(f"✗ {display_name:20s} -> {error}")
            missing_modules.append((display_name, module_name))
            all_ok = False
    
    print()
    print("=" * 60)
    print("检查结果")
    print("=" * 60)
    print()
    
    if all_ok:
        print("✓ 所有依赖检查通过！可以开始打包。")
        return True
    else:
        print("✗ 发现缺失的依赖：")
        if missing_packages:
            print("\n缺失的主要包：")
            for pkg in missing_packages:
                print(f"  - {pkg}")
        if missing_modules:
            print("\n缺失的模块：")
            for dep, mod in missing_modules:
                print(f"  - {dep} (导入名: {mod})")
        
        print("\n建议：")
        print("1. 运行: pip install -r requirements.txt")
        print("2. 如果还有缺失，手动安装缺失的包")
        print("3. 重新运行此检查脚本")
        return False

if __name__ == '__main__':
    success = check_all_dependencies()
    sys.exit(0 if success else 1)






