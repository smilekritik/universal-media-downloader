from PyQt6.QtCore import QSize, Qt, QTimer
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QListWidget, QListWidgetItem
from .safe_text import tooltip
from .covers import Covers, display_title, fallback, platform_name


class HistoryGrid(QListWidget):
    def __init__(self, settings=None):
        super().__init__()
        self.setViewMode(self.ViewMode.IconMode)
        self.setMovement(self.Movement.Static)
        self.setResizeMode(self.ResizeMode.Adjust)
        self.setSelectionMode(self.SelectionMode.ExtendedSelection)
        self.setGridSize(QSize(238, 198))
        self.setIconSize(QSize(224, 126))
        self.setWordWrap(True)
        self.setVerticalScrollMode(self.ScrollMode.ScrollPerPixel)
        self.setObjectName('HistoryGrid')
        self.covers = Covers(settings)
        self.pending = set()
        self.rendered = set()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(60)
        self.timer.timeout.connect(self._visible_covers)
        self.verticalScrollBar().valueChanged.connect(lambda: self.timer.start())

    def populate(self, entries, translator, theme):
        self.clear()
        self.rendered.clear()
        placeholders = {}
        metrics = self.fontMetrics()
        for entry in entries:
            title = display_title(entry['url'], entry['title'])
            platform = platform_name(entry['url'], entry['platform'])
            if platform not in placeholders:
                placeholders[platform] = QIcon(fallback(platform, theme))
            status = translator.translate(f"status_{entry['status']}", translator.translate('status_unknown'))
            label = metrics.elidedText(title, Qt.TextElideMode.ElideRight, 212)
            caption = ' · '.join(filter(None, (platform, entry['date'][:10], status)))
            pix = self.covers.cache.get(entry.get('file_path') or entry['url'])
            item = QListWidgetItem(QIcon(pix) if pix else placeholders[platform],
                                   label + '\n' + metrics.elidedText(caption, Qt.TextElideMode.ElideRight, 212))
            item.setData(Qt.ItemDataRole.UserRole, entry)
            item.setToolTip(tooltip(title + '\n' + entry['url']))
            self.addItem(item)
        self.timer.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.timer.start()

    def _visible_covers(self):
        if not self.isVisible():
            return
        area = self.viewport().rect()
        for row in range(self.count()):
            if len(self.pending) >= 2:
                break
            item = self.item(row)
            if not area.intersects(self.visualItemRect(item)):
                continue
            entry = item.data(Qt.ItemDataRole.UserRole)
            path, url = entry.get('file_path'), entry['url']
            key = path or url
            if not key or key in self.rendered or key in self.pending:
                continue
            self.pending.add(key)
            self.covers.request(path, url, lambda pix, k=key: self._ready(k, pix))

    def _ready(self, key, pix):
        self.pending.discard(key)
        self.rendered.add(key)
        if pix:
            icon = QIcon(pix)
            for row in range(self.count()):
                item = self.item(row)
                entry = item.data(Qt.ItemDataRole.UserRole)
                if (entry.get('file_path') or entry['url']) == key:
                    item.setIcon(icon)
        self.timer.start()

    def showEvent(self, event):
        super().showEvent(event)
        self.timer.start()
