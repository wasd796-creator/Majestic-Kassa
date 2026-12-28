"""Безрамочные окна и диалоги Majestic Helper: свой заголовок, перетаскивание, ресайз."""
from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

WM_NCHITTEST = 0x0084
WM_NCLBUTTONDBLCLK = 0x00A3
HTCAPTION = 2


def start_system_move(widget: QWidget):
    """Отдать перетаскивание окна системе (Windows snap тоже работает)."""
    handle = widget.window().windowHandle()
    if handle is not None:
        handle.startSystemMove()


def message_id(message):
    """ID сообщения Windows из указателя MSG (без разбора всего MSG)."""
    try:
        offset = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 4
        return ctypes.c_uint.from_address(int(message) + offset).value
    except Exception:
        return 0


def is_caption_hit(widget: QWidget, titlebar):
    """Курсор над заголовком (не над кнопкой) — можно отдать системе HTCAPTION."""
    if titlebar is None:
        return False
    gpos = QCursor.pos()
    if not titlebar.rect().contains(titlebar.mapFromGlobal(gpos)):
        return False
    child = widget.childAt(widget.mapFromGlobal(gpos))
    return not isinstance(child, QPushButton)


def native_resize_hit(widget: QWidget, message, border=6):
    """HT-код ресайза для WM_NCHITTEST или 0, если курсор не у края окна."""
    if sys.platform != "win32":
        return 0
    try:
        msg = wintypes.MSG.from_address(int(message))
        if msg.message != WM_NCHITTEST:
            return 0
        rect = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(msg.hWnd, ctypes.byref(rect))
        x = ctypes.c_short(msg.lParam & 0xFFFF).value
        y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
        b = int(border * max(1.0, widget.devicePixelRatioF()))
        left = x < rect.left + b
        right = x >= rect.right - b
        top = y < rect.top + b
        bottom = y >= rect.bottom - b
        if top and left:
            return 13  # HTTOPLEFT
        if top and right:
            return 14  # HTTOPRIGHT
        if bottom and left:
            return 16  # HTBOTTOMLEFT
        if bottom and right:
            return 17  # HTBOTTOMRIGHT
        if left:
            return 10  # HTLEFT
        if right:
            return 11  # HTRIGHT
        if top:
            return 12  # HTTOP
        if bottom:
            return 15  # HTBOTTOM
        return 0
    except Exception:
        return 0


class DialogTitleBar(QFrame):
    """Заголовок диалога: название слева, крестик справа, перетаскивание окна."""

    def __init__(self, dialog: QDialog):
        super().__init__(dialog)
        self.setObjectName("dlgTitleBar")
        self.setFixedHeight(30)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 4)
        lay.setSpacing(6)
        title = dialog.windowTitle()
        self._drag_offset = None
        self.title_label = QLabel(title)
        self.title_label.setObjectName("dlgTitle")
        self.title_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.title_label.setToolTip(title)
        self.title_label.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self.title_label, 1)
        self.close_btn = QPushButton("✕")
        self.close_btn.setObjectName("dlgClose")
        self.close_btn.setFixedSize(26, 24)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.close_btn.setToolTip("Закрыть")
        self.close_btn.clicked.connect(dialog.close)
        lay.addWidget(self.close_btn)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = (
                event.globalPosition().toPoint()
                - self.window().frameGeometry().topLeft())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (self._drag_offset is not None
                and event.buttons() & Qt.MouseButton.LeftButton):
            self.window().move(
                event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_offset = None
        super().mouseReleaseEvent(event)


class FramelessDialog(QDialog):
    """QDialog без системной рамки: свой заголовок вставляется в начало layout."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self._titlebar = None
        self._resizable = True

    def _ensure_titlebar(self):
        if self._titlebar is not None:
            return
        lay = self.layout()
        if lay is None:
            lay = QVBoxLayout(self)
        self._titlebar = DialogTitleBar(self)
        if isinstance(lay, QVBoxLayout):
            lay.insertWidget(0, self._titlebar)
        else:
            lay.addWidget(self._titlebar)

    def showEvent(self, event):
        self._ensure_titlebar()
        super().showEvent(event)

    def nativeEvent(self, eventType, message):
        if eventType == b"windows_generic_MSG":
            mid = message_id(message)
            if mid == WM_NCHITTEST:
                if self._resizable:
                    code = native_resize_hit(self, message)
                    if code:
                        return True, code
        return super().nativeEvent(eventType, message)


_BUTTON_LABELS = {
    QMessageBox.StandardButton.Ok: "ОК",
    QMessageBox.StandardButton.Cancel: "Отмена",
    QMessageBox.StandardButton.Yes: "Да",
    QMessageBox.StandardButton.No: "Нет",
}


class _MessageDialog(FramelessDialog):
    def __init__(self, parent, title, text, buttons, default):
        super().__init__(parent)
        self._resizable = False
        self._result = QMessageBox.StandardButton.NoButton
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(360)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 16)
        root.setSpacing(14)
        label = QLabel(text)
        label.setWordWrap(True)
        label.setMinimumWidth(300)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        root.addWidget(label)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        for sb in _BUTTON_LABELS:
            if not (buttons & sb):
                continue
            btn = QPushButton(_BUTTON_LABELS[sb])
            btn.setAutoDefault(False)
            if sb in (QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.Ok):
                btn.setObjectName("primary")
            if sb == default:
                btn.setDefault(True)
                btn.setFocus()
            btn.clicked.connect(lambda _=False, b=sb: self._choose(b))
            row.addWidget(btn)
        root.addLayout(row)

    def _choose(self, button):
        self._result = button
        self.accept()

    def result_button(self):
        return self._result


class FramelessMessageBox:
    """Замена QMessageBox.warning/information/critical/question в своём оформлении."""

    StandardButton = QMessageBox.StandardButton

    @staticmethod
    def _show(parent, title, text, buttons, default=None):
        if default is None:
            default = (QMessageBox.StandardButton.Yes
                       if buttons & QMessageBox.StandardButton.Yes
                       else QMessageBox.StandardButton.Ok)
        dlg = _MessageDialog(parent, str(title or ""), str(text or ""), buttons, default)
        dlg.exec()
        return dlg.result_button()

    @staticmethod
    def warning(parent, title, text, buttons=QMessageBox.StandardButton.Ok, defaultButton=None):
        return FramelessMessageBox._show(parent, title, text, buttons, defaultButton)

    @staticmethod
    def information(parent, title, text, buttons=QMessageBox.StandardButton.Ok, defaultButton=None):
        return FramelessMessageBox._show(parent, title, text, buttons, defaultButton)

    @staticmethod
    def critical(parent, title, text, buttons=QMessageBox.StandardButton.Ok, defaultButton=None):
        return FramelessMessageBox._show(parent, title, text, buttons, defaultButton)

    @staticmethod
    def question(parent, title, text,
                 buttons=QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                 defaultButton=None):
        return FramelessMessageBox._show(parent, title, text, buttons, defaultButton)


class _InputDialog(FramelessDialog):
    def __init__(self, parent, title, label, items=None, current=0, editable=True,
                 text="", echo=None):
        super().__init__(parent)
        self._resizable = False
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(360)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 16)
        root.setSpacing(10)
        cap = QLabel(label)
        cap.setWordWrap(True)
        root.addWidget(cap)
        if items is None:
            self.edit = QLineEdit(text)
            if echo is not None:
                self.edit.setEchoMode(echo)
            root.addWidget(self.edit)
            self.edit.returnPressed.connect(self.accept)
        else:
            self.edit = QComboBox()
            self.edit.addItems([str(it) for it in items])
            self.edit.setEditable(bool(editable))
            if items:
                self.edit.setCurrentIndex(max(0, min(int(current), len(items) - 1)))
            if text:
                self.edit.setEditText(str(text))
            if editable:
                self.edit.lineEdit().returnPressed.connect(self.accept)
        root.addWidget(self.edit)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        cancel = QPushButton("Отмена")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        ok = QPushButton("ОК")
        ok.setObjectName("primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(ok)
        root.addLayout(row)

    def value(self):
        if isinstance(self.edit, QComboBox):
            return self.edit.currentText()
        return self.edit.text()


class FramelessInputDialog:
    """Замена QInputDialog.getText/getItem в своём оформлении."""

    @staticmethod
    def getText(parent=None, title="", label="", echo=None, text=""):
        dlg = _InputDialog(parent, str(title or ""), str(label or ""), text=str(text or ""),
                           echo=echo)
        ok = dlg.exec() == QDialog.DialogCode.Accepted
        return dlg.value(), ok

    @staticmethod
    def getItem(parent=None, title="", label="", items=(), current=0, editable=True):
        dlg = _InputDialog(parent, str(title or ""), str(label or ""), items=list(items or []),
                           current=current, editable=editable)
        ok = dlg.exec() == QDialog.DialogCode.Accepted
        return dlg.value(), ok
