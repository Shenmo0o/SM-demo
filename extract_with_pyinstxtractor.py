#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
使用pyinstxtractor从exe提取源代码
"""

import os
import sys
import shutil
from pathlib import Path

def extract_with_pyinstxtractor(exe_path, output_dir="extracted_source"):
    """使用pyinstxtractor提取"""
    try:
        import pyinstxtractor
    except ImportError:
        print("需要安装 pyinstxtractor")
        print("运行: pip install pyinstxtractor")
        return False
    
    exe_path = Path(exe_path)
    output_dir = Path(output_dir)
    
    print("=" * 60)
    print("使用 pyinstxtractor 提取源代码")
    print("=" * 60)
    print(f"EXE文件: {exe_path.absolute()}")
    print()
    
    # 保存原始参数
    original_argv = sys.argv[:]
    
    try:
        # 设置pyinstxtractor的参数
        sys.argv = ['pyinstxtractor', str(exe_path)]
        
        # 运行pyinstxtractor
        pyinstxtractor.main()
        
        # 查找提取的目录
        extracted_dir = exe_path.parent / f"{exe_path.stem}_extracted"
        
        if extracted_dir.exists():
            print(f"\n成功提取到: {extracted_dir}")
            
            # 查找主程序文件
            main_pyc = None
            for pattern in ['*数据传送软件*.pyc', '*__main__*.pyc', '*main*.pyc']:
                matches = list(extracted_dir.rglob(pattern))
                if matches:
                    main_pyc = matches[0]
                    break
            
            # 查找PYZ文件
            pyz_files = list(extracted_dir.glob("*.pyz"))
            
            print(f"\n找到:")
            print(f"  - 提取目录: {extracted_dir}")
            if main_pyc:
                print(f"  - 主程序文件: {main_pyc}")
            if pyz_files:
                print(f"  - PYZ文件: {len(pyz_files)} 个")
            
            # 复制到输出目录
            if output_dir.exists():
                shutil.rmtree(output_dir)
            shutil.copytree(extracted_dir, output_dir)
            print(f"\n文件已复制到: {output_dir.absolute()}")
            
            # 尝试反编译
            if main_pyc:
                try_decompile_pyc(main_pyc, output_dir)
            elif pyz_files:
                extract_from_pyz(pyz_files[0], output_dir)
            
            return True
        else:
            print("\n未找到提取目录")
            return False
            
    except Exception as e:
        print(f"\n提取过程中出错: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        # 恢复原始参数
        sys.argv = original_argv

def extract_from_pyz(pyz_path, output_dir):
    """从PYZ文件提取"""
    print(f"\n正在从PYZ文件提取: {pyz_path}")
    
    import zipfile
    
    pyz_output = Path(output_dir) / "pyz_extracted"
    pyz_output.mkdir(exist_ok=True)
    
    try:
        with zipfile.ZipFile(pyz_path, 'r') as zip_ref:
            files = zip_ref.namelist()
            print(f"PYZ中包含 {len(files)} 个文件")
            
            # 查找主程序
            main_files = [f for f in files if '数据传送软件' in f or '__main__' in f]
            if main_files:
                print(f"找到 {len(main_files)} 个可能的主程序文件")
                for f in main_files[:5]:
                    zip_ref.extract(f, pyz_output)
                    print(f"  提取: {f}")
            
            # 提取所有.pyc文件（限制数量）
            pyc_files = [f for f in files if f.endswith('.pyc')]
            if pyc_files:
                print(f"找到 {len(pyc_files)} 个.pyc文件")
                for f in pyc_files[:20]:  # 只提取前20个
                    zip_ref.extract(f, pyz_output)
        
        print(f"PYZ内容已提取到: {pyz_output}")
        
        # 尝试反编译主文件
        main_pyc_files = list(pyz_output.rglob("*数据传送软件*.pyc"))
        if main_pyc_files:
            try_decompile_pyc(main_pyc_files[0], output_dir)
            
    except Exception as e:
        print(f"提取PYZ时出错: {e}")

def try_decompile_pyc(pyc_path, output_dir):
    """尝试反编译.pyc文件"""
    print(f"\n正在反编译: {pyc_path}")
    
    try:
        import uncompyle6
        from uncompyle6 import decompile_file
        
        decompiled_dir = Path(output_dir) / "decompiled"
        decompiled_dir.mkdir(exist_ok=True)
        
        output_file = decompiled_dir / f"{pyc_path.stem}_recovered.py"
        
        with open(output_file, 'w', encoding='utf-8') as f:
            decompile_file(str(pyc_path), f)
        
        print(f"反编译成功!")
        print(f"恢复的源代码: {output_file.absolute()}")
        
        # 显示文件大小
        size = output_file.stat().st_size
        print(f"文件大小: {size:,} 字节")
        
        # 显示前几行
        with open(output_file, 'r', encoding='utf-8') as f:
            lines = f.readlines()[:20]
            print(f"\n前20行预览:")
            print("-" * 60)
            for i, line in enumerate(lines, 1):
                print(f"{i:3d}: {line.rstrip()}")
            print("-" * 60)
        
        return True
        
    except ImportError:
        print("未安装 uncompyle6")
        print("安装命令: pip install uncompyle6")
        return False
    except Exception as e:
        print(f"反编译失败: {e}")
        import traceback
        traceback.print_exc()
        return False

def main():
    """主函数"""
    exe_path = "dist/数据传送软件.exe"
    
    if len(sys.argv) > 1:
        exe_path = sys.argv[1]
    
    if not Path(exe_path).exists():
        print(f"错误: 文件不存在: {exe_path}")
        return
    
    output_dir = "extracted_source"
    if len(sys.argv) > 2:
        output_dir = sys.argv[2]
    
    success = extract_with_pyinstxtractor(exe_path, output_dir)
    
    if success:
        print("\n" + "=" * 60)
        print("提取完成！")
        print("=" * 60)
    else:
        print("\n提取失败")

if __name__ == "__main__":
    main()
