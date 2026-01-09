#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""简单测试HelpDocumentationWindow类"""

import sys
import os

# 添加当前目录到Python路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    # 尝试导入主程序文件
    import imp
    from PyQt5.QtWidgets import QApplication
    
    # 手动加载模块
    main_module_file = os.path.join(os.path.dirname(__file__), '数据传送软件 (带多选和Cron定时).py')
    
    # 创建QApplication实例
    app = QApplication(sys.argv)
    
    # 直接执行主程序文件中的HelpDocumentationWindow
    with open(main_module_file, 'r', encoding='utf-8') as f:
        exec(f.read())
        
    print("模块加载成功")
    
except Exception as e:
    print(f"导入模块时出错: {e}")
    import traceback
    traceback.print_exc()

sys.exit(0)