#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
直接测试HelpDocumentationWindow类的打印功能
"""

import sys
import os
from PyQt5.QtWidgets import QApplication

# 添加当前目录到Python路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 直接从主程序文件导入HelpDocumentationWindow类
from imp import load_source

# 加载主程序文件
main_file_path = os.path.join(os.path.dirname(__file__), '数据传送软件 (带多选和Cron定时).py')
main_module = load_source('main_app', main_file_path)

# 获取HelpDocumentationWindow类
HelpDocumentationWindow = main_module.HelpDocumentationWindow

def main():
    app = QApplication(sys.argv)
    
    # 创建帮助文档窗口实例
    window = HelpDocumentationWindow()
    window.show()
    
    # 输出提示信息
    print("帮助文档窗口已启动")
    print("请按以下步骤测试打印功能:")
    print("1. 在帮助窗口中选择任意标签页")
    print("2. 点击工具栏上的'打印'按钮")
    print("3. 在弹出的打印对话框中选择打印机并点击'打印'")
    print("4. 检查是否能正常打印文档内容")
    
    sys.exit(app.exec_())

if __name__ == "__main__":
    main()