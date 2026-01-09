#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
从PyInstaller打包的exe文件中提取源代码
作者: TDG-TE:Shen.GM
"""

import os
import sys
import zipfile
import tempfile
import shutil
from pathlib import Path

try:
    import pyinstxtractor
except ImportError:
    print("需要安装 pyinstxtractor 工具")
    print("请运行: pip install pyinstxtractor")
    sys.exit(1)

def extract_from_exe(exe_path, output_dir="extracted_source"):
    """从exe文件中提取源代码"""
    exe_path = Path(exe_path)
    if not exe_path.exists():
        print(f"错误: 文件不存在: {exe_path}")
        return False
    
    output_dir = Path(output_dir)
    output_dir.mkdir(exist_ok=True)
    
    print(f"正在从 {exe_path} 提取源代码...")
    print(f"输出目录: {output_dir.absolute()}")
    
    try:
        # 使用pyinstxtractor提取
        sys.argv = ['pyinstxtractor.py', str(exe_path)]
        pyinstxtractor.main()
        
        # 查找提取的目录（通常是exe文件名加上_extracted）
        extracted_dir = exe_path.parent / f"{exe_path.stem}_extracted"
        
        if extracted_dir.exists():
            print(f"\n找到提取目录: {extracted_dir}")
            
            # 查找PYZ文件（Python字节码压缩包）
            pyz_files = list(extracted_dir.glob("*.pyz"))
            if pyz_files:
                print(f"找到PYZ文件: {pyz_files[0]}")
                extract_from_pyz(pyz_files[0], output_dir)
            
            # 查找.pyc文件
            pyc_files = list(extracted_dir.rglob("*.pyc"))
            if pyc_files:
                print(f"找到 {len(pyc_files)} 个.pyc文件")
                extract_pyc_files(pyc_files, output_dir)
            
            # 查找原始.py文件（如果有）
            py_files = list(extracted_dir.rglob("*.py"))
            if py_files:
                print(f"找到 {len(py_files)} 个.py文件")
                for py_file in py_files:
                    dest = output_dir / py_file.relative_to(extracted_dir)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(py_file, dest)
                    print(f"  复制: {py_file.name} -> {dest}")
            
            print(f"\n提取完成！源代码保存在: {output_dir.absolute()}")
            return True
        else:
            print("错误: 未找到提取目录")
            return False
            
    except Exception as e:
        print(f"提取过程中出错: {e}")
        import traceback
        traceback.print_exc()
        return False

def extract_from_pyz(pyz_path, output_dir):
    """从PYZ文件中提取.pyc文件"""
    print(f"\n正在从PYZ文件提取: {pyz_path}")
    
    try:
        # PYZ文件实际上是一个zip文件
        with zipfile.ZipFile(pyz_path, 'r') as zip_ref:
            zip_ref.extractall(output_dir / "pyz_extracted")
            print(f"PYZ内容已提取到: {output_dir / 'pyz_extracted'}")
    except Exception as e:
        print(f"提取PYZ文件时出错: {e}")

def extract_pyc_files(pyc_files, output_dir):
    """提取并反编译.pyc文件"""
    print(f"\n正在处理.pyc文件...")
    
    try:
        # 尝试使用uncompyle6反编译
        try:
            import uncompyle6
            from uncompyle6 import decompile_file
            
            pyc_output_dir = output_dir / "decompiled"
            pyc_output_dir.mkdir(exist_ok=True)
            
            for pyc_file in pyc_files[:10]:  # 只处理前10个，避免太多
                try:
                    rel_path = pyc_file.relative_to(pyc_file.parents[2])
                    output_path = pyc_output_dir / rel_path.with_suffix('.py')
                    output_path.parent.mkdir(parents=True, exist_ok=True)
                    
                    with open(output_path, 'w', encoding='utf-8') as f:
                        decompile_file(str(pyc_file), f)
                    
                    print(f"  反编译: {pyc_file.name} -> {output_path.name}")
                except Exception as e:
                    print(f"  跳过 {pyc_file.name}: {e}")
                    
        except ImportError:
            print("未安装uncompyle6，无法反编译.pyc文件")
            print("请运行: pip install uncompyle6")
            print("或者手动复制.pyc文件到输出目录")
            
            # 至少复制.pyc文件
            for pyc_file in pyc_files[:10]:
                rel_path = pyc_file.relative_to(pyc_file.parents[2])
                output_path = output_dir / "pyc_files" / rel_path
                output_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(pyc_file, output_path)
                print(f"  复制: {pyc_file.name}")
                
    except Exception as e:
        print(f"处理.pyc文件时出错: {e}")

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
    print("PyInstaller EXE 源代码提取工具")
    print("=" * 60)
    
    success = extract_from_exe(exe_path, output_dir)
    
    if success:
        print("\n" + "=" * 60)
        print("提示:")
        print("1. 如果提取的是.pyc文件，需要安装uncompyle6进行反编译")
        print("2. 反编译后的代码可能需要手动调整")
        print("3. 建议与当前源代码进行对比验证")
        print("=" * 60)
    else:
        print("\n提取失败，请检查错误信息")

if __name__ == "__main__":
    main()
