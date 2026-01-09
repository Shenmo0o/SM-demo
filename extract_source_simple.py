#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
简化版：从PyInstaller打包的exe文件中提取源代码
使用pyi-archive_viewer工具
"""

import os
import sys
import subprocess
import zipfile
import tempfile
from pathlib import Path

def extract_with_pyi_archive_viewer(exe_path, output_dir="extracted_source"):
    """使用pyi-archive_viewer提取"""
    exe_path = Path(exe_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(exist_ok=True)
    
    print(f"正在从 {exe_path} 提取源代码...")
    print(f"输出目录: {output_dir.absolute()}")
    
    # 查找pyi-archive_viewer工具
    venv_script = Path("venv/Scripts/pyi-archive_viewer.exe")
    if not venv_script.exists():
        print("错误: 未找到 pyi-archive_viewer.exe")
        print("请确保在项目根目录运行此脚本")
        return False
    
    try:
        # 使用pyi-archive_viewer列出内容
        print("\n正在列出exe文件内容...")
        result = subprocess.run(
            [str(venv_script), str(exe_path)],
            input="l\nq\n",
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='ignore'
        )
        
        print(result.stdout)
        
        # 尝试提取主程序文件
        print("\n正在提取主程序文件...")
        extract_result = subprocess.run(
            [str(venv_script), str(exe_path)],
            input="x 数据传送软件 (带多选和Cron定时).pyc\nq\n",
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='ignore',
            cwd=str(output_dir)
        )
        
        print(extract_result.stdout)
        
        # 检查是否提取成功
        extracted_files = list(output_dir.glob("*.pyc"))
        if extracted_files:
            print(f"\n成功提取 {len(extracted_files)} 个文件")
            print("注意: 提取的是.pyc文件，需要反编译为.py文件")
            return True
        else:
            print("\n未找到主程序文件，尝试其他方法...")
            return extract_from_pyz_direct(exe_path, output_dir)
            
    except Exception as e:
        print(f"提取过程中出错: {e}")
        import traceback
        traceback.print_exc()
        return False

def extract_from_pyz_direct(exe_path, output_dir):
    """直接从exe中查找PYZ数据"""
    print("\n尝试直接从exe文件中查找Python字节码...")
    
    try:
        # PyInstaller打包的exe文件包含一个zip结构
        # 查找PYZ-00.pyz标记
        with open(exe_path, 'rb') as f:
            data = f.read()
            
        # 查找PK标记（zip文件头）
        pk_positions = []
        pos = 0
        while True:
            pos = data.find(b'PK', pos)
            if pos == -1:
                break
            pk_positions.append(pos)
            pos += 1
        
        if pk_positions:
            print(f"找到 {len(pk_positions)} 个可能的zip结构")
            # 尝试从最后一个位置提取（通常是PYZ文件）
            for i, pos in enumerate(pk_positions[-3:], 1):  # 尝试最后3个
                try:
                    with tempfile.NamedTemporaryFile(delete=False, suffix='.zip') as tmp:
                        tmp.write(data[pos:])
                        tmp_path = tmp.name
                    
                    try:
                        with zipfile.ZipFile(tmp_path, 'r') as zip_ref:
                            files = zip_ref.namelist()
                            print(f"\n尝试 {i}: 找到 {len(files)} 个文件")
                            
                            # 查找.pyc文件
                            pyc_files = [f for f in files if f.endswith('.pyc')]
                            if pyc_files:
                                print(f"找到 {len(pyc_files)} 个.pyc文件")
                                
                                # 提取主程序文件
                                main_files = [f for f in pyc_files if '数据传送软件' in f or '__main__' in f]
                                if main_files:
                                    for main_file in main_files[:5]:  # 只提取前5个
                                        zip_ref.extract(main_file, output_dir)
                                        print(f"  提取: {main_file}")
                                    
                                    return True
                    finally:
                        os.unlink(tmp_path)
                except:
                    continue
        
        print("未能从exe中直接提取文件")
        return False
        
    except Exception as e:
        print(f"直接提取时出错: {e}")
        return False

def main():
    """主函数"""
    exe_path = "dist/数据传送软件.exe"
    
    if len(sys.argv) > 1:
        exe_path = sys.argv[1]
    
    if len(sys.argv) > 2:
        output_dir = sys.argv[2]
    else:
        output_dir = "extracted_source"
    
    print("=" * 60)
    print("PyInstaller EXE 源代码提取工具 (简化版)")
    print("=" * 60)
    
    success = extract_with_pyi_archive_viewer(exe_path, output_dir)
    
    if success:
        print("\n" + "=" * 60)
        print("提取完成！")
        print("\n下一步:")
        print("1. 如果提取的是.pyc文件，需要反编译")
        print("2. 安装反编译工具: pip install uncompyle6")
        print("3. 运行反编译: uncompyle6 extracted_source/*.pyc")
        print("=" * 60)
    else:
        print("\n提取失败")
        print("\n建议:")
        print("1. 检查exe文件是否存在")
        print("2. 确认exe文件是PyInstaller打包的")
        print("3. 当前源代码文件应该就是打包时使用的源代码")

if __name__ == "__main__":
    main()
