"""Let the surrounding scroll area handle the wheel over closed controls."""
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import QApplication, QComboBox, QLineEdit, QSpinBox


class LinkInput(QLineEdit):
    multiple_links = pyqtSignal(list)

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.StandardKey.Paste):
            lines = [s for s in QApplication.clipboard().text().splitlines() if s.strip()]
            if len(lines) > 1:
                self.multiple_links.emit(lines)
                event.accept()
                return
        super().keyPressEvent(event)


class ComboBox(QComboBox):
    def wheelEvent(self, event):
        if self.view().isVisible():
            super().wheelEvent(event)
        else:
            event.ignore()


class SpinBox(QSpinBox):
    def wheelEvent(self, event):
        event.ignore()
