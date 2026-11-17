"""自动视觉设计软件的桌面入口。运行：python main.py。"""

import sys
from html import escape
from pathlib import Path

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtGui import QImageReader
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QMainWindow, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
    QDialog, QDialogButtonBox, QTextBrowser,
)

from piccraft.common.editor import EditorWindow, ImagePreview
from piccraft.hollow.hollow_editor import HollowEditor

if QCoreApplication.instance() is None:
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)


APP_NAME = "PicCraft自动视觉设计"
OPEN_SOURCE_PROJECTS = (
    ("Paper Shaders", "https://github.com/paper-design/shaders"),
    ("MobileSAM", "https://github.com/ChaoningZhang/MobileSAM"),
    ("MobileSAM ONNX（Acly 导出）", "https://huggingface.co/Acly/MobileSAM"),
    ("U²-Net", "https://github.com/xuebinqin/U-2-Net"),
    ("YuNet / OpenCV Zoo", "https://github.com/opencv/opencv_zoo"),
    ("OpenCV", "https://github.com/opencv/opencv"),
    ("Qt for Python / PySide6", "https://doc.qt.io/qtforpython-6/"),
    ("ONNX Runtime", "https://github.com/microsoft/onnxruntime"),
    ("NumPy", "https://github.com/numpy/numpy"),
    ("Pillow", "https://github.com/python-pillow/Pillow"),
)


MODES = (
    ("镂空拼接", "选择镂空图案，将挖出的照片碎片拼接到纯色区域。"),
    ("半调风格", "选择半调网点、条纹玻璃或 CMYK 印刷，为照片生成滤镜效果。"),
    ("数码监控", "离线识别人脸、手动编辑监控框，添加标签或主体符号化效果。"),
    ("背景拼贴", "识别照片主体，搭配背景图案、填色与横竖线或曲线边界。"),
    ("数码故障", "对天空或框选区域添加压缩故障，或叠加终端文字与故障效果。"),
)


class HomeWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.image_path = None
        self.source_image = None
        self.editors = set()
        self.mode_buttons = []
        self._developer_dialog = None
        self.setWindowTitle(APP_NAME)
        self.resize(1080, 760)
        self.setMinimumSize(820, 680)

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(32, 26, 32, 22)
        layout.setSpacing(18)

        title = QLabel(APP_NAME)
        title.setObjectName("title")
        layout.addWidget(title)
        subtitle = QLabel("导入一张照片，选择你想尝试的视觉风格。")
        subtitle.setObjectName("muted")
        layout.addWidget(subtitle)

        image_panel = QFrame()
        image_panel.setObjectName("panel")
        image_row = QHBoxLayout(image_panel)
        image_row.setContentsMargins(22, 22, 22, 22)
        image_row.setSpacing(26)

        self.image_row = image_row
        self.home_preview = QLabel("图片预览区域")
        self.home_preview.setObjectName("placeholder")
        self.home_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.home_preview.setMinimumSize(280, 190)
        self.home_preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        image_row.addWidget(self.home_preview, 3)

        import_column = QVBoxLayout()
        import_column.setSpacing(12)
        import_column.addStretch()
        import_title = QLabel("你的照片")
        import_title.setObjectName("sectionTitle")
        import_column.addWidget(import_title)
        hint = QLabel("选择电脑中的照片开始。\n支持 PNG、JPG、JPEG、BMP、WebP。")
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        import_column.addWidget(hint)
        self.import_button = QPushButton("导入照片")
        self.import_button.setObjectName("primary")
        self.import_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.import_button.clicked.connect(self.choose_image)
        import_column.addWidget(self.import_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.file_label = QLabel("尚未选择照片")
        self.file_label.setObjectName("muted")
        self.file_label.setWordWrap(True)
        self.file_label.setTextFormat(Qt.TextFormat.PlainText)
        import_column.addWidget(self.file_label)
        import_column.addStretch()
        image_row.addLayout(import_column, 2)
        layout.addWidget(image_panel, 1)

        section = QLabel("选择模式")
        section.setObjectName("sectionTitle")
        layout.addWidget(section)
        mode_container = QWidget()
        grid = QGridLayout(mode_container)
        grid.setContentsMargins(0,0,0,0)
        grid.setSpacing(14)
        for index, (name, description) in enumerate(MODES):
            card = QFrame()
            card.setObjectName("panel")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(18, 16, 18, 16)
            card_layout.setSpacing(10)
            button = QPushButton(name)
            button.setMinimumHeight(40)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda checked=False, i=index: self.select_mode(i))
            self.mode_buttons.append(button)
            card_layout.addWidget(button)
            text = QLabel(description)
            text.setWordWrap(True)
            text.setObjectName("muted")
            card_layout.addWidget(text)
            grid.addWidget(card, index // 2, index % 2)
        mode_scroll = QScrollArea()
        mode_scroll.setWidgetResizable(True)
        mode_scroll.setFrameShape(QFrame.Shape.NoFrame)
        mode_scroll.setMinimumHeight(230)
        mode_scroll.setWidget(mode_container)
        layout.addWidget(mode_scroll,1)

        self.selection_label = QLabel("当前模式：尚未选择")
        self.selection_label.setObjectName("muted")
        layout.addWidget(self.selection_label)
        self.developer_button = QPushButton("开发者信息")
        self.developer_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.developer_button.setStyleSheet("""
            QPushButton { background: transparent; border: none; color: #646b76;
                          font-size: 12px; padding: 2px 8px; text-align: center; }
            QPushButton:hover, QPushButton:focus { color: #355d9f; text-decoration: underline; }
        """)
        self.developer_button.clicked.connect(self.show_developer_info)
        layout.addWidget(self.developer_button, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.statusBar().showMessage("就绪")

    def show_developer_info(self):
        if self._developer_dialog is not None:
            self._developer_dialog.raise_()
            self._developer_dialog.activateWindow()
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("开发者信息")
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.resize(720, 540)
        layout = QVBoxLayout(dialog)
        browser = QTextBrowser()
        browser.setAccessibleName("开发者与开源项目信息")
        browser.setOpenExternalLinks(True)
        rows = ["<p><b>2026 SCUT 软件工程设计</b><br>陈秋如 周丹璐 隆雯涛</p>",
                "<p><b>使用的开源项目与依赖</b></p>"]
        for name, url in OPEN_SOURCE_PROJECTS:
            rows.append(f'<p>{escape(name)}　<a href="{escape(url, quote=True)}">{escape(url)}</a></p>')
        palette_url = "https://github.com/OneWave-AI/claude-skills/tree/main/color-palette-extractor"
        rows.append(f'<p><b>配色方法参考</b><br>Color Palette Extractor　<a href="{palette_url}">{palette_url}</a></p>')
        browser.setHtml("".join(rows))
        layout.addWidget(browser)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("关闭")
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        self._developer_dialog = dialog
        dialog.finished.connect(lambda _: setattr(self, "_developer_dialog", None))
        dialog.open()

    def choose_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择照片", "",
            "图片 (*.png *.jpg *.jpeg *.bmp *.webp);;所有文件 (*)",
        )
        if path:
            reader = QImageReader(path)
            reader.setAutoTransform(True)
            image = reader.read()
            if image.isNull():
                QMessageBox.warning(self, "无法打开照片", reader.errorString())
                return
            self.image_path = Path(path)
            self.source_image = image
            preview = ImagePreview(image)
            self.image_row.replaceWidget(self.home_preview, preview)
            self.home_preview.hide()
            self.home_preview.deleteLater()
            self.home_preview = preview
            self.file_label.setText(self.image_path.name)
            self.file_label.setToolTip(str(self.image_path))
            self.import_button.setText("更换照片")
            self.statusBar().showMessage("已选择照片")

    def select_mode(self, index):
        if self.source_image is None:
            QMessageBox.information(self, "请先导入照片", "导入照片后，再选择想使用的模式。")
            return
        for i, button in enumerate(self.mode_buttons):
            button.setChecked(i == index)
        self.selection_label.setText(f"当前模式：{MODES[index][0]}")
        self.statusBar().showMessage(f"已选择{MODES[index][0]}")
        for editor in self.editors:
            if editor.mode_index == index and editor.source_cache_key == self.source_image.cacheKey():
                editor.showNormal() if editor.isMinimized() else editor.show()
                editor.raise_()
                editor.activateWindow()
                return
        if index==1:
            from piccraft.halftone.halftone_editor import HalftoneEditor
            window_class=HalftoneEditor
        elif index==2:
            from piccraft.surveillance.surveillance_editor import SurveillanceEditor
            window_class=SurveillanceEditor
        elif index==3:
            from piccraft.collage.outline_editor import OutlineEditor
            window_class=OutlineEditor
        elif index==4:
            from piccraft.glitch.glitch_editor import GlitchEditor
            window_class=GlitchEditor
        else:
            window_class = HollowEditor if index == 0 else EditorWindow
        editor = window_class(self.source_image, self.image_path, index, MODES[index][0], self)
        self.editors.add(editor)
        editor.editingDiscarded.connect(lambda window=editor: self.editors.discard(window))
        editor.destroyed.connect(lambda _=None, window=editor: self.editors.discard(window))
        editor.show()


STYLE = """
QWidget { font-family: "Microsoft YaHei UI", "Microsoft YaHei"; font-size: 14px; color: #25282d; }
QMainWindow { background: #f5f6f8; }
QLabel#title { font-size: 26px; font-weight: 600; }
QLabel#sectionTitle { font-size: 17px; font-weight: 600; }
QLabel#muted { color: #646b76; }
QFrame#panel { background: white; border: 1px solid #dfe3e8; border-radius: 8px; }
QLabel#placeholder { background: #f7f8fa; border: 1px dashed #c8ced7; border-radius: 5px; color: #9299a4; }
QPushButton { background: #f7f8fa; border: 1px solid #d5dae2; border-radius: 5px; padding: 10px 18px; text-align: left; }
QPushButton:hover { background: #edf0f5; border-color: #a9b3c2; }
QPushButton:checked { background: #eaf0ff; color: #294d91; border-color: #688ac5; }
QPushButton#primary { background: #355d9f; color: white; border-color: #355d9f; }
QPushButton#primary:hover { background: #294d89; }
QPushButton:focus { border: 2px solid #688ac5; }
QPushButton:disabled { color: #969ca5; background: #f3f4f6; border-color: #e1e4e9; }
QStatusBar { background: #f5f6f8; color: #646b76; }
"""


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    window = HomeWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
