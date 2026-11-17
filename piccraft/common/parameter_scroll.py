"""编辑窗口的参数区与下拉列表滚轮分流。"""

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QComboBox,QWidget


def scroll_wheel(bar,event):
    delta=event.pixelDelta().y() or event.angleDelta().y()/120*bar.singleStep()*3
    bar.setValue(round(bar.value()-delta));event.accept()


def handle_parameter_wheel(scroll,watched,event):
    if event.type()!=QEvent.Type.Wheel:return False
    if isinstance(watched,QWidget):
        for combo in scroll.findChildren(QComboBox):
            view=combo.view()
            if view.isVisible() and (watched is view or view.isAncestorOf(watched) or watched.window() is view.window()):
                scroll_wheel(view.verticalScrollBar(),event);return True
    scroll_wheel(scroll.verticalScrollBar(),event)
    return True
