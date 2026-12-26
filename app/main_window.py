from .controls import ComboBox, LinkInput
import sys
import os
import subprocess
import logging
import json
from urllib.parse import urlsplit, parse_qs
from PyQt6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                             QLineEdit, QPushButton, QProgressBar, QLabel,
                             QFileDialog, QMessageBox,
                             QListWidget, QListWidgetItem, QStackedWidget,
                             QToolButton, QFrame, QApplication, QScrollArea,
                             QAbstractItemView, QMenu, QWidgetAction, QCheckBox)
from PyQt6.QtCore import (Qt, QSettings, QSize, QThreadPool, QUrl,
                          QItemSelectionModel)
from PyQt6.QtGui import QFont, QIcon, QDropEvent, QDesktopServices
from .settings_tab import SettingsTab
from .about_tab import AboutTab
from .history_tab import HistoryTab
from .download_item_widget import DownloadItemWidget
from .download_manager import DownloadManager, pool_size
from .download_task import DownloadTask
from .translation import Translator, LANGUAGES
from .trim_dialog import TrimDialog
from .format_dialog import FormatDialog
from .media_options import VIDEO, AUDIO, HEIGHTS, choice_label
from .flow_layout import FlowLayout
from .covers import display_title
from .player_routing import identity, same_selection, site_key, can_switch
from .update_checker import UpdateChecker
from .ydl_options import parse_subtitle_langs
from . import paths, coub
from .safe_text import tooltip, plain_label

logger = logging.getLogger(__name__)


def is_player_page(url):
    return bool(site_key(url))


def player_action(url, choice):
    if choice not in ('best', *HEIGHTS):
        return 'player_button'
    return 'choose_movie' if urlsplit(url).path.startswith('/film/') else 'select_episode'


def valid_link(url):
    try:
        parts = urlsplit(url)
        return (parts.scheme in ('http', 'https') and bool(parts.hostname)
                and parts.username is None and parts.port != 0 and not any(c.isspace() for c in url))
    except ValueError:
        return False


def series_link(url, choice):
    return (choice in ('best', *HEIGHTS) and is_player_page(url)
            and not urlsplit(url).path.startswith('/film/'))


class DownloadList(QListWidget):
    def resizeEvent(self, event):
        super().resizeEvent(event)
        # A sidebar language change can resize the viewport without changing
        # the rows' heights. Qt otherwise leaves their widgets at the old width.
        self.updateEditorGeometries()


class MainWindow(QMainWindow):
    def __init__(self, translator: Translator, settings: QSettings):
        super().__init__()
        self.translator = translator
        self.settings = settings
        self.ffmpeg_path = self.check_ffmpeg()
        self.thread_pool = QThreadPool()
        # Set higher thread count for better parallelism
        # (thumbnail loading, info fetching, and downloads run in parallel)
        parallel_downloads = int(self.settings.value('parallel_downloads', 2))
        # Allow extra threads for thumbnails and info workers
        self.thread_pool.setMaxThreadCount(pool_size(parallel_downloads))
        self.download_manager = DownloadManager(self.settings, self.ffmpeg_path, self.thread_pool, self.translator)
        self.update_checker = UpdateChecker(self, self.translator, self.settings, self.thread_pool)
        self.initUI()
        self.connect_signals()
        self.setAcceptDrops(True)
        self.translator.language_changed.connect(self.update_translations)

        # Check for updates and Deno on startup (after window is shown)
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(1000, self._startup_checks)

    def check_ffmpeg(self):
        """Locate ffmpeg, but never refuse to start without it.

        Plenty of downloads need no ffmpeg at all; only merging separate video
        and audio streams and converting to mp3 do. Exiting here meant anyone
        who cloned the repository - where the ffmpeg folder is not present -
        got a dialog and nothing else.
        """
        executable = paths.ffmpeg_path()

        if executable:
            try:
                subprocess.run([executable, '-version'],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               check=True, timeout=15, **paths.subprocess_kwargs())
                logger.info(f'ffmpeg found: {executable}')
                return executable
            except Exception as e:
                logger.warning(f'ffmpeg found at {executable} but will not run: {e}')

        logger.warning('ffmpeg not available - merging and mp3 conversion are disabled')
        QMessageBox.warning(
            self,
            self.translator.translate('warning', 'Warning'),
            self.translator.translate(
                'ffmpeg_missing_warning',
                'FFmpeg was not found.\n\n'
                'The app will still download, but merging high-quality video with '
                'audio and converting to MP3 will not work.\n\n'
                'Install ffmpeg and make sure it is on your PATH, or use the '
                'release build, which already includes it.'))
        return None

    def initUI(self):
        self.setObjectName('MainWindow')
        self.setWindowTitle(self.translator.translate('app_title'))
        self.resize(1200, 800)
        self.setMinimumSize(960, 600)

        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.top_bar = QWidget()
        self.top_bar.setObjectName('TopBar')
        toolbar = QVBoxLayout(self.top_bar)
        toolbar.setContentsMargins(18, 14, 18, 14)
        toolbar.setSpacing(10)
        theme = self.settings.value('theme', 'dark')
        tr = self.translator.translate
        url_row = QHBoxLayout()
        self.url_input = LinkInput()
        self.url_input.setObjectName('UrlInput')
        self.url_input.setClearButtonEnabled(True)
        self.url_input.setPlaceholderText(tr('enter_link_and_press_add'))
        self.btn_paste = QToolButton()
        self.btn_paste.setObjectName('PasteButton')
        self.btn_paste.setIcon(QIcon(paths.icon_path('link', theme)))
        self.btn_paste.setText(tr('paste_from_clipboard'))
        self.btn_paste.setToolTip(self.btn_paste.text())
        self.btn_paste.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_file = QToolButton()
        self.btn_file.setObjectName('LoadFileButton')
        self.btn_file.setIcon(QIcon(paths.icon_path('folder', theme)))
        self.btn_file.setFixedSize(34, 34)
        self.btn_file.setToolTip(tr('load_from_file'))
        url_row.addWidget(self.url_input, 1)
        url_row.addWidget(self.btn_paste)
        self.player_button = QPushButton(tr('player_manual'))
        self.player_button.clicked.connect(self.open_link_player)
        self.btn_file.setParent(self.top_bar)
        self.btn_file.hide()
        self.more = QToolButton()
        self.more.setObjectName('MoreButton')
        self.more.setText('•••')
        self.more.setFixedSize(38, 34)
        self.more.setToolTip(tr('more_actions'))
        self.more.setAccessibleName(tr('more_actions'))
        self.more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.more_menu = QMenu(self.more)
        self.more_menu.aboutToShow.connect(self._more_actions)
        self.more.setMenu(self.more_menu)

        options = QHBoxLayout()
        options.setSpacing(8)
        self.modes = {}
        tabs = QHBoxLayout()
        tabs.setSpacing(0)
        self.mode_names = {'video': ('mode_video', 'Video'), 'audio': ('mode_audio', 'Audio'),
                           'thumbnail': ('mode_thumbnail', 'Thumbnail')}
        self.last_choices = {'video': 'best', 'audio': 'original', 'thumbnail': 'thumbnail'}
        for mode in self.last_choices:
            button = QPushButton(tr(*self.mode_names[mode]))
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setObjectName('MediaMode')
            button.setProperty('mode', mode)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(self.update_choices)
            tabs.addWidget(button)
            self.modes[mode] = button
        self.modes['video'].setChecked(True)
        options.addLayout(tabs)
        self.quality_label = QLabel(self.top_bar)
        self.quality_label.hide()
        self.quality_label.setObjectName('HintLabel')
        self.quality_combo = ComboBox()
        self.quality_combo.setSizeAdjustPolicy(ComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.quality_combo.setMinimumContentsLength(12)
        self.quality_combo.setMinimumWidth(145)
        self.quality_combo.setMaximumWidth(182)
        self.quality_label.setBuddy(self.quality_combo)
        self.quality_combo.currentIndexChanged.connect(self.remember_choice)
        self.quality_picker = QPushButton(tr('choose_format', 'Formats…'))
        self.quality_picker.setObjectName('FormatButton')
        self.quality_picker.setToolTip(tr('tracks_hint'))
        self.quality_picker.clicked.connect(lambda: self.on_add_link(False, True))
        options.addSpacing(4)
        options.addWidget(self.quality_combo)
        options.addWidget(self.quality_picker)
        options.addWidget(self.player_button)
        self.coub_combo = ComboBox()
        self.coub_combo.setFixedHeight(34)
        for option in coub.MODES:
            self.coub_combo.addItem(tr('coub_' + option), option)
        options.addWidget(self.coub_combo)
        options.addStretch(1)
        self.btn_add = QPushButton(QIcon(paths.icon_path('add', theme)), tr('queue_link', 'Add to queue'))
        self.btn_add.setToolTip(tr('queue_hint'))
        self.btn_now = QPushButton(QIcon(paths.icon_path('download', theme)), tr('download_now', 'Download'))
        self.btn_now.setObjectName('ActionButton')
        self.subtitle_button = QPushButton()
        self.subtitle_button.setObjectName('SubtitleButton')
        self.subtitle_menu = QMenu(self.subtitle_button)
        self.subtitle_button.setMenu(self.subtitle_menu)
        self.subtitle_button.setIcon(QIcon(paths.icon_path('subtitles', theme)))
        options.addWidget(self.subtitle_button)
        options.addWidget(self.more)
        url_row.addWidget(self.btn_add)
        url_row.addWidget(self.btn_now)
        for button in (self.btn_paste, self.btn_add, self.btn_now):
            button.setFixedHeight(39)
        for button in (*self.modes.values(), self.quality_combo, self.quality_picker,
                       self.player_button, self.subtitle_button):
            button.setFixedHeight(34)
        toolbar.addLayout(url_row)
        toolbar.addLayout(options)
        self.link_feedback = plain_label(QLabel())
        self.link_feedback.setObjectName('ErrorLabel')
        self.link_feedback.setWordWrap(True)
        self._feedback = None
        self.link_feedback.hide()
        toolbar.addWidget(self.link_feedback)
        self.url_input.textChanged.connect(self._link_changed)
        self.url_input.multiple_links.connect(self._import_lines)
        self.url_input.setAccessibleName(tr('enter_link_and_press_add'))
        self.update_choices()

        content_layout = QHBoxLayout()
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        self.nav_bar = QWidget()
        self.nav_bar.setObjectName('NavBar')
        nav_layout = QVBoxLayout(self.nav_bar)
        nav_layout.setContentsMargins(10, 20, 10, 10)
        nav_layout.setSpacing(6)

        self.btn_downloads = QPushButton(self.translator.translate('loader_tab_title'))
        self.btn_downloads.setObjectName('NavButton')
        self.btn_history = QPushButton(self.translator.translate('history', 'History'))
        self.btn_history.setObjectName('NavButton')
        self.btn_settings = QPushButton(self.translator.translate('settings'))
        self.btn_settings.setObjectName('NavButton')
        self.btn_about = QPushButton(self.translator.translate('about'))
        self.btn_about.setObjectName('NavButton')

        # Подсветка текущей страницы: #NavButton:checked в стилях уже был,
        # кнопкам не хватало checkable.
        self.nav_buttons = [self.btn_downloads, self.btn_history,
                            self.btn_settings, self.btn_about]
        for button in self.nav_buttons:
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
        for button, name in zip(self.nav_buttons, ('download', 'history', 'settings', 'about')):
            button.setIcon(QIcon(paths.icon_path(name, theme)))
        self.btn_downloads.setChecked(True)

        nav_layout.addWidget(self.btn_downloads)
        nav_layout.addWidget(self.btn_history)
        nav_layout.addWidget(self.btn_settings)
        nav_layout.addWidget(self.btn_about)
        nav_layout.addStretch()
        self.folder_shortcut = QPushButton(QIcon(paths.icon_path('folder', theme)), tr('folder_short'))
        self.folder_shortcut.setObjectName('NavFolder')
        self.folder_shortcut.setToolTip(tr('open_save_folder'))
        self.folder_shortcut.clicked.connect(self.open_save_folder)
        nav_layout.addWidget(self.folder_shortcut)

        self.language_combo = ComboBox()
        self.language_combo.setObjectName('LanguageCombo')
        for code, name in LANGUAGES:
            self.language_combo.addItem(name, code)
        self.language_combo.setCurrentIndex(max(0, self.language_combo.findData(self.translator.current_language)))
        nav_layout.addWidget(self.language_combo)

        self.page_stack = QStackedWidget()
        self.downloads_page_stack = QStackedWidget()

        self.downloads_list = DownloadList()
        # Несколько загрузок выделяются мышью с Shift или Ctrl, а правая
        # кнопка применяет действие сразу ко всем выделенным.
        self.downloads_list.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection)
        self.downloads_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.downloads_list.customContextMenuRequested.connect(self.show_downloads_menu)
        self.downloads_list.setObjectName('DownloadsList')
        self.downloads_list.setSpacing(0)
        self.downloads_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.downloads_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.downloads_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)

        self.empty_widget = QWidget()
        empty_layout = QVBoxLayout(self.empty_widget)
        empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        empty_card = QWidget()
        empty_card.setFixedWidth(520)
        card_layout = QVBoxLayout(empty_card)
        card_layout.setSpacing(12)
        self.empty_title = QLabel(tr('no_downloads_placeholder'))
        self.empty_title.setObjectName('EmptyTitle')
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_tip = QLabel(tr('empty_tip_dragdrop'))
        self.empty_tip.setObjectName('HintLabel')
        self.empty_tip.setWordWrap(True)
        self.empty_tip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(self.empty_title)
        card_layout.addWidget(self.empty_tip)

        self.recent_container = QWidget()
        rc_layout = QVBoxLayout(self.recent_container)
        rc_layout.setContentsMargins(0, 6, 0, 0)
        rc_layout.setSpacing(6)
        recent_label_layout = QHBoxLayout()
        self.recent_label = QLabel(tr('recent'))
        self.recent_label.setObjectName('TitleLabel')

        self.btn_clear_recent = QPushButton(QIcon(paths.icon_path('delete', theme)), '')
        self.btn_clear_recent.setObjectName('SecondaryButton')
        self.btn_clear_recent.setFixedSize(28, 28)
        self.btn_clear_recent.setToolTip(tr('clear_recent'))
        self.btn_clear_recent.setAccessibleName(tr('clear_recent'))

        recent_label_layout.addWidget(self.recent_label)
        recent_label_layout.addStretch(1)
        recent_label_layout.addWidget(self.btn_clear_recent)

        rc_layout.addLayout(recent_label_layout)
        self.recent_buttons_layout = QVBoxLayout()
        self.recent_buttons_layout.setSpacing(3)
        rc_layout.addLayout(self.recent_buttons_layout)

        card_layout.addWidget(self.recent_container)

        empty_layout.addWidget(empty_card, 0, Qt.AlignmentFlag.AlignHCenter)

        self.downloads_page_stack.addWidget(self.empty_widget)
        self.downloads_page_stack.addWidget(self.downloads_list)

        self.settings_page = SettingsTab(self.translator, self)
        self.setup_subtitles()
        self.history_page = HistoryTab(self.translator, self)
        self.about_page = AboutTab(self.translator, self)

        self.page_stack.addWidget(self.downloads_page_stack)  # index 0
        self.page_stack.addWidget(self.history_page)          # index 1
        # The settings page no longer fits a laptop screen; scrolling keeps the
        # window from growing to its height.
        settings_scroll = QScrollArea()
        settings_scroll.setWidgetResizable(True)
        settings_scroll.setFrameShape(QFrame.Shape.NoFrame)
        settings_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        settings_scroll.setWidget(self.settings_page)
        self.page_stack.addWidget(settings_scroll)            # index 2
        self.page_stack.addWidget(self.about_page)            # index 3

        self.update_placeholder_visibility()
        self._rebuild_recent_buttons()
        self._fit_nav_width()

        content_layout.addWidget(self.nav_bar)
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        right.addWidget(self.top_bar)
        right.addWidget(self.page_stack, 1)
        content_layout.addLayout(right, 1)
        main_layout.addLayout(content_layout)

        bottom_bar = QWidget()
        bottom_bar.setObjectName('BottomBar')
        self.action_bar = bottom_bar
        bottom_bar_layout = QVBoxLayout(bottom_bar)
        bottom_bar_layout.setContentsMargins(15, 6, 15, 6)
        bottom_bar_layout.setSpacing(4)

        theme = self.settings.value('theme', 'dark')
        self.download_button = QPushButton(self.translator.translate('download_all'))
        self.download_button.setEnabled(False)
        self.download_button.setIcon(QIcon(paths.icon_path('download', theme)))
        self.download_button.setObjectName('SecondaryButton')

        self.threads_label = QLabel("")
        self.threads_label.setObjectName('StatusLabel')

        # Главное действие в панели одно — «Скачать все». Раньше «Стоп» и
        # «Очистить завершённые» были такими же яркими и заметными, из-за чего
        # взгляд не находил, что тут вообще главное, а кнопка, стирающая
        # список, выглядела приглашением её нажать.
        self.stop_button = QPushButton(self.translator.translate('stop'))
        self.stop_button.setIcon(QIcon(paths.icon_path('stop', theme)))
        self.stop_button.setObjectName('SecondaryButton')
        self.stop_button.setEnabled(False)

        self.retry_failed_button = QPushButton(self.translator.translate('retry_failed'))
        self.retry_failed_button.setObjectName('SecondaryButton')
        self.retry_failed_button.setEnabled(False)

        self.clear_button = QPushButton(self.translator.translate('clear_completed'))
        self.clear_button.setIcon(QIcon(paths.icon_path('clear', theme)))
        self.clear_button.setObjectName('SecondaryButton')

        # Раньше это были два голых значка: папка и лист бумаги. Догадаться,
        # что первый открывает папку загрузок, а второй — журнал, было
        # неоткуда, подсказка всплывала только при наведении.
        self.btn_open_save = QToolButton()
        self.btn_open_save.setObjectName('SecondaryButton')
        self.btn_open_save.setIcon(QIcon(paths.icon_path('folder', theme)))
        self.btn_open_save.setText(self.translator.translate('open_save_folder'))
        self.btn_open_save.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_open_save.setToolTip(self.translator.translate('open_save_folder'))

        self.btn_open_logs = QToolButton()
        self.btn_open_logs.setObjectName('SecondaryButton')
        self.btn_open_logs.setIcon(QIcon(paths.icon_path('file', theme)))
        self.btn_open_logs.setText(self.translator.translate('open_logs'))
        self.btn_open_logs.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_open_logs.setToolTip(self.translator.translate('open_logs'))

        self.summary_info = QLabel("")
        self.summary_info.setObjectName('StatusLabel')

        # Buttons wrap onto a second line instead of forcing the window wider
        # or cutting their captions: translations differ a lot in length.
        buttons_row = QWidget()
        buttons_row.setObjectName('ButtonsRow')
        buttons_row.setStyleSheet('#ButtonsRow { background: transparent; }')
        buttons_flow = FlowLayout(buttons_row, margin=0, h_spacing=8, v_spacing=6)
        for button in (self.download_button, self.stop_button, self.retry_failed_button,
                       self.clear_button):
            buttons_flow.addWidget(button)
        for button in (self.btn_open_save, self.btn_open_logs):
            button.setParent(bottom_bar)
            button.hide()
        bottom_bar_layout.addWidget(buttons_row)

        status_row = QHBoxLayout()
        status_row.addWidget(self.threads_label)
        status_row.addStretch()
        status_row.addWidget(self.summary_info)
        bottom_bar_layout.addLayout(status_row)
        right.addWidget(bottom_bar)
        self.action_bar.hide()
        self.url_input.setFocus()

    def _more_actions(self):
        menu = self.more_menu
        menu.clear()
        tr = self.translator.translate
        if not self.player_button.isVisible():
            menu.addAction(tr('player_button'), self.open_link_player)
        menu.addAction(self.btn_file.icon(), tr('load_from_file'), self.on_load_from_file)
        menu.addSeparator()
        menu.addAction(self.btn_open_save.icon(), tr('open_save_folder'), self.open_save_folder)
        menu.addAction(self.btn_open_logs.icon(), tr('open_logs'), self.open_logs_folder)

    def setup_subtitles(self):
        # Share controls with the defaults in Settings. Each new task takes a snapshot.
        panel = QWidget()
        panel.setFixedWidth(330)
        layout = QVBoxLayout(panel)
        self.subtitle_check = QCheckBox()
        self.subtitle_codes = QLineEdit()
        self.subtitle_help = QLabel()
        self.subtitle_help.setWordWrap(True)
        self.subtitle_help.setObjectName('HintLabel')
        layout.addWidget(self.subtitle_check)
        layout.addWidget(self.subtitle_codes)
        layout.addWidget(self.subtitle_help)
        action = QWidgetAction(self.subtitle_menu)
        action.setDefaultWidget(panel)
        self.subtitle_menu.addAction(action)
        page = self.settings_page
        self.subtitle_check.toggled.connect(page.subtitles_checkbox.setChecked)
        self.subtitle_codes.editingFinished.connect(self.apply_subtitle_codes)
        page.subtitles_checkbox.toggled.connect(self.sync_subtitles)
        page.subtitle_langs_input.editingFinished.connect(self.sync_subtitles)
        self.sync_subtitles()

    def apply_subtitle_codes(self):
        codes = ', '.join(parse_subtitle_langs(self.subtitle_codes.text()))
        self.settings_page.subtitle_langs_input.setText(codes)
        self.settings_page.on_setting_changed()
        self.sync_subtitles()

    def sync_subtitles(self):
        page = self.settings_page
        enabled = page.subtitles_checkbox.isChecked()
        tr = self.translator.translate
        self.subtitle_check.setChecked(enabled)
        self.subtitle_check.setText(tr('download_subtitles'))
        self.subtitle_codes.setEnabled(enabled)
        self.subtitle_codes.setText(page.subtitle_langs_input.text())
        self.subtitle_codes.setAccessibleName(tr('subtitle_langs'))
        self.subtitle_help.setText(tr('subtitle_langs_hint'))
        self.subtitle_button.setText(tr('subtitles_short') + (' ✓' if enabled else ''))
        self.subtitle_button.setToolTip(self.subtitle_codes.text() if enabled else tr('subtitles_off'))

    def connect_signals(self):
        self.btn_add.clicked.connect(lambda: self.on_add_link(False))
        self.btn_now.clicked.connect(lambda: self.on_add_link(True))
        self.url_input.returnPressed.connect(self.on_add_link)
        self.btn_file.clicked.connect(self.on_load_from_file)
        self.language_combo.currentIndexChanged.connect(self.on_language_change)
        self.download_button.clicked.connect(self.download_manager.start_all)
        self.stop_button.clicked.connect(self.download_manager.stop_all)
        self.clear_button.clicked.connect(self.clear_completed_items)
        self.retry_failed_button.clicked.connect(self.download_manager.retry_failed)
        self.btn_paste.clicked.connect(self.on_paste_from_clipboard)
        self.btn_downloads.clicked.connect(lambda: self.page_stack.setCurrentIndex(0))
        self.btn_history.clicked.connect(lambda: self.page_stack.setCurrentIndex(1))
        self.btn_settings.clicked.connect(lambda: self.page_stack.setCurrentIndex(2))
        self.btn_about.clicked.connect(lambda: self.page_stack.setCurrentIndex(3))
        self.page_stack.currentChanged.connect(self.on_page_changed)

        # History re-download signal
        self.history_page.redownload_requested.connect(self._redownload_from_history)
        self.btn_open_save.clicked.connect(self.open_save_folder)
        self.btn_open_logs.clicked.connect(self.open_logs_folder)
        self.btn_clear_recent.clicked.connect(self._clear_recent_history)

        self.download_manager.options_ready.connect(self.show_task_options)
        self.download_manager.player_needed.connect(self._fallback_player)
        self._switch_queue = []
        self._switch_busy = False
        self.download_manager.retry_player_requested.connect(self._schedule_switch)
        self.download_manager.task_added.connect(self.add_download_item_widget)
        self.download_manager.playlist_found.connect(self.on_playlist_found)
        self.download_manager.summary_updated.connect(self.on_summary_update)
        self.download_manager.active_threads_changed.connect(self.on_threads_update)

    def update_translations(self):
        self.setWindowTitle(self.translator.translate('app_title'))
        self.url_input.setPlaceholderText(self.translator.translate('enter_link_and_press_add'))
        self.download_button.setText(self.translator.translate('download_all'))
        self.stop_button.setText(self.translator.translate('stop'))
        self.clear_button.setText(self.translator.translate('clear_completed'))
        self.retry_failed_button.setText(self.translator.translate('retry_failed'))
        self.btn_downloads.setText(self.translator.translate('loader_tab_title'))
        self.btn_settings.setText(self.translator.translate('settings'))
        self.btn_history.setText(self.translator.translate('history', 'History'))
        self.btn_about.setText(self.translator.translate('about'))
        self.btn_add.setToolTip(self.translator.translate('queue_hint'))
        self.btn_file.setToolTip(self.translator.translate('load_from_file'))
        self.empty_title.setText(
            self.translator.translate('no_downloads_placeholder', 'Add links to start downloading'))
        self.empty_tip.setText(self.translator.translate('empty_tip_dragdrop'))
        self.sync_subtitles()
        self.player_button.setText(self.translator.translate('player_manual'))
        self.quality_picker.setText(self.translator.translate('choose_format', 'Formats…'))
        self.quality_picker.setToolTip(self.translator.translate('tracks_hint'))
        self.btn_paste.setText(self.translator.translate('paste_from_clipboard', 'Paste'))
        self.btn_paste.setToolTip(self.btn_paste.text())
        self.btn_file.setText(self.translator.translate('load_from_file'))
        self.btn_add.setText(self.translator.translate('queue_link', 'Add to queue'))
        self.btn_now.setText(self.translator.translate('download_now', 'Download'))
        for mode, button in self.modes.items():
            button.setText(self.translator.translate(*self.mode_names[mode]))
        feedback = self._feedback
        self.more.setAccessibleName(self.translator.translate('more_actions'))
        self.more.setToolTip(self.more.accessibleName())
        self.url_input.setAccessibleName(self.translator.translate('enter_link_and_press_add'))
        self.folder_shortcut.setText(self.translator.translate('folder_short'))
        self.folder_shortcut.setToolTip(self.translator.translate('open_save_folder'))
        self._fit_nav_width()
        self.update_choices()
        if feedback:
            key, values = feedback
            self._feedback = feedback
            self.link_feedback.setText(self.translator.translate(key).format(**values))
            self.link_feedback.show()
        for row in range(self.downloads_list.count()):
            widget = self.downloads_list.itemWidget(self.downloads_list.item(row))
            if widget:
                widget.update_translations()
        self.btn_open_save.setToolTip(self.translator.translate('open_save_folder'))
        self.btn_open_logs.setToolTip(self.translator.translate('open_logs'))
        self.recent_label.setText(self.translator.translate('recent'))
        self.btn_clear_recent.setToolTip(self.translator.translate('clear_recent'))
        self.btn_clear_recent.setAccessibleName(self.btn_clear_recent.toolTip())

        self.btn_open_save.setText(self.translator.translate('open_save_folder'))
        self.btn_open_logs.setText(self.translator.translate('open_logs'))
        self.history_page.update_translations()
        self.download_manager._update_summary()

    def showEvent(self, event):
        super().showEvent(event)
        # The global stylesheet is installed after the window is constructed.
        self._fit_nav_width()

    def _fit_nav_width(self):
        """Sizes the left column to the longest caption in the current language.

        The checked button is set in a heavier weight than the one sizeHint()
        measures, so a little slack is added; otherwise "Téléchargements" lost
        its last letter.
        """
        widest = max(b.sizeHint().width() for b in self.nav_buttons)
        self.nav_bar.setFixedWidth(max(widest + 30, self.language_combo.sizeHint().width() + 22,
                                       self.folder_shortcut.sizeHint().width() + 24, 164))

    def on_language_change(self, index):
        selected_lang = self.language_combo.itemData(index) or 'en'
        self.translator.set_language(selected_lang)
        self.settings.setValue('language', selected_lang)
        self.settings.sync()
        self._rebuild_recent_buttons()

    def on_page_changed(self, index):
        if 0 <= index < len(self.nav_buttons):
            self.nav_buttons[index].setChecked(True)
        # Панель управляет загрузками — на других страницах она не нужна.
        self.action_bar.setVisible(index == 0 and bool(self.download_manager.tasks))
        self.top_bar.setVisible(index == 0)

    # Набор иконок свой на каждую тему, после переключения его надо
    # перечитать — иначе светло-серые останутся на белом фоне.
    _THEMED_ICONS = (
        ('btn_add', 'add'), ('btn_file', 'folder'), ('btn_paste', 'link'), ('folder_shortcut', 'folder'),
        ('subtitle_button', 'subtitles'), ('btn_downloads', 'download'), ('btn_history', 'history'),
        ('btn_settings', 'settings'), ('btn_about', 'about'),
        ('btn_clear_recent', 'delete'), ('download_button', 'download'),
        ('stop_button', 'stop'), ('clear_button', 'clear'),
        ('btn_open_save', 'folder'), ('btn_open_logs', 'file'),
    )

    def refresh_icons(self):
        theme = self.settings.value('theme', 'dark')
        for attribute, name in self._THEMED_ICONS:
            widget = getattr(self, attribute, None)
            if widget is not None:
                widget.setIcon(QIcon(paths.icon_path(name, theme)))

        for row in range(self.downloads_list.count()):
            widget = self.downloads_list.itemWidget(self.downloads_list.item(row))
            if widget:
                widget.refresh_theme(theme)
        self._fit_nav_width()
        self.history_page.load_history()
        self._rebuild_recent_buttons()
        self._link_changed()

    def current_mode(self):
        return next(name for name, button in self.modes.items() if button.isChecked())

    def remember_choice(self):
        if self.quality_combo.currentData():
            self.last_choices[self.current_mode()] = self.quality_combo.currentData()
            self._link_changed()

    def update_choices(self):
        mode = self.current_mode()
        thumbnail = mode == 'thumbnail'
        self.subtitle_button.setVisible(mode == 'video')
        tr = self.translator.translate
        label = tr('video_quality', 'Video quality') if mode == 'video' else tr('audio_quality', 'Audio quality')
        self.quality_label.setText(tr('thumb_quality') if thumbnail else label)
        self.quality_combo.setAccessibleName(label)
        self.quality_combo.blockSignals(True)
        self.quality_combo.clear()
        for option in VIDEO if mode == 'video' else AUDIO:
            text = tr('best_quality', 'Best quality') if option in ('best', 'original') else choice_label(option, self.translator)
            self.quality_combo.addItem(text, option)
        self.quality_combo.setCurrentIndex(self.quality_combo.findData(self.last_choices[mode]))
        self.quality_combo.blockSignals(False)
        self.quality_combo.setToolTip(label)
        self.quality_combo.setVisible(not thumbnail)
        self._link_changed()

    def _link_changed(self):
        tr = self.translator.translate
        mode = self.current_mode()
        url = self.url_input.text().strip()
        choice = self.last_choices[mode]
        player = mode != 'thumbnail' and is_player_page(url)
        series = player and series_link(url, choice)
        scan = player and choice in ('best', *HEIGHTS)
        self._feedback = None
        self.link_feedback.hide()
        loopable = mode == 'video' and choice != 'silent' and coub.is_coub(url)
        self.subtitle_button.setVisible(mode == 'video' and not player and not loopable)
        self.coub_combo.setVisible(loopable)
        # Coub exposes named qualities and no resolution to apply a height filter.
        self.quality_combo.setVisible(mode != 'thumbnail' and not loopable)
        if loopable:
            for index, option in enumerate(coub.MODES):
                self.coub_combo.setItemText(index, tr('coub_' + option))
            self.coub_combo.setAccessibleName(tr('coub_duration'))
            self.coub_combo.setToolTip(tr('coub_hint'))
        self.player_button.setVisible(scan)
        self.btn_add.setVisible(not player)
        self.quality_picker.setVisible(not player)
        self.quality_picker.setText(tr('choose_image' if mode == 'thumbnail' else 'choose_format'))
        self.quality_picker.setToolTip(tr('thumb_auto' if mode == 'thumbnail' else 'tracks_hint'))
        if loopable:
            self.quality_picker.setText(tr('best_quality') + '…')
            self.quality_picker.setToolTip(tr('coub_quality_hint'))
        key = (player_action(url, choice) if player else
               'save_image' if mode == 'thumbnail' else 'save_audio' if mode == 'audio' else 'download_now')
        self.btn_now.setText(tr(key))
        icon = 'play' if player else 'download'
        theme = self.settings.value('theme', 'dark')
        if self.btn_now.property('iconKey') != icon + theme:
            self.btn_now.setIcon(QIcon(paths.icon_path(icon, 'dark')))
            self.btn_now.setProperty('iconKey', icon + theme)
        self.player_button.setToolTip(tr('player_hint'))
        self.btn_now.setToolTip(tr('series_tip' if series else 'choose_movie' if scan else 'player_hint' if player else
                                   'thumb_auto' if mode == 'thumbnail' else key))

    def _link_error(self, key, **values):
        self._feedback = key, values
        self.link_feedback.setText(self.translator.translate(key).format(**values))
        self.link_feedback.show()
        self.url_input.setFocus()

    def queue_links(self, urls, auto_start=False, choice=None):
        choice = choice or self.last_choices[self.current_mode()]
        manager = self.download_manager
        regular = []
        for url in urls:
            if choice == 'thumbnail' or not is_player_page(url):
                regular.append(url)
                continue
            if regular:
                manager.add_urls(regular, choice, auto_start)
                regular.clear()
            task = DownloadTask(url, choice)
            task.player_action = player_action(url, choice)
            task.set_status(DownloadTask.Status.PENDING)
            manager.register_task(task)
        if regular:
            manager.add_urls(regular, choice, auto_start)
        else:
            manager._update_summary()

    def _start_task(self, task):
        if task.player_action:
            self.open_player(task, offer_series=task.player_action in ('select_episode', 'choose_movie'))
        else:
            self.download_manager.start_or_retry_task(task)

    def on_add_link(self, auto_start=True, show_options=False):
        url = self.url_input.text().strip()
        if url and not valid_link(url):
            self._link_error('bad_link')
            return
        if url:
            choice = self.last_choices[self.current_mode()]
            interactive = (auto_start or show_options) and choice != 'thumbnail'
            if choice != 'thumbnail' and is_player_page(url):
                if interactive:
                    self.open_player(DownloadTask(url, choice), offer_series=auto_start and choice in ('best', *HEIGHTS))
                    return
                self.url_input.clear()
                self.queue_links([url])
            else:
                # The YouTube thumbnail dialog can open and close synchronously.
                self.url_input.clear()
                kwargs = {}
                if coub.is_coub(url):
                    if self.current_mode() == 'video' and choice != 'silent':
                        choice = 'best'
                    kwargs['coub_mode'] = self.coub_combo.currentData()
                    self.coub_combo.setCurrentIndex(0)
                self.download_manager.add_urls([url], choice, auto_start, show_options, try_player=interactive, **kwargs)
            self._add_recent(url)
            self._rebuild_recent_buttons()
        else:
            if show_options:
                self._link_error('image_link_prompt' if self.current_mode() == 'thumbnail' else 'format_link_prompt')
            else:
                self._link_error('enter_link')

    def on_paste_from_clipboard(self):
        self._import_lines(QApplication.clipboard().text().splitlines())

    def _import_lines(self, lines, *, queue_single=False):
        items = [line.strip() for line in lines if line.strip()]
        self._feedback = None
        self.link_feedback.hide()
        if len(items) == 1 and not queue_single:
            self._restore_link(items[0])
            if not valid_link(items[0]):
                self._link_error('bad_link')
            return
        urls = [url for url in items if valid_link(url)]
        if urls:
            self.queue_links(urls)
            self._add_recent(*urls)
            self._rebuild_recent_buttons()
        if not urls:
            self._link_error('bad_link' if items else 'enter_link')
        elif len(items) > len(urls):
            self._link_error('skipped_links', n=len(items) - len(urls))

    def on_load_from_file(self):
        # Открываемся там, где были в прошлый раз.
        last = self.settings.value('last_import_dir', '', type=str)
        file_path, _ = QFileDialog.getOpenFileName(self, self.translator.translate('load_from_file'),
                                                   last if os.path.isdir(last) else '',
                                                   self.translator.translate('text_files') + ' (*.txt);;* (*)')
        if file_path:
            self.settings.setValue('last_import_dir', os.path.dirname(file_path))
            try:
                with open(file_path, 'r', encoding='utf-8-sig') as f:
                    urls = [line.strip() for line in f if line.strip()]
                if not urls:
                    QMessageBox.warning(self, self.translator.translate('warning'),
                                        self.translator.translate('file_empty_or_invalid'))
                    return
                self._import_lines(urls, queue_single=True)
            except Exception as e:
                logger.error(f'Error reading file {file_path}: {e}')
                QMessageBox.critical(self, self.translator.translate('error'),
                                     f"{self.translator.translate('error_reading_file')}: {e}")

    def update_placeholder_visibility(self):
        if hasattr(self, 'action_bar'):
            self.action_bar.setVisible(self.page_stack.currentIndex() == 0 and self.downloads_list.count() > 0)
        if self.downloads_list.count() > 0:
            self.downloads_page_stack.setCurrentWidget(self.downloads_list)
        else:
            self.downloads_page_stack.setCurrentWidget(self.empty_widget)

    def add_download_item_widget(self, task):
        item_widget = DownloadItemWidget(task, self.translator, self.settings.value('theme', 'dark'))
        if task.media_url or task.choice == 'thumbnail':
            self._request_cover(task)
        list_item = QListWidgetItem(self.downloads_list)
        task.list_item = list_item
        width = self.downloads_list.viewport().width() if self.downloads_list.isVisible() else self.top_bar.width()
        list_item.setSizeHint(QSize(0, item_widget.heightForWidth(max(400, width))))
        item_widget.height_needed.connect(
            lambda height, item=list_item: item.setSizeHint(QSize(0, height)))
        self.downloads_list.setItemWidget(list_item, item_widget)
        item_widget.remove_requested.connect(lambda: self.remove_download_item(task))
        item_widget.open_folder_requested.connect(lambda t=task: self.open_task_folder(t))
        item_widget.copy_link_requested.connect(lambda: QApplication.clipboard().setText(task.url))
        item_widget.start_or_retry_requested.connect(lambda: self._start_task(task))
        item_widget.selection_requested.connect(
            lambda mods, t=task: self.on_item_clicked(t, mods))
        item_widget.trim_requested.connect(lambda t=task, w=item_widget: self.on_trim_requested(t, w))
        item_widget.player_requested.connect(lambda: self.open_player(task))
        item_widget.format_requested.connect(lambda t=task, w=item_widget: self.on_format_requested(t, w))

        # Connect to save history when download completes/fails/stops
        task.status_changed.connect(lambda status, t=task: self._on_task_status_changed(t, status))
        self.update_placeholder_visibility()

    def remove_download_item(self, task):
        self.download_manager.remove_task(task)
        if task.list_item:
            row = self.downloads_list.row(task.list_item)
            self.downloads_list.takeItem(row)
        self.update_placeholder_visibility()

    def open_link_player(self):
        url = self.url_input.text().strip()
        if not valid_link(url):
            self._link_error('bad_link' if url else 'enter_link')
            return
        self.open_player(DownloadTask(url, self.last_choices[self.current_mode()]))

    def _fallback_player(self, task):
        if task not in self.download_manager.tasks or task.is_stop_requested():
            return
        if not self.isEnabled():
            task.set_error(self.translator.translate('player_error'))
            return
        self.remove_download_item(task)
        if not self.url_input.text():
            self.url_input.setText(task.url)
        self.open_player(DownloadTask(task.url, task.choice), offer_series=task.choice in ('best', *HEIGHTS))

    def open_player(self, task, offer_series=False):
        from .windows_player import select_stream
        self.active_player_choice = task.choice
        try:
            selection = select_stream(task.url, self, offer_series)
        finally:
            self.active_player_choice = None
        if selection is None:
            if offer_series and os.name == 'nt':
                tr = self.translator.translate
                prompt = QMessageBox(QMessageBox.Icon.Information, tr('series_button'), tr('scan_empty'), parent=self)
                manual = prompt.addButton(tr('player_button'), QMessageBox.ButtonRole.AcceptRole)
                prompt.addButton(tr('cancel'), QMessageBox.ButtonRole.RejectRole)
                prompt.exec()
                if prompt.clickedButton() != manual:
                    return
            selection = self._qt_player(task.url)
        if not selection:
            return
        if 'episodes' in selection:
            episodes = selection['episodes']
            folder = ''
            if episodes and (len(episodes) > 1 or episodes[0].get('whole_season')):
                folder = paths.season_folder(episodes[0])
            for i, episode in enumerate(episodes):
                item = task if i == 0 else DownloadTask(task.url, 'best')
                item.choice = str(episode.get('height_limit') or 'best')
                item.clip_start = item.clip_end = None
                self._start_player_selection(item, episode, remember=i == 0, folder=folder)
            return
        self._start_player_selection(task, selection)

    def _schedule_switch(self, task):
        from PyQt6.QtCore import QTimer
        self._switch_queue.append((task, task.info_generation))
        if not self._switch_busy:
            QTimer.singleShot(0, self._next_switch)

    def _next_switch(self):
        from PyQt6.QtCore import QTimer
        from .windows_player import select_stream
        if self._switch_busy or not self._switch_queue:
            return
        self._switch_busy = True
        task, generation = self._switch_queue.pop(0)
        manager = self.download_manager

        def current():
            return (task in manager.tasks and task.switching_player and task.info_generation == generation
                    and not task.is_stop_requested())

        try:
            if not current():
                return
            result = None
            if can_switch(task, self.settings):
                try:
                    result = select_stream(task.url, self, True, retry_task=task)
                except (OSError, RuntimeError, ValueError):
                    task.player_failures.append(self.translator.translate('player_error'))
            items = (result or {}).get('episodes') or []
            if current() and can_switch(task, self.settings) and len(items) == 1:
                item = items[0]
                if (same_selection(task.player_identity, item) and item['provider'] in task.player_remaining
                        and item.get('url') and item['url'] != task.media_url):
                    item['remaining'] = [p for p in task.player_remaining
                                         if p != item['provider'] and p in item.get('remaining', [])]
                    item['title'] = task.media_title
                    self._start_player_selection(task, item, remember=False, folder=task.season_folder,
                                                 recovering=True)
                    return
            for item in items:
                if item.get('background_player'):
                    item['background_player'].close()
            if current():
                task.switching_player = False
                if task.error_key != 'route_tls':
                    task.error_key = 'route_exhausted'
                task.error_values = {}
                task.error_details = '\n'.join(task.player_failures)
                task.set_error(self.translator.translate(task.error_key))
                manager._update_summary()
                if not manager.active_downloads and not any(t.switching_player for t in manager.tasks):
                    manager.is_downloading_active = False
                    manager.all_downloads_finished.emit()
        finally:
            self._switch_busy = False
            if self._switch_queue:
                QTimer.singleShot(0, self._next_switch)

    def _start_player_selection(self, task, selection, *, remember=True, folder='', recovering=False):
        task.close_player()
        task.switching_player = False
        if not recovering:
            task.player_failures.clear()
        task.player_identity = identity(selection)
        task.player_provider = selection.get('provider', '')
        task.player_remaining = selection.get('remaining', [])
        task.formats = []
        task.audio_formats = []
        task.duration = None
        task.player_action = ''
        task.track_summary = None
        task.background_player = selection.get('background_player')
        task.season_folder = folder
        task.episode_number = selection.get('number', '') if folder else ''
        task.try_player = False
        task.media_url = selection['url']
        task.media_headers = selection['headers']
        task.referer = task.media_headers.get('Referer', '')
        task.media_title = selection.get('title', '')
        task.media_duration = selection.get('duration', 0)
        task.playback_size = selection.get('playback', '')
        task.fixed_height = selection.get('fixed_height', 0)
        task.format_override = task.audio_stream = task.video_stream = None
        task.format_label = ''
        if task.choice == 'thumbnail':
            task.choice = 'best'
        if task.media_title:
            task.title = task.media_title
        if task not in self.download_manager.tasks:
            self.download_manager.register_task(task)
            if remember:
                self._add_recent(task.url)
                self._rebuild_recent_buttons()
            if self.url_input.text().strip() == task.url:
                self.url_input.clear()
        task.can_open_player = True
        task.video_id = None
        task.reset_for_retry()
        task.auto_start = selection.get('quick_download') is True
        task.show_options = not task.auto_start
        task.set_status(DownloadTask.Status.FETCHING_INFO)
        self.download_manager.fetch_video_info(task)
        self.download_manager._update_summary()

    def _qt_player(self, url):
        try:
            from .player_dialog import PlayerDialog
        except ImportError:
            QMessageBox.warning(self, self.translator.translate('player_button'),
                                self.translator.translate('player_missing'))
            return None
        dialog = PlayerDialog(url, self.translator, self)
        try:
            if dialog.exec() and dialog.streams.currentData():
                source, referer = dialog.streams.currentData()
                return dict(url=source, headers={'Referer': referer} if referer else {},
                            title=dialog.view.title(), quick_download=dialog.quick_download)
        finally:
            dialog.deleteLater()

    def show_task_options(self, task):
        if task in self.download_manager.tasks and task.status == DownloadTask.Status.PENDING:
            widget = self.downloads_list.itemWidget(task.list_item)
            if not self.on_format_requested(task, widget):
                if not self.url_input.text():
                    self.url_input.setText(task.url)
                self.remove_download_item(task)

    def on_format_requested(self, task, widget):
        dialog = FormatDialog(self.translator, task, parent=self)
        result = dialog.exec()
        dialog.deleteLater()
        if result != FormatDialog.DialogCode.Accepted:
            return False
        widget.update_ui()
        if dialog.start_now:
            self.download_manager.start_or_retry_task(task)
        return True

    def on_item_clicked(self, task, modifiers):
        """Выделение строки с учётом Shift и Ctrl."""
        item = task.list_item
        if item is None:
            return
        row = self.downloads_list.row(item)
        if modifiers & Qt.KeyboardModifier.ShiftModifier and self.downloads_list.currentRow() >= 0:
            start, end = sorted((self.downloads_list.currentRow(), row))
            for i in range(self.downloads_list.count()):
                self.downloads_list.item(i).setSelected(start <= i <= end)
        elif modifiers & Qt.KeyboardModifier.ControlModifier:
            item.setSelected(not item.isSelected())
            self.downloads_list.setCurrentItem(item, QItemSelectionModel.SelectionFlag.NoUpdate)
        else:
            self.downloads_list.clearSelection()
            item.setSelected(True)
            self.downloads_list.setCurrentItem(item, QItemSelectionModel.SelectionFlag.NoUpdate)

    def selected_tasks(self):
        rows = {self.downloads_list.row(i) for i in self.downloads_list.selectedItems()}
        return [t for t in self.download_manager.tasks
                if t.list_item is not None
                and self.downloads_list.row(t.list_item) in rows]

    def show_downloads_menu(self, pos):
        """Действия сразу над всеми выделенными загрузками."""
        tasks = self.selected_tasks()
        if not tasks:
            return
        menu = QMenu(self)
        count = len(tasks)
        suffix = f' ({count})' if count > 1 else ''
        act_start = menu.addAction(self.translator.translate('download_now') + suffix)
        act_stop = menu.addAction(self.translator.translate('stop') + suffix)
        act_copy = menu.addAction(self.translator.translate('copy_link') + suffix)
        menu.addSeparator()
        act_remove = menu.addAction(self.translator.translate('remove_from_list') + suffix)

        chosen = menu.exec(self.downloads_list.viewport().mapToGlobal(pos))
        if chosen is act_start:
            for task in tasks:
                self._start_task(task)
        elif chosen is act_stop:
            for task in tasks:
                task.request_stop()
            self.download_manager._update_summary()
        elif chosen is act_copy:
            QApplication.clipboard().setText('\n'.join(t.url for t in tasks))
        elif chosen is act_remove:
            for task in tasks:
                self.remove_download_item(task)

    def on_trim_requested(self, task, widget):
        dialog = TrimDialog(self.translator, duration=task.duration,
                            start=task.clip_start, end=task.clip_end, parent=self)
        if dialog.exec() != TrimDialog.DialogCode.Accepted:
            return
        task.clip_start = dialog.result_start
        task.clip_end = dialog.result_end
        widget.update_ui()

    def on_playlist_found(self, task, title, urls):
        """Спрашивает, разворачивать ли плейлист в отдельные загрузки.

        Ссылка с номером видео и номером плейлиста сразу — обычно взята из
        адресной строки во время просмотра, поэтому «только это видео» идёт
        первым вариантом.
        """
        single_url = self._single_video_url(task.url)

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(self.translator.translate('playlist_found_title'))
        key = 'playlist_found_in_video' if single_url else 'playlist_found_text'
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(self.translator.translate(key).format(count=len(urls)))
        if title:
            box.setInformativeText(title)

        only_one = None
        if single_url:
            only_one = box.addButton(self.translator.translate('playlist_only_this'),
                                     QMessageBox.ButtonRole.AcceptRole)
        add_all = box.addButton(self.translator.translate('playlist_add_all'),
                                QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton(self.translator.translate('cancel'),
                               QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(only_one or add_all)
        box.exec()
        clicked = box.clickedButton()

        # Заглушку убираем в любом случае: её ссылка ведёт на плейлист.
        auto_start, show_options = task.auto_start, task.show_options
        self.remove_download_item(task)
        if clicked is None or clicked is cancel:
            return
        if clicked is only_one:
            self.download_manager.add_urls([single_url], task.choice, auto_start, show_options, task.subtitle_opts)
            return
        self.download_manager.add_urls(urls, task.choice, auto_start, subtitle_opts=task.subtitle_opts)

    @staticmethod
    def _single_video_url(url):
        """Ссылка на одно видео, если исходная указывает и на видео, и на плейлист."""
        try:
            parts = urlsplit(url)
            video_id = parse_qs(parts.query).get('v', [None])[0]
        except Exception:
            return None
        if not video_id:
            return None
        return f'https://www.youtube.com/watch?v={video_id}'

    def clear_completed_items(self):
        tasks_to_remove = self.download_manager.get_completed_tasks()
        for task in tasks_to_remove:
            self.remove_download_item(task)
        self.update_placeholder_visibility()

    def on_summary_update(self, text):
        self.summary_info.setText(text)
        tasks = self.download_manager.tasks
        status = DownloadTask.Status
        startable = any(not (t.auto_start or t.show_options or t.player_action)
                        and t.status in (status.PENDING, status.FETCHING_INFO) for t in tasks)
        running = any(t.status in (status.FETCHING_INFO, status.DOWNLOADING, status.PROCESSING)
                      or t.auto_start for t in tasks)
        for button, available in (
                (self.download_button, startable),
                (self.stop_button, running),
                (self.retry_failed_button, any(t.status == status.ERROR for t in tasks)),
                (self.clear_button, any(t.status == status.COMPLETED for t in tasks))):
            button.setEnabled(available)
            button.setVisible(available)
        self.action_bar.setVisible(self.page_stack.currentIndex() == 0 and bool(tasks))

    def on_threads_update(self, active, maxc):
        self.threads_label.setText(self.translator.translate('active_count').format(
            n=active, limit=maxc) if active and maxc > 0 else '')

    def open_save_folder(self):
        folder = self.settings.value('save_path', '')
        if not folder or not os.path.isdir(folder):
            folder = paths.default_download_dir()
        self._open_path(folder)

    def open_task_folder(self, task):
        """Открывает папку с готовым файлом и подсвечивает его."""
        path = task.final_filepath
        if path and os.path.isfile(path):
            self._reveal_file(path)
            return
        # Файл могли переместить или удалить — показываем хотя бы папку.
        folder = os.path.dirname(path) if path else ''
        if folder and os.path.isdir(folder):
            self._open_path(folder)
        else:
            self.open_save_folder()

    def _reveal_file(self, path):
        path = os.path.normpath(path)
        try:
            if sys.platform.startswith('win'):
                # Кавычки обязательны: explorer разбирает строку сам, а в
                # названиях роликов сплошь пробелы и запятые.
                subprocess.Popen(f'explorer /select,"{path}"')
            elif sys.platform == 'darwin':
                subprocess.Popen(['open', '-R', path])
            else:
                self._open_path(os.path.dirname(path))
        except Exception as e:
            logger.warning(f'Не удалось показать файл {path}: {e}')
            self._open_path(os.path.dirname(path))

    def open_logs_folder(self):
        self._open_path(paths.logs_dir())

    def _open_path(self, path):
        if sys.platform.startswith('win'):
            os.startfile(path)
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', path])
        else:
            subprocess.Popen(['xdg-open', path])

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent):
        urls_to_add = []
        for url in event.mimeData().urls():
            if url.isLocalFile():
                file_path = url.toLocalFile()
                if file_path.lower().endswith('.txt'):
                    try:
                        with open(file_path, 'r', encoding='utf-8-sig') as f:
                            urls_to_add.extend([line.strip() for line in f if line.strip()])
                    except Exception as e:
                        logger.error(f'Error reading dropped file {file_path}: {e}')
            else:
                urls_to_add.append(url.toString())
        if urls_to_add:
            self._import_lines(urls_to_add)

    def closeEvent(self, event):
        self.download_manager.stop_all()
        self.download_manager.cancel_thumbnails()
        # Ждём завершения не дольше пяти секунд. Раньше ожидание было
        # бессрочным и выполнялось в главном потоке: пока шла медленная
        # загрузка, окно не закрывалось вовсе, и оставался только диспетчер
        # задач. Незавершённые загрузки всё равно остановлены строкой выше,
        # а недокачанные куски подчистятся при следующем запуске.
        self.thread_pool.waitForDone(5000)
        self.history_page.flush()
        self.settings.sync()
        event.accept()

    def _get_recent(self):
        raw = self.settings.value('recent_urls', '')
        items = []
        if isinstance(raw, list):
            items = raw
        elif isinstance(raw, str) and raw:
            try:
                if raw.strip().startswith('['):
                    items = json.loads(raw)
                else:
                    items = [p for p in raw.split('|') if p]
            except Exception:
                items = []
        return [s for s in items if isinstance(s, str) and valid_link(s)][:5]

    def _add_recent(self, *urls):
        items = list(dict.fromkeys([*reversed(urls), *self._get_recent()]))[:5]
        self.settings.setValue('recent_urls', json.dumps(items, ensure_ascii=False))
        self.settings.sync()

    def _rebuild_recent_buttons(self):
        while self.recent_buttons_layout.count():
            item = self.recent_buttons_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.hide()
                widget.deleteLater()
        recent = self._get_recent()
        if not recent:
            self.recent_container.setVisible(False)
            return
        self.recent_container.setVisible(True)
        titles = {}
        for entry in self.history_page.history_manager.get_all():
            url = entry.get('url')
            if url in recent and entry.get('title') not in (None, '', '...', '…', url):
                titles.setdefault(url, entry['title'])
        theme = self.settings.value('theme', 'dark')
        for url in recent:
            title = display_title(url, titles.get(url))
            b = QPushButton()
            b.setObjectName('RecentLink')
            b.setIcon(QIcon(paths.icon_path('link', theme)))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            text = b.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, 416)
            b.setText(text.replace('&', '&&'))
            b.setToolTip(tooltip(url))
            b.clicked.connect(lambda _, u=url: self._restore_link(u))
            self.recent_buttons_layout.addWidget(b)

    def _restore_link(self, url):
        self.url_input.setText(url)
        self.url_input.setFocus()

    def _clear_recent_history(self):
        self.settings.remove('recent_urls')
        self.settings.sync()
        self._rebuild_recent_buttons()

    def _startup_checks(self):
        """Проверки при запуске.

        Про отсутствующий Deno здесь не предупреждаем: YouTube без него
        качается, пропадают лишь отдельные форматы. Подсказка появляется в
        тексте ошибки конкретного видео.
        """
        # Check for yt-dlp updates (silent mode - only notify if update available)
        if self.isVisible():
            self.update_checker.check_for_updates(silent=True)

    def _redownload_from_history(self, url, choice):
        if coub.is_coub(url) and choice in ('coub_once', 'coub_loop'):
            self.download_manager.add_urls([url], 'best', coub_mode=choice[5:])
        else:
            if choice not in (*VIDEO, *AUDIO, 'thumbnail'):
                choice = 'auto'
            self.queue_links([url], choice=choice)
        self._add_recent(url)
        self._rebuild_recent_buttons()
        self.page_stack.setCurrentIndex(0)  # Switch to downloads tab

    def _request_cover(self, task):
        path = task.final_filepath
        def display(pix):
            if pix and task in self.download_manager.tasks and task.final_filepath == path:
                task.set_thumbnail(pix)
        self.history_page.grid.covers.request(path, task.url, display)

    def _save_to_history(self, task):
        """Save each completed output, including both Coub versions when requested."""
        if task.status == task.Status.COMPLETED and task.coub_outputs:
            for index, file_path in enumerate(task.coub_outputs):
                looped = task.coub_looped and index == len(task.coub_outputs) - 1
                mode = 'coub_loop' if looped else 'coub_once'
                suffix = 'loop' if looped else '1x'
                self.history_page.add_to_history(
                    url=task.url, title=f"{task.title} [{suffix}]",
                    platform=task.platform, status=task.status.value, file_path=file_path, choice=mode)
            return
        self.history_page.add_to_history(
            url=task.url,
            title=task.title,
            platform=task.platform,
            status=task.status.value,
            file_path=task.final_filepath, choice=task.choice
        )

    def _on_task_status_changed(self, task, status):
        """Handle task status changes - save to history when finished."""
        from .download_task import DownloadTask
        final_statuses = [DownloadTask.Status.COMPLETED, DownloadTask.Status.ERROR, DownloadTask.Status.STOPPED]
        if status in final_statuses and task in self.download_manager.tasks:
            self._save_to_history(task)
            if task.thumbnail and not task.media_url:
                self.history_page.grid.covers.request(None, task.url, lambda pix: None, task.thumbnail.toImage())
            if task.final_filepath or not task.thumbnail:
                self._request_cover(task)
