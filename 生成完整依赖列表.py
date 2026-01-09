#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成完整的依赖列表
自动分析所有依赖包及其传递依赖，生成完整的 requirements.txt
"""

import sys
import subprocess
import json
import re

def get_package_info(package_name):
    """获取包的详细信息"""
    try:
        result = subprocess.run(
            [sys.executable, '-m', 'pip', 'show', package_name],
            capture_output=True,
            text=True,
            encoding='utf-8'
        )
        if result.returncode != 0:
            return None
        
        info = {}
        for line in result.stdout.split('\n'):
            if ':' in line:
                key, value = line.split(':', 1)
                key = key.strip()
                value = value.strip()
                if key == 'Requires':
                    if value:
                        info['requires'] = [d.strip() for d in value.split(',')]
                    else:
                        info['requires'] = []
                elif key == 'Version':
                    info['version'] = value
        return info
    except Exception as e:
        print(f"获取 {package_name} 信息时出错: {e}")
        return None

def get_installed_version(package_name):
    """获取已安装的包版本"""
    try:
        result = subprocess.run(
            [sys.executable, '-m', 'pip', 'show', package_name],
            capture_output=True,
            text=True,
            encoding='utf-8'
        )
        if result.returncode != 0:
            return None
        
        for line in result.stdout.split('\n'):
            if line.startswith('Version:'):
                return line.split(':', 1)[1].strip()
        return None
    except:
        return None

def analyze_dependencies(root_packages):
    """分析所有依赖"""
    all_packages = {}
    to_process = list(root_packages)
    processed = set()
    
    while to_process:
        package = to_process.pop(0)
        if package in processed:
            continue
        
        processed.add(package)
        info = get_package_info(package)
        
        if info:
            version = get_installed_version(package)
            all_packages[package] = {
                'version': version,
                'requires': info.get('requires', [])
            }
            
            # 添加依赖到待处理列表
            for dep in info.get('requires', []):
                # 移除版本号
                dep_name = re.split(r'[>=<!=]', dep)[0].strip()
                if dep_name not in processed and dep_name not in to_process:
                    to_process.append(dep_name)
    
    return all_packages

def generate_requirements(all_packages, root_packages):
    """生成 requirements.txt 内容"""
    lines = []
    lines.append("# 主要依赖（直接使用）")
    lines.append("")
    
    # 主要依赖
    for pkg in root_packages:
        if pkg in all_packages:
            version = all_packages[pkg].get('version')
            if version:
                lines.append(f"{pkg}>={version}")
            else:
                lines.append(f"{pkg}")
    
    lines.append("")
    lines.append("# 传递依赖（自动检测）")
    lines.append("")
    
    # 传递依赖
    for pkg, info in sorted(all_packages.items()):
        if pkg not in root_packages:
            version = info.get('version')
            if version:
                lines.append(f"# {pkg}>={version}  # {', '.join(info.get('requires', []))} 的依赖")
            else:
                lines.append(f"# {pkg}  # 传递依赖")
    
    return '\n'.join(lines)

def main():
    print("=" * 60)
    print("生成完整依赖列表")
    print("=" * 60)
    print()
    
    # 读取当前的 requirements.txt
    try:
        with open('requirements.txt', 'r', encoding='utf-8') as f:
            current_requirements = f.read()
    except FileNotFoundError:
        print("错误: 找不到 requirements.txt 文件")
        return
    
    # 提取主要依赖包名
    root_packages = []
    for line in current_requirements.split('\n'):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        package_name = re.split(r'[>=<!=]', line)[0].strip()
        root_packages.append(package_name)
    
    print(f"分析 {len(root_packages)} 个主要依赖包...")
    print("主要依赖:", ', '.join(root_packages))
    print()
    
    # 分析所有依赖
    print("正在分析依赖关系...")
    all_packages = analyze_dependencies(root_packages)
    
    print(f"发现 {len(all_packages)} 个包（包括传递依赖）")
    print()
    
    # 生成完整的依赖列表
    full_requirements = generate_requirements(all_packages, root_packages)
    
    # 保存到文件
    output_file = 'requirements_full.txt'
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(full_requirements)
    
    print(f"完整依赖列表已保存到: {output_file}")
    print()
    print("建议：")
    print("1. 查看 requirements_full.txt 了解所有依赖")
    print("2. 将重要的传递依赖添加到 requirements.txt")
    print("3. 运行 检查依赖完整性.py 验证依赖")

if __name__ == '__main__':
    main()






