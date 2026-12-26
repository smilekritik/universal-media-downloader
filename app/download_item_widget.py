import os
import logging
from PyQt6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QLabel,
                             QProgressBar, QPushButton, QMenu, QFrame, QSizePolicy)
from .flow_layout import FlowLayout
from PyQt6.QtGui import QPixmap, QIcon, QAction
from PyQt6.QtCore import QEvent, QSize, Qt, pyqtSignal
from .download_task import DownloadTask
from .media_options import choice_label, youtube_id
from .format_dialog import audio_fields, codec_name, language_name
from .ydl_options import error_hint
from .threads import is_certificate_error
from .timecode import format_timecode
from . import paths
from .covers import display_title, fallback, platform_name, tile
from .safe_text import plain_label, tooltip


logger = logging.getLogger(__name__)


class DownloadItemWidget(QWidget):
    remove_requested = pyqtSignal()
    open_folder_requested = pyqtSignal()
    copy_link_requested = pyqtSignal()
    start_or_retry_requested = pyqtSignal()
    trim_requested = pyqtSignal()
    format_requested = pyqtSignal()
    player_requested = pyqtSignal()
    selection_requested = pyqtSignal(object)
    height_needed = pyqtSignal(int)

    def __init__(self, task: DownloadTask, translator, theme='dark'):
        super().__init__()
        self.task = task
        self.translator = translator
        self.theme = theme
        self.has_cover = False
        self._reported_height = -1
        self.setObjectName('DownloadItem')
        self.initUI()
        self.connect_signals()
        self.update_ui()

    def initUI(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(16, 14, 16, 14)
        main_layout.setSpacing(15)

        self.thumbnail_label = QLabel()
        self.thumbnail_label.setFixedSize(128, 72)
        self.thumbnail_label.setObjectName('Thumbnail')
        self.thumbnail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._show_placeholder()
        main_layout.addWidget(self.thumbnail_label)

        info_layout = QVBoxLayout()
        info_layout.setSpacing(5)

        self.title_label = QLabel(self.task.title)
        self.title_label.setObjectName('TitleLabel')
        self.title_label.setWordWrap(True)
        plain_label(self.title_label)

        self.url_label = QLabel(self.task.url)
        self.url_label.setObjectName('UrlLabel')
        self.url_label.setWordWrap(True)
        self.url_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        plain_label(self.url_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(8)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setValue(0)
        self.progress_bar.setObjectName('ItemProgressBar')

        status_row = QHBoxLayout()
        status_row.setSpacing(6)
        self.state_icon = QLabel()
        self.state_icon.setFixedSize(16, 16)
        status_row.addWidget(self.state_icon)

        self.status_label = QLabel()
        self.status_label.setObjectName('StatusLabelItem')
        plain_label(self.status_label)
        # A completed card can carry a long note (skipped subtitles, failed
        # trim); wrapping keeps it readable at the minimum window width.
        self.status_label.setWordWrap(True)
        status_row.addWidget(self.status_label, 1)
        for label in (self.title_label, self.url_label, self.status_label):
            policy = label.sizePolicy()
            policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
            label.setSizePolicy(policy)

        # На виду, а не только в меню по правой кнопке: по карточке в
        # загрузчике правой кнопкой почти никто не жмёт.
        self.quality_button = QPushButton(self.translator.translate('card_quality'))
        self.quality_button.setObjectName('CardButton')
        self.quality_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.trim_button = QPushButton(self.translator.translate('card_trim'))
        self.trim_button.setObjectName('CardButton')
        self.trim_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_button = QPushButton(self.translator.translate('card_open'))
        self.open_button.setObjectName('CardButton')
        self.open_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_button = QPushButton(self.translator.translate('download_now'))
        self.start_button.setObjectName('CardStart')
        self.start_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.details_button = QPushButton(self.translator.translate('details'))
        self.details_button.setObjectName('CardButton')
        self.player_button = QPushButton(self.translator.translate('change_stream'))
        self.player_button.setToolTip(self.translator.translate('change_stream_hint'))
        self.player_button.setObjectName('CardButton')
        self.player_button.clicked.connect(self.player_requested.emit)
        self.details_button.clicked.connect(self.show_details)
        actions = FlowLayout(margin=0, h_spacing=6, v_spacing=5)
        for button in (self.quality_button, self.trim_button, self.open_button, self.details_button,
                       self.player_button, self.start_button):
            actions.addWidget(button)

        info_layout.addWidget(self.title_label)
        info_layout.addWidget(self.url_label)
        info_layout.addWidget(self.progress_bar)
        info_layout.addLayout(status_row)
        info_layout.addLayout(actions)

        main_layout.addLayout(info_layout, 1)

        self.remove_button = QPushButton()
        self.remove_button.setFixedSize(24, 24)
        self.remove_button.setIconSize(QSize(14, 14))
        self.remove_button.setObjectName('RemoveButton')
        self.remove_button.setToolTip(self.translator.translate('remove_from_list'))

        close_icon_path = paths.icon_path('close', self.theme)
        if os.path.exists(close_icon_path):
            icon = QIcon(close_icon_path)
            if not icon.isNull():
                self.remove_button.setIcon(icon)
            else:
                logger.warning(f"Не удалось загрузить иконку, хотя файл существует: {close_icon_path}")
                self.remove_button.setText('X')
        else:
            logger.warning(f"Файл иконки не найден: {close_icon_path}")
            self.remove_button.setText('X')

        main_layout.addWidget(self.remove_button)

        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self.show_context_menu)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_title()
        self._report_height()

    def _fit_title(self):
        title = display_title(self.task.url, self.task.title)
        width = self.title_label.width()
        metrics = self.title_label.fontMetrics()
        if self.isVisible() and width > 0 and metrics.horizontalAdvance(title) > width:
            title = metrics.elidedText(title, Qt.TextElideMode.ElideRight, width)
        self.title_label.setText(title)

    def event(self, event):
        handled = super().event(event)
        if event.type() == QEvent.Type.LayoutRequest:
            # Fonts and style are applied after the first resize, so the height
            # computed there can be stale.
            self._report_height()
        return handled

    def _report_height(self):
        """Tells the list how tall the card must be at its current width.

        The list item keeps the size hint it was given, so a label that wraps
        onto a second line would otherwise be cut off.
        """
        if self.width() <= 0:
            return
        height = self.heightForWidth(self.width())
        if height > 0 and height != self._reported_height:
            self._reported_height = height
            self.height_needed.emit(height)

    def mousePressEvent(self, event):
        """Передаёт клик списку, чтобы работало выделение с Shift и Ctrl.

        Карточка закрывает собой элемент списка и забирает все нажатия себе,
        поэтому без этого выделить несколько загрузок было нельзя.
        """
        self.selection_requested.emit(event.modifiers())
        super().mousePressEvent(event)

    def show_context_menu(self, pos):
        menu = QMenu(self)
        act_open = QAction(self.translator.translate('open_save_folder'), self)
        act_copy = QAction(self.translator.translate('copy_link'), self)
        act_start = QAction(self.translator.translate(self.task.player_action or 'download_now'), self)
        act_trim = QAction(self.translator.translate('trim_menu'), self)
        act_format = QAction(self.translator.translate('format_menu'), self)
        act_remove = QAction(self.translator.translate('remove_from_list'), self)

        act_open.triggered.connect(self.open_folder_requested.emit)
        act_copy.triggered.connect(self.copy_link_requested.emit)
        act_start.triggered.connect(self.start_or_retry_requested.emit)
        act_trim.triggered.connect(self.trim_requested.emit)
        act_format.triggered.connect(self.format_requested.emit)
        act_remove.triggered.connect(self.remove_requested.emit)

        is_startable = self.task.status in (
            DownloadTask.Status.PENDING, DownloadTask.Status.ERROR, DownloadTask.Status.STOPPED)
        act_start.setEnabled(is_startable)
        # Качающееся видео уже режется по прежним меткам.
        act_trim.setEnabled(self.can_trim() and is_startable)
        # Форматы приходят вместе со сведениями о видео.
        act_format.setEnabled(is_startable and self.can_choose())

        is_completed = self.task.status == DownloadTask.Status.COMPLETED
        act_open.setEnabled(is_completed)

        menu.addAction(act_start)
        menu.addAction(act_format)
        menu.addAction(act_trim)
        menu.addAction(act_open)
        menu.addAction(act_copy)
        menu.addSeparator()
        menu.addAction(act_remove)
        menu.exec(self.mapToGlobal(pos))

    def connect_signals(self):
        self.task.info_updated.connect(self.update_ui)
        self.task.status_changed.connect(self.update_ui)
        self.task.progress_updated.connect(self.on_progress_update)
        self.task.thumbnail_loaded.connect(self.set_thumbnail)
        self.remove_button.clicked.connect(self.remove_requested.emit)
        self.quality_button.clicked.connect(self.format_requested.emit)
        self.start_button.clicked.connect(self.start_or_retry_requested.emit)
        self.trim_button.clicked.connect(self.trim_requested.emit)
        self.open_button.clicked.connect(self.open_folder_requested.emit)

    def on_progress_update(self, percent, text):
        self.progress_bar.setValue(percent)
        self.status_label.setText(text)
        self._report_height()

    def _show_placeholder(self):
        source = platform_name(self.task.url, self.task.platform)
        self.thumbnail_label.setPixmap(fallback(source, self.theme, compact=True))

    def refresh_theme(self, theme):
        self.theme = theme
        if not self.has_cover:
            self._show_placeholder()
        self.remove_button.setIcon(QIcon(paths.icon_path('close', theme)))
        self._apply_state_look(self.task.status)

    def set_thumbnail(self, pixmap):
        if not pixmap or pixmap.isNull():
            return
        self.has_cover = True
        scaled_pixmap = QPixmap.fromImage(tile(pixmap.toImage())).scaled(self.thumbnail_label.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation)
        self.thumbnail_label.setPixmap(scaled_pixmap)

    # Три семьи цветов, чтобы список сортировался взглядом: идёт работа —
    # бирюза, ждёт очереди — синий, закончилось — зелёный, красный или
    # приглушённый. Иконка и вид полосы подтверждают то же самое.
    STATE_LOOK = {
        DownloadTask.Status.FETCHING_INFO: ('#5aa9ff', 'link', 'busy'),
        DownloadTask.Status.PENDING: ('#5aa9ff', 'history', 'hidden'),
        DownloadTask.Status.DOWNLOADING: ('#4ecdc4', 'download', 'progress'),
        # У обработки есть настоящий счёт — бегущая полоса противоречила бы
        # подписи «осталось 1 мин 20 сек».
        DownloadTask.Status.PROCESSING: ('#4ecdc4', 'settings', 'progress'),
        DownloadTask.Status.COMPLETED: ('#40c463', 'check-circle', 'hidden'),
        DownloadTask.Status.ERROR: ('#ff6b6b', 'error', 'hidden'),
        DownloadTask.Status.STOPPED: ('#565b63', 'pause', 'frozen'),
    }

    def _apply_state_look(self, status):
        colour, icon_name, bar = self.STATE_LOOK.get(
            status, ('#565b63', 'file', 'hidden'))

        self.state_icon.setPixmap(
            QIcon(paths.icon_path(icon_name, self.theme)).pixmap(QSize(16, 16)))

        if bar == 'hidden':
            self.progress_bar.setVisible(False)
            return

        self.progress_bar.setVisible(True)
        if bar == 'busy':
            # Бегунок без конкретного значения: работа идёт, но доля неизвестна.
            self.progress_bar.setRange(0, 0)
        else:
            # progress и frozen: значение приходит извне, у frozen оно замирает.
            self.progress_bar.setRange(0, 100)

        self.progress_bar.setStyleSheet(
            f'QProgressBar::chunk {{ background-color: {colour}; border-radius: 3px; }}')

    def _clip_badge(self):
        """Подпись о выбранном куске, чтобы обрезка не была невидимой."""
        if not self.task.has_clip:
            return ''
        start = (format_timecode(self.task.clip_start) if self.task.clip_start is not None
                 else self.translator.translate('trim_from_start'))
        end = (format_timecode(self.task.clip_end) if self.task.clip_end is not None
               else self.translator.translate('trim_to_end'))
        return self.translator.translate('trim_badge').format(start=start, end=end)

    def _subtitle(self):
        """Platform and duration when available."""
        parts = []
        if self.task.player_provider or self.task.background_player:
            provider = self.task.player_provider or 'Alloha'
            parts.append(self.translator.translate('main_player') if provider == 'Main' else provider)
            if self.task.background_player:
                parts.append(self.translator.translate('background_player'))
        else:
            parts.append(platform_name(self.task.url, self.task.platform))
        if self.task.duration:
            parts.append(format_timecode(self.task.duration))
        if self.task.coub_outputs:
            key = 'coub_both' if len(self.task.coub_outputs) > 1 else (
                'coub_loop' if self.task.coub_looped else 'coub_once')
            parts.append(self.translator.translate(key))
        return '  ·  '.join(parts)

    def show_details(self):
        from PyQt6.QtWidgets import QMessageBox
        box = QMessageBox(self)
        box.setWindowTitle(self.translator.translate('details'))
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(self.task.error_details)
        box.exec()

    def stream_summary(self, streams):
        lines = []
        for kind, values in streams.items():
            fields = [self.translator.translate(f'mode_{kind}')]
            if kind == 'video':
                width, height = values.get('width'), values.get('height')
                if height:
                    fields.append(f'{width} × {height}' if width else f'{height}p')
                if values.get('fps'):
                    fields.append(f"{values['fps']:.2f}".rstrip('0').rstrip('.') + ' ' + self.translator.translate('fps_unit'))
            elif values.get('language'):
                fields.append(language_name(values['language'], self.translator.translate))
            if values.get('codec'):
                fields.append(codec_name(values['codec']) if kind == 'video' else values['codec'].upper())
            if values.get('rate'):
                fields.append(f"{values['rate']:.0f} " + self.translator.translate('rate_unit'))
            if kind == 'audio' and values.get('audio_channels'):
                fields.append(f"{values['audio_channels']} " + self.translator.translate('channel_unit'))
            lines.append(' · '.join(fields))
        return '\n'.join(lines)

    def can_trim(self):
        return bool(self.task.video_id) and self.task.choice not in ('thumbnail', 'original', 'silent')

    def can_choose(self):
        return bool(self.task.formats or self.task.audio_formats or self.task.thumbnail_urls
                    or (self.task.choice == 'thumbnail' and youtube_id(self.task.url)))

    def update_translations(self):
        tr = self.translator.translate
        if self.task.warning_key:
            self.task.warning_message = tr(self.task.warning_key)
        if self.task.status == DownloadTask.Status.ERROR:
            task = self.task
            hint = error_hint(task.error_details, self.translator, embedded=bool(task.media_url))
            if is_certificate_error(task.error_details):
                task.error_message = tr('cert_error_hint')
            elif task.error_key:
                task.error_message = tr(task.error_key).format(**task.error_values)
            elif hint:
                task.error_message = hint
            elif task.error_stage == 'info':
                task.error_message = tr('player_error' if task.can_open_player else 'error_getting_info')
            elif task.error_stage == 'download':
                task.error_message = tr('download_failed')
        self.details_button.setText(tr('details'))
        self.player_button.setText(tr('change_stream'))
        self.player_button.setToolTip(tr('change_stream_hint'))
        self.quality_button.setText(tr('card_quality'))
        self.trim_button.setText(tr('card_trim'))
        self.open_button.setText(tr('card_open'))
        self.remove_button.setToolTip(tr('remove_from_list'))
        self.update_ui()

    def update_ui(self):
        self.url_label.setToolTip(tooltip(self.task.url))
        choice = choice_label(self.task.choice, self.translator)
        if self.task.choice == 'best' and self.task.video_stream:
            choice = ''
        marks = [m for m in (choice, self.task.format_label, self._clip_badge()) if m]
        if self.task.track_summary:
            marks.extend(filter(None, audio_fields(self.task.track_summary, self.translator.translate)[:3]))
        suffix = '  ·  '.join(marks)
        self._fit_title()
        self.title_label.setToolTip(tooltip(display_title(self.task.url, self.task.title)))
        streams = self.stream_summary(self.task.file_details)
        source = self.stream_summary(self.task.stream_details)
        meta = self._subtitle()
        if streams:
            meta += '\n' + streams
        elif suffix:
            meta += '  ·  ' + suffix
        if source and (not streams or self.task.choice.startswith('mp3-')):
            meta += '\n' + self.translator.translate('source_streams') + ' · ' + source
        self.url_label.setText(meta)
        status = self.task.status
        self.details_button.setVisible(status == DownloadTask.Status.ERROR and bool(self.task.error_details))
        self.player_button.setVisible(status == DownloadTask.Status.ERROR and self.task.can_open_player)
        self._apply_state_look(status)

        # Прячем, а не гасим: неактивная кнопка заставляет гадать, почему
        # она не нажимается.
        before_start = status in (DownloadTask.Status.PENDING,
                                  DownloadTask.Status.ERROR,
                                  DownloadTask.Status.STOPPED)
        self.start_button.setVisible(before_start and not self.task.auto_start)
        self.start_button.setText(self.translator.translate(self.task.player_action or (
            'download_now' if status == DownloadTask.Status.PENDING else 'retry_one')))
        self.start_button.setToolTip(self.translator.translate('retry_hint') if status in (
            DownloadTask.Status.ERROR, DownloadTask.Status.STOPPED) else self.start_button.text())
        self.quality_button.setVisible(before_start and self.can_choose() and not self.task.auto_start)
        self.trim_button.setVisible(before_start and status != DownloadTask.Status.ERROR
                                    and self.can_trim() and not self.task.auto_start)
        self.open_button.setVisible(status == DownloadTask.Status.COMPLETED)

        status_text_map = {
            DownloadTask.Status.PENDING: self.translator.translate(
                'select_source_pending' if self.task.player_action else 'status_pending'),
            DownloadTask.Status.FETCHING_INFO: self.translator.translate(
                'route_switching' if self.task.switching_player else 'status_fetching_info'),
            DownloadTask.Status.DOWNLOADING: self.translator.translate('status_downloading'),
            DownloadTask.Status.PROCESSING: self.translator.translate('status_processing'),
            DownloadTask.Status.COMPLETED: (
                self.translator.translate('status_completed')
                + (f"  ·  {self.task.warning_message}" if self.task.warning_message else '')),
            DownloadTask.Status.ERROR: f"{self.translator.translate('status_error')}: {self.task.error_message}",
            DownloadTask.Status.STOPPED: self.translator.translate('status_stopped'),
        }
        self.status_label.setText(status_text_map.get(status, ""))
        self._report_height()

        self.setProperty('status', status.value)
        self.style().polish(self)
