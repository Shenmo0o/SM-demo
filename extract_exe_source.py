#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
从PyInstaller打包的exe文件中提取源代码
"""

import os
import sys
import zipfile
import struct
import tempfile
from pathlib import Path

def find_pyz_in_exe(exe_path):
    """在exe文件中查找PYZ数据"""
    print("正在分析exe文件结构...")
    
    with open(exe_path, 'rb') as f:
        data = f.read()
    
    # PyInstaller的exe文件结构：
    # 1. 可执行文件头
    # 2. Python脚本（如果有）
    # 3. PYZ数据（zip格式，包含.pyc文件）
    
    # 查找PK标记（zip文件头）
    pk_positions = []
    pos = 0
    while True:
        pos = data.find(b'PK', pos)
        if pos == -1:
            break
        # 检查是否是有效的zip文件头
        if pos + 4 < len(data):
            # ZIP文件头应该是 PK\x03\x04 或 PK\x05\x06
            if data[pos+2:pos+4] in [b'\x03\x04', b'\x05\x06', b'\x07\x08']:
                pk_positions.append(pos)
        pos += 1
    
    print(f"找到 {len(pk_positions)} 个可能的zip结构")
    
    # 尝试从每个位置提取
    for i, pos in enumerate(pk_positions, 1):
        try:
            print(f"\n尝试位置 {i} (偏移: {pos})...")
            # 尝试读取zip文件
            with tempfile.NamedTemporaryFile(delete=False, suffix='.zip') as tmp:
                tmp.write(data[pos:])
                tmp_path = tmp.name
            
            try:
                with zipfile.ZipFile(tmp_path, 'r') as zip_ref:
                    files = zip_ref.namelist()
                    print(f"  找到 {len(files)} 个文件")
                    
                    # 查找.pyc文件
                    pyc_files = [f for f in files if f.endswith('.pyc')]
                    if pyc_files:
                        print(f"  找到 {len(pyc_files)} 个.pyc文件")
                        return tmp_path, zip_ref, pyc_files
            except zipfile.BadZipFile:
                os.unlink(tmp_path)
                continue
            except Exception as e:
                print(f"  错误: {e}")
                os.unlink(tmp_path)
                continue
                
        except Exception as e:
            print(f"  处理位置 {i} 时出错: {e}")
            continue
    
    return None, None, None

def extract_pyc_files(zip_path, zip_ref, pyc_files, output_dir):
    """提取.pyc文件"""
    output_dir = Path(output_dir)
    output_dir.mkdir(exist_ok=True)
    
    print(f"\n正在提取文件到: {output_dir.absolute()}")
    
    extracted_count = 0
    main_files = []
    
    for pyc_file in pyc_files:
        try:
            # 查找主程序文件
            if '数据传送软件' in pyc_file or '__main__' in pyc_file or 'main' in pyc_file.lower():
                main_files.append(pyc_file)
            
            # 提取文件
            output_path = output_dir / pyc_file.replace('/', '_')
            output_path.parent.mkdir(parents=True, exist_ok=True)
            
            with zip_ref.open(pyc_file) as src, open(output_path, 'wb') as dst:
                dst.write(src.read())
            
            extracted_count += 1
            if extracted_count <= 10:  # 只显示前10个
                print(f"  提取: {pyc_file}")
                
        except Exception as e:
            print(f"  提取 {pyc_file} 时出错: {e}")
    
    print(f"\n总共提取了 {extracted_count} 个文件")
    
    if main_files:
        print(f"\n找到 {len(main_files)} 个可能的主程序文件:")
        for f in main_files[:5]:
            print(f"  - {f}")
    
    return extracted_count > 0

def main():
    """主函数"""
    exe_path = Path("dist/数据传送软件.exe")
    
    if not exe_path.exists():
        print(f"错误: 文件不存在: {exe_path}")
        return
    
    output_dir = Path("extracted_source")
    output_dir.mkdir(exist_ok=True)
    
    print("=" * 60)
    print("从EXE提取源代码")
    print("=" * 60)
    print(f"EXE文件: {exe_path.absolute()}")
    print(f"输出目录: {output_dir.absolute()}")
    print()
    
    # 查找PYZ数据
    zip_path, zip_ref, pyc_files = find_pyz_in_exe(exe_path)
    
    if zip_path and pyc_files:
        print(f"\n成功找到 {len(pyc_files)} 个.pyc文件")
        
        # 提取文件
        success = extract_pyc_files(zip_path, zip_ref, pyc_files, output_dir)
        
        if success:
            print("\n" + "=" * 60)
            print("提取完成！")
            print("\n下一步:")
            print("1. 提取的文件是.pyc格式（Python字节码）")
            print("2. 需要反编译为.py源代码")
            print("3. 安装反编译工具: pip install uncompyle6")
            print("4. 运行反编译命令查看示例")
            print("=" * 60)
            
            # 尝试反编译主文件
            try_decompile(output_dir)
        else:
            print("\n提取失败")
    else:
        print("\n未能从exe中找到Python字节码文件")
        print("可能的原因:")
        print("1. exe文件不是PyInstaller打包的")
        print("2. exe文件结构已损坏")
        print("3. 使用了特殊的打包方式")

def try_decompile(output_dir):
    """尝试反编译.pyc文件"""
    print("\n尝试反编译.pyc文件...")
    
    try:
        import uncompyle6
        from uncompyle6 import decompile_file
        
        pyc_files = list(Path(output_dir).glob("*.pyc"))
        if not pyc_files:
            print("未找到.pyc文件")
            return
        
        decompiled_dir = Path(output_dir) / "decompiled"
        decompiled_dir.mkdir(exist_ok=True)
        
        print(f"找到 {len(pyc_files)} 个.pyc文件，开始反编译...")
        
        success_count = 0
        for pyc_file in pyc_files[:5]:  # 只反编译前5个
            try:
                output_file = decompiled_dir / f"{pyc_file.stem}.py"
                
                with open(output_file, 'w', encoding='utf-8') as f:
                    decompile_file(str(pyc_file), f)
                
                print(f"  反编译成功: {pyc_file.name} -> {output_file.name}")
                success_count += 1
            except Exception as e:
                print(f"  反编译失败 {pyc_file.name}: {e}")
        
        if success_count > 0:
            print(f"\n成功反编译 {success_count} 个文件")
            print(f"反编译后的源代码在: {decompiled_dir.absolute()}")
        else:
            print("\n反编译失败，可能需要其他工具")
            
    except ImportError:
        print("未安装uncompyle6，跳过反编译")
        print("安装命令: pip install uncompyle6")
    except Exception as e:
        print(f"反编译时出错: {e}")

if __name__ == "__main__":
    main()
