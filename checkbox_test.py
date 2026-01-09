import sys
from PyQt5.QtWidgets import QApplication, QDialog, QFormLayout, QCheckBox, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QDateTimeEdit
from PyQt5.QtCore import QDateTime

class CheckBoxTest(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("QCheckBox测试")
        self.resize(400, 300)
        self.setup_ui()
    
    def setup_ui(self):
        layout = QFormLayout(self)
        
        # 测试普通复选框
        self.normal_checkbox = QCheckBox("普通复选框")
        layout.addRow(self.normal_checkbox)
        
        # 测试带有控件组的复选框
        self.group_checkbox = QCheckBox("启用时间范围")
        self.group_checkbox.setCheckable(True)  # 明确设置为可勾选
        self.group_checkbox.setEnabled(True)    # 确保复选框本身是启用的
        
        # 创建时间控件
        start_date_edit = QDateTimeEdit()
        start_date_edit.setDateTime(QDateTime.currentDateTime().addDays(-7))
        start_date_edit.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        end_date_edit = QDateTimeEdit()
        end_date_edit.setDateTime(QDateTime.currentDateTime())
        end_date_edit.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        
        # 创建控件组
        date_range_layout = QVBoxLayout()
        date_range_layout.addWidget(QLabel("时间范围设置"))
        
        start_layout = QHBoxLayout()
        start_layout.addWidget(QLabel("开始时间:"))
        start_layout.addWidget(start_date_edit)
        date_range_layout.addLayout(start_layout)
        
        end_layout = QHBoxLayout()
        end_layout.addWidget(QLabel("结束时间:"))
        end_layout.addWidget(end_date_edit)
        date_range_layout.addLayout(end_layout)
        
        date_range_widget = QWidget()
        date_range_widget.setLayout(date_range_layout)
        date_range_widget.setEnabled(False)  # 默认禁用
        
        # 连接信号 - 确保在添加到布局前连接
        self.group_checkbox.toggled.connect(date_range_widget.setEnabled)
        
        # 添加到布局
        layout.addRow(self.group_checkbox)
        layout.addRow(date_range_widget)

if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = CheckBoxTest()
    window.show()
    sys.exit(app.exec_())