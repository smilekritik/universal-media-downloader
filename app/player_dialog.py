"""Optional, isolated browser for pages that assemble their players in JavaScript."""
from PyQt6.QtCore import Qt, QUrl, pyqtSignal
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout
from PyQt6.QtWebEngineCore import (QWebEnginePage, QWebEngineProfile, QWebEngineSettings,
                                   QWebEngineUrlRequestInterceptor)
from PyQt6.QtWebEngineWidgets import QWebEngineView

from .controls import ComboBox


class StreamObserver(QWebEngineUrlRequestInterceptor):
    found = pyqtSignal(str, str)

    def interceptRequest(self, info):
        url = info.requestUrl()
        if url.scheme() not in ('http', 'https') or info.requestMethod() != b'GET':
            return
        if not url.path().lower().endswith(('.m3u8', '.mpd', '.mp4', '.webm')):
            return
        # Only normal media URLs. Never export cookies, authorization or license requests.
        origin = info.initiator()
        referer = origin.toString() if origin.scheme() in ('http', 'https') else ''
        self.found.emit(url.toString(QUrl.ComponentFormattingOption.FullyEncoded), referer)


class PlayerPage(QWebEnginePage):
    def javaScriptConsoleMessage(self, *args):
        # Third-party console output can contain private session data.
        pass

    def acceptNavigationRequest(self, url, kind, main_frame):
        return url.scheme() in ('https', 'http', 'about', 'blob', 'data')


class PlayerDialog(QDialog):
    def __init__(self, url, translator, parent=None):
        super().__init__(parent)
        tr = translator.translate
        self.setWindowTitle(f"{tr('player_button')} · {QUrl(url).host()}")
        self.resize(1080, 760)
        layout = QVBoxLayout(self)
        hint = QLabel(tr('player_hint'))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        # Qt deletes children in creation order. The page must go before its profile.
        self.view = QWebEngineView(self)
        self.profile = QWebEngineProfile(self)
        self.observer = StreamObserver(self.profile)
        self.profile.setUrlRequestInterceptor(self.observer)
        page = PlayerPage(self.profile, self.view)
        self.view.setPage(page)
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        layout.addWidget(self.view, 1)
        actions = QHBoxLayout()
        self.streams = ComboBox()
        self.streams.setPlaceholderText(tr('player_wait'))
        self.streams.currentIndexChanged.connect(self.selection_changed)
        self.tr_select = tr('choose_stream')
        self.streams.setSizeAdjustPolicy(ComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.streams.setAccessibleName(tr('source_streams'))
        actions.addWidget(self.streams, 1)
        reset = QPushButton(tr('reset_streams'))
        reset.clicked.connect(self.clear_streams)
        actions.addWidget(reset)
        cancel = QPushButton(tr('cancel'))
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        self.quick_download = False
        self.choose = QPushButton(tr('download_with_options'))
        self.choose.clicked.connect(self.accept)
        actions.addWidget(self.choose)
        self.download = QPushButton(tr('download_now'))
        self.download.setObjectName('ActionButton')
        self.download.clicked.connect(self.download_now)
        actions.addWidget(self.download)
        self.selection_changed(-1)
        layout.addLayout(actions)
        self.urls = set()
        self.playlists = 0
        self.observer.found.connect(self.add_stream, Qt.ConnectionType.QueuedConnection)
        self.view.setUrl(QUrl(url))

    def download_now(self):
        self.quick_download = True
        self.accept()

    def selection_changed(self, index):
        self.choose.setEnabled(index >= 0)
        self.download.setEnabled(index >= 0)

    def clear_streams(self):
        self.urls.clear()
        self.playlists = 0
        self.streams.clear()
        self.selection_changed(-1)

    def add_stream(self, url, referer):
        if url in self.urls or len(self.urls) >= 100:
            return
        link = QUrl(url)
        if link.host() == 'adlook.tv' or link.host().endswith('.adlook.tv'):
            return
        self.urls.add(url)
        kind = link.path().rsplit('.', 1)[-1].lower()
        label = {'m3u8': 'HLS', 'mpd': 'DASH'}.get(kind, kind.upper())
        name = f'{label}   {link.host()}   {link.fileName()[:60]}   #{len(self.urls)}'
        if kind in ('m3u8', 'mpd'):
            self.streams.insertItem(self.playlists, name, (url, referer))
            self.playlists += 1
        else:
            self.streams.addItem(name, (url, referer))
        self.streams.setPlaceholderText(self.tr_select)

    def done(self, result):
        self.view.stop()
        self.view.page().setAudioMuted(True)
        super().done(result)
