import os
import logging
import subprocess
import sys
import platform
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QLabel, QHBoxLayout,
                             QPushButton, QFileDialog, QCheckBox,
                             QGridLayout, QFormLayout, QGroupBox, QWidget as QtWidget,
                             QAbstractSpinBox, QMessageBox, QLineEdit)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from .account_dialog import AccountDialog, account_source
from .controls import ComboBox, SpinBox
from .translation import Translator
from .theme_manager import ThemeManager
from . import paths
from .ydl_options import DEFAULT_SUBTITLE_LANGS, parse_subtitle_langs
from .download_manager import pool_size

logger = logging.getLogger(__name__)


class SettingsTab(QWidget):
    def __init__(self, translator: Translator, parent=None):
        super().__init__(parent)
        self.translator = translator
        self.parent_window = parent
        self.settings = parent.settings
        self.available_browsers = []
        self.detect_available_browsers()
        self.initUI()
        self.translator.language_changed.connect(self.update_translations)

    def detect_available_browsers(self):
        browsers_to_check = {
            'chrome': ['Google Chrome', 'Chrome', 'google-chrome', 'chrome'],
            'firefox': ['Firefox', 'firefox'],
            'brave': ['Brave Browser', 'Brave', 'brave-browser', 'brave'],
            'edge': ['Microsoft Edge', 'msedge', 'microsoft-edge'],
            'opera': ['Opera', 'opera'],
            'vivaldi': ['Vivaldi', 'vivaldi'],
            'safari': ['Safari', 'safari'],
            'chromium': ['Chromium', 'chromium-browser', 'chromium']
        }

        self.available_browsers = ['none']
        system = platform.system()

        for browser_key, names in browsers_to_check.items():
            if system == 'Windows':
                if self._check_browser_windows(names):
                    self.available_browsers.append(browser_key)
            elif system == 'Darwin':
                if self._check_browser_macos(names):
                    self.available_browsers.append(browser_key)
            else:
                if self._check_browser_linux(names):
                    self.available_browsers.append(browser_key)

    def _check_browser_windows(self, names):
        import winreg
        paths_to_check = [
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths",
            r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths",
        ]

        for path in paths_to_check:
            for name in names:
                try:
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{path}\\{name}.exe"):
                        return True
                except:
                    pass

        common_paths = [
            os.environ.get('PROGRAMFILES', ''),
            os.environ.get('PROGRAMFILES(X86)', ''),
            os.environ.get('LOCALAPPDATA', ''),
        ]

        for base_path in common_paths:
            if not base_path:
                continue
            for name in names:
                if os.path.exists(os.path.join(base_path, name)):
                    return True
                if os.path.exists(os.path.join(base_path, f"{name}.exe")):
                    return True

        return False

    def _check_browser_macos(self, names):
        for name in names:
            if os.path.exists(f"/Applications/{name}.app"):
                return True
            try:
                result = subprocess.run(['mdfind', f'kMDItemDisplayName == "{name}.app"'],
                                        capture_output=True, text=True, timeout=2)
                if result.returncode == 0 and result.stdout.strip():
                    return True
            except:
                pass
        return False

    def _check_browser_linux(self, names):
        for name in names:
            try:
                result = subprocess.run(['which', name], capture_output=True, text=True, timeout=2)
                if result.returncode == 0 and result.stdout.strip():
                    return True
            except:
                pass
        return False

    def initUI(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(15)
        main_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.create_general_settings(main_layout)
        self.create_account_settings(main_layout)
        self.create_download_settings(main_layout)
        self.create_network_settings(main_layout)
        self.create_quality_settings(main_layout)

        self.update_translations()
        self.connect_signals()
        self.load_settings()

    def create_general_settings(self, layout):
        group_box = QGroupBox()
        group_box.setProperty("title_key", "general_settings")
        group_box.setObjectName('SettingsGroup')
        form_layout = QFormLayout(group_box)

        self.theme_combo = ComboBox()
        self.theme_combo.addItem('', userData='dark')
        self.theme_combo.addItem('', userData='light')
        self.theme_label = QLabel()
        self.theme_label.setProperty("text_key", "select_theme")
        form_layout.addRow(self.theme_label, self.theme_combo)

        self.parallel_downloads_spin = SpinBox()
        self.parallel_downloads_spin.setRange(1, 10)
        self.parallel_downloads_spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.UpDownArrows)
        self.parallel_label = QLabel()
        self.parallel_label.setProperty("text_key", "parallel_downloads")
        form_layout.addRow(self.parallel_label, self.parallel_downloads_spin)

        layout.addWidget(group_box)

    def create_network_settings(self, layout):
        group_box = QGroupBox()
        group_box.setProperty("title_key", "network_settings")
        group_box.setObjectName('SettingsGroup')
        v_layout = QVBoxLayout(group_box)

        proxy_row = QHBoxLayout()
        self.proxy_label = QLabel()
        self.proxy_label.setProperty("text_key", "proxy_label")
        self.proxy_input = QLineEdit()
        self.proxy_input.setPlaceholderText('socks5://127.0.0.1:1080')
        proxy_row.addWidget(self.proxy_label)
        proxy_row.addWidget(self.proxy_input, 1)
        v_layout.addLayout(proxy_row)

        self.proxy_hint = QLabel()
        self.proxy_hint.setObjectName('HintLabel')
        self.proxy_hint.setProperty("text_key", "proxy_hint")
        self.proxy_hint.setWordWrap(True)
        v_layout.addWidget(self.proxy_hint)

        speed_row = QHBoxLayout()
        self.speed_label = QLabel()
        self.speed_label.setProperty("text_key", "speed_limit")
        self.speed_spin = SpinBox()
        self.speed_spin.setRange(0, 1000000)
        self.speed_spin.setSingleStep(100)
        self.speed_spin.setSuffix(' ' + self.translator.translate('speed_unit'))
        self.speed_spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.UpDownArrows)
        speed_row.addWidget(self.speed_label)
        speed_row.addWidget(self.speed_spin)
        speed_row.addStretch(1)
        v_layout.addLayout(speed_row)

        self.speed_hint = QLabel()
        self.speed_hint.setObjectName('HintLabel')
        self.speed_hint.setProperty("text_key", "speed_limit_hint")
        self.speed_hint.setWordWrap(True)
        v_layout.addWidget(self.speed_hint)

        self.system_certs_checkbox = QCheckBox()
        self.system_certs_checkbox.setProperty("text_key", "use_system_certs")
        v_layout.addWidget(self.system_certs_checkbox)

        self.system_certs_hint = QLabel()
        self.system_certs_hint.setObjectName('HintLabel')
        self.system_certs_hint.setProperty("text_key", "use_system_certs_hint")
        self.system_certs_hint.setWordWrap(True)
        v_layout.addWidget(self.system_certs_hint)

        self.ssl_checkbox = QCheckBox()
        self.ssl_checkbox.setProperty("text_key", "ignore_ssl_errors")
        v_layout.addWidget(self.ssl_checkbox)

        self.ssl_hint = QLabel()
        self.ssl_hint.setObjectName('HintLabel')
        self.ssl_hint.setProperty("text_key", "ignore_ssl_errors_hint")
        self.ssl_hint.setWordWrap(True)
        v_layout.addWidget(self.ssl_hint)

        layout.addWidget(group_box)

    def create_download_settings(self, layout):
        group_box = QGroupBox()
        group_box.setProperty("title_key", "download_settings")
        group_box.setObjectName('SettingsGroup')
        v_layout = QVBoxLayout(group_box)

        save_path_layout = QHBoxLayout()
        self.save_path_btn = QPushButton()
        self.save_path_btn.setObjectName('SecondaryButton')
        self.save_path_btn.setProperty("text_key", "select_save_folder")
        self.save_path_lbl = QLineEdit()
        self.save_path_lbl.setReadOnly(True)
        save_path_layout.addWidget(self.save_path_btn)
        save_path_layout.addWidget(self.save_path_lbl, 1)
        v_layout.addLayout(save_path_layout)

        container_layout = QHBoxLayout()
        self.container_label = QLabel()
        self.container_label.setProperty("text_key", "video_container")
        self.container_combo = ComboBox()
        self.container_combo.addItem('', userData='remux')
        self.container_combo.addItem('', userData='keep')
        self.container_combo.addItem('', userData='convert')
        container_layout.addWidget(self.container_label)
        container_layout.addWidget(self.container_combo, 1)
        v_layout.addLayout(container_layout)

        self.container_hint = QLabel()
        self.container_hint.setObjectName('HintLabel')
        self.container_hint.setWordWrap(True)
        v_layout.addWidget(self.container_hint)

        player_row = QHBoxLayout()
        self.player_fallback = QCheckBox()
        self.player_fallback.setProperty('text_key', 'player_fallback')
        self.player_fallback.setChecked(self.settings.value('player_fallback', True, type=bool))
        self.player_fallback.clicked.connect(lambda enabled: self.settings.setValue('player_fallback', enabled))
        player_row.addWidget(self.player_fallback, 1)
        self.player_results = QPushButton()
        self.player_results.setObjectName('SecondaryButton')
        self.player_results.setProperty('text_key', 'player_results')
        self.player_results.clicked.connect(self._show_player_results)
        player_row.addWidget(self.player_results)
        v_layout.addLayout(player_row)
        description = QLabel()
        description.setProperty('text_key', 'player_fallback_hint')
        description.setObjectName('HintLabel')
        description.setWordWrap(True)
        v_layout.addWidget(description)

        self.subtitles_checkbox = QCheckBox()
        self.subtitles_checkbox.setProperty("text_key", "download_subtitles")
        v_layout.addWidget(self.subtitles_checkbox)

        subs_row = QHBoxLayout()
        subs_row.setContentsMargins(20, 0, 0, 0)
        self.subtitle_langs_label = QLabel()
        self.subtitle_langs_label.setProperty("text_key", "subtitle_langs")
        self.subtitle_langs_input = QLineEdit()
        self.subtitle_langs_input.setPlaceholderText(DEFAULT_SUBTITLE_LANGS)
        subs_row.addWidget(self.subtitle_langs_label)
        subs_row.addWidget(self.subtitle_langs_input, 1)
        self.subtitle_langs_row = QWidget()
        self.subtitle_langs_row.setLayout(subs_row)
        v_layout.addWidget(self.subtitle_langs_row)

        self.subtitle_langs_hint = QLabel()
        self.subtitle_langs_hint.setObjectName('HintLabel')
        self.subtitle_langs_hint.setProperty("text_key", "subtitle_langs_hint")
        self.subtitle_langs_hint.setWordWrap(True)
        v_layout.addWidget(self.subtitle_langs_hint)

        layout.addWidget(group_box)

    def _show_player_results(self):
        from .player_routing import SITE_LABELS, read_results, ranked_results
        tr = self.translator.translate
        rows = read_results(self.settings)
        groups = []
        for site, label in SITE_LABELS.items():
            ranked, last = ranked_results(rows, site)
            if last:
                lines = [label]
                for name in ranked:
                    if name in last:
                        player = tr('main_player') if name == 'Main' else name
                        lines.append(f"{player}    ·    {tr('route_' + last[name])}")
                groups.append('\n'.join(lines))
        QMessageBox.information(self, tr('player_results'), '\n\n'.join(groups) or tr('player_results_empty'))

    def create_account_settings(self, layout):
        group_box = QGroupBox()
        group_box.setObjectName('SettingsGroup')
        group_box.setProperty('title_key', 'account_title')
        v_layout = QVBoxLayout(group_box)
        self.cookies_checkbox = QCheckBox()
        self.cookies_checkbox.setProperty("text_key", "use_cookies")
        v_layout.addWidget(self.cookies_checkbox)
        self.cookies_checkbox.clicked.connect(self.toggle_account)
        self.account_status = QLabel()
        self.account_status.setTextFormat(Qt.TextFormat.PlainText)
        self.account_status.setWordWrap(True)
        v_layout.addWidget(self.account_status)

        actions = QHBoxLayout()
        self.change_account = QPushButton()
        self.change_account.setObjectName('ActionButton')
        self.change_account.clicked.connect(self.replace_account)
        self.disconnect_account = QPushButton()
        self.disconnect_account.setProperty('text_key', 'account_disconnect')
        self.disconnect_account.clicked.connect(self.forget_account)
        actions.addWidget(self.change_account)
        actions.addWidget(self.disconnect_account)
        actions.addStretch()
        v_layout.addLayout(actions)
        local = QLabel()
        self.account_local = local
        local.setObjectName('HintLabel')
        local.setProperty('text_key', 'account_local')
        local.setWordWrap(True)
        v_layout.addWidget(local)

        layout.addWidget(group_box)

    def create_quality_settings(self, layout):
        group_box = QGroupBox()
        group_box.setProperty("title_key", "quality_settings")
        group_box.setObjectName('SettingsGroup')
        grid_layout = QGridLayout(group_box)
        grid_layout.setSpacing(10)

        platforms = ['YouTube', 'RuTube', 'TikTok', 'Instagram', 'VK', 'PornHub', 'Facebook', 'X (Twitter)',
                     'Kinopoisk', 'Twitch', 'Kick']
        self.quality_combos = {}

        row, col = 0, 0
        for platform in platforms:
            platform_label = self._platform_label(platform)
            combo = ComboBox()
            self.quality_combos[platform] = combo

            grid_layout.addWidget(platform_label, row, col * 2)
            grid_layout.addWidget(combo, row, col * 2 + 1)

            col += 1
            if col > 1:
                col = 0
                row += 1

        layout.addWidget(group_box)

    def _platform_label(self, name):
        w = QtWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        pic = QLabel()
        logos_dir = paths.resource_path('assets', 'logos')
        fname_map = {
            'YouTube': 'youtube.png',
            'RuTube': 'rutube.png',
            'TikTok': 'tiktok.png',
            'Instagram': 'instagram.png',
            'VK': 'vk.png',
            'PornHub': 'pornhub.png',
            'Facebook': 'facebook.png',
            'X (Twitter)': 'x_(twitter).png',
            'Kinopoisk': 'kinopoisk.png',
            'Twitch': 'twitch.png',
            'Kick': 'kick.png'
        }
        fpath = os.path.join(logos_dir, fname_map.get(name, ''))
        if os.path.exists(fpath):
            pm = QPixmap(fpath)
            if not pm.isNull():
                pic.setPixmap(pm.scaled(
                    16, 16,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation
                ))
        lbl = QLabel(f"{name}:")
        h.addWidget(pic)
        h.addWidget(lbl)
        h.addStretch(1)
        return w

    def connect_signals(self):
        self.theme_combo.currentIndexChanged.connect(self.on_theme_changed)
        self.parallel_downloads_spin.valueChanged.connect(self.on_setting_changed)
        self.save_path_btn.clicked.connect(self.on_select_save_path)
        self.container_combo.currentIndexChanged.connect(self.on_setting_changed)
        self.container_combo.currentIndexChanged.connect(self.update_container_hint)
        self.ssl_checkbox.toggled.connect(self.on_ssl_toggled)
        self.system_certs_checkbox.stateChanged.connect(self.on_setting_changed)
        # Not textChanged: that would rewrite the settings on every keystroke.
        self.proxy_input.editingFinished.connect(self.on_setting_changed)
        self.subtitle_langs_input.editingFinished.connect(self.on_setting_changed)
        self.speed_spin.editingFinished.connect(self.on_setting_changed)
        self.subtitles_checkbox.stateChanged.connect(self.on_setting_changed)
        for combo in self.quality_combos.values():
            combo.currentIndexChanged.connect(self.on_setting_changed)

    def disconnect_signals(self):
        self.theme_combo.currentIndexChanged.disconnect()
        self.parallel_downloads_spin.valueChanged.disconnect()
        self.save_path_btn.clicked.disconnect()
        self.container_combo.currentIndexChanged.disconnect()
        self.ssl_checkbox.toggled.disconnect()
        self.system_certs_checkbox.stateChanged.disconnect()
        self.proxy_input.editingFinished.disconnect()
        self.subtitle_langs_input.editingFinished.disconnect()
        self.speed_spin.editingFinished.disconnect()
        self.subtitles_checkbox.stateChanged.disconnect()
        for combo in self.quality_combos.values():
            combo.currentIndexChanged.disconnect()

    def populate_youtube_qualities(self, cbox):
        cbox.addItem(self.translator.translate('video_best_quality'), 'bestvideo+bestaudio/best')
        cbox.addItem(self.translator.translate('audio_only'), 'bestaudio/best')
        cbox.addItem('144p', 'bestvideo[height<=144]+bestaudio/best')
        cbox.addItem('240p', 'bestvideo[height<=240]+bestaudio/best')
        cbox.addItem('360p', 'bestvideo[height<=360]+bestaudio/best')
        cbox.addItem('480p', 'bestvideo[height<=480]+bestaudio/best')
        cbox.addItem('720p (HD)', 'bestvideo[height<=720]+bestaudio/best')
        cbox.addItem('1080p (Full HD)', 'bestvideo[height<=1080]+bestaudio/best')
        cbox.addItem('1440p (2K)', 'bestvideo[height<=1440]+bestaudio/best')
        cbox.addItem('2160p (4K)', 'bestvideo[height<=2160]+bestaudio/best')

    def populate_generic_qualities(self, cbox):
        cbox.addItem(self.translator.translate('best_quality'), 'best')
        cbox.addItem(self.translator.translate('audio_only'), 'bestaudio/best')
        cbox.addItem(self.translator.translate('video_only'), 'video_only_stripped')
        cbox.addItem(self.translator.translate('worst_quality'), 'worst')

    def update_translations(self):
        widgets_with_keys = self.findChildren(QWidget)
        for widget in widgets_with_keys:
            key = widget.property("text_key")
            if key:
                if isinstance(widget, (QPushButton, QCheckBox, QLabel)):
                    widget.setText(self.translator.translate(key))

            title_key = widget.property("title_key")
            if title_key:
                if isinstance(widget, QGroupBox):
                    widget.setTitle(self.translator.translate(title_key))

        for platform, combo in self.quality_combos.items():
            blocked = combo.blockSignals(True)
            current_data = combo.currentData()
            combo.clear()
            if platform == 'YouTube':
                self.populate_youtube_qualities(combo)
            else:
                self.populate_generic_qualities(combo)
            self.set_combo_by_data(combo, current_data)
            combo.blockSignals(blocked)

        for index, key in enumerate(('theme_dark', 'theme_light')):
            self.theme_combo.setItemText(index, self.translator.translate(key))
        for index, key in enumerate(('container_remux', 'container_keep', 'container_convert')):
            self.container_combo.setItemText(index, self.translator.translate(key))
        self.update_container_hint()
        self.speed_spin.setSpecialValueText(self.translator.translate('speed_unlimited'))
        self.speed_spin.setSuffix(' ' + self.translator.translate('speed_unit'))
        self.update_save_path()
        self.update_cookie_widgets_state()

    def update_save_path(self):
        path = self.settings.value('save_path', '', type=str)
        if not path or not os.path.isdir(path):
            path = paths.default_download_path()
        self.save_path_lbl.setText(os.path.normpath(path))
        self.save_path_lbl.setCursorPosition(0)
        self.save_path_lbl.setAccessibleName(self.translator.translate('folder_short'))

    def load_settings(self):
        self.disconnect_signals()

        theme = self.settings.value('theme', 'dark')
        self.set_combo_by_data(self.theme_combo, theme)

        self.parallel_downloads_spin.setValue(int(self.settings.value('parallel_downloads', 2)))

        self.update_save_path()

        self.set_combo_by_data(
            self.container_combo,
            self.settings.value('video_container_policy', 'remux', type=str))
        self.update_container_hint()

        self.ssl_checkbox.setChecked(self.settings.value('ignore_ssl_errors', False, type=bool))
        self.system_certs_checkbox.setChecked(
            self.settings.value('use_system_certs', sys.platform == 'win32', type=bool))
        self.proxy_input.setText(self.settings.value('proxy_url', '', type=str))
        self.subtitle_langs_input.setText(
            self.settings.value('subtitle_langs', DEFAULT_SUBTITLE_LANGS, type=str))
        self.speed_spin.setValue(self.settings.value('speed_limit_kbps', 0, type=int))
        self.subtitles_checkbox.setChecked(self.settings.value('subtitles_enabled', False, type=bool))
        self.update_cookie_widgets_state()
        self.update_subtitle_widgets_state()

        for platform, combo in self.quality_combos.items():
            key = f"quality_{platform.lower().replace(' ', '_').replace('(', '').replace(')', '')}"
            default_quality = 'bestvideo+bestaudio/best' if platform == 'YouTube' else 'best'
            quality = self.settings.value(key, default_quality)
            self.set_combo_by_data(combo, quality)

        self.connect_signals()

    def on_theme_changed(self):
        theme = self.theme_combo.currentData()
        previous = self.settings.value('theme', 'dark')
        if theme == previous:
            return
        if theme == 'light':
            answer = QMessageBox.warning(
                self, self.translator.translate('theme_light'), self.translator.translate('light_confirm'),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                self.set_combo_by_data(self.theme_combo, previous)
                return
        self.settings.setValue('theme', theme)
        self.settings.sync()
        ThemeManager(self.settings).apply_theme()
        self.parent_window.refresh_icons()

    def on_setting_changed(self):
        self.settings.setValue('parallel_downloads', self.parallel_downloads_spin.value())
        self.parent_window.thread_pool.setMaxThreadCount(pool_size(self.parallel_downloads_spin.value()))

        self.settings.setValue('video_container_policy', self.container_combo.currentData())
        self.settings.setValue('ignore_ssl_errors', self.ssl_checkbox.isChecked())
        self.settings.setValue('use_system_certs', self.system_certs_checkbox.isChecked())
        self.settings.setValue('proxy_url', self.proxy_input.text().strip())
        self.settings.setValue(
            'subtitle_langs',
            ', '.join(parse_subtitle_langs(self.subtitle_langs_input.text())))
        self.settings.setValue('speed_limit_kbps', self.speed_spin.value())
        self.settings.setValue('subtitles_enabled', self.subtitles_checkbox.isChecked())
        for platform, combo in self.quality_combos.items():
            key = f"quality_{platform.lower().replace(' ', '_').replace('(', '').replace(')', '')}"
            self.settings.setValue(key, combo.currentData())

        self.settings.sync()
        self.update_cookie_widgets_state()
        self.update_subtitle_widgets_state()

    def on_ssl_toggled(self, checked):
        if checked:
            answer = QMessageBox.warning(
                self, self.translator.translate('warning'),
                self.translator.translate('ignore_ssl_errors_confirm'),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                self.ssl_checkbox.blockSignals(True)
                self.ssl_checkbox.setChecked(False)
                self.ssl_checkbox.blockSignals(False)
                return
        self.on_setting_changed()

    def update_container_hint(self):
        # Цена каждого варианта из названия не видна — поясняем строкой ниже.
        policy = self.container_combo.currentData() or 'remux'
        self.container_hint.setText(self.translator.translate(f'container_hint_{policy}'))

    def update_subtitle_widgets_state(self):
        enabled = self.subtitles_checkbox.isChecked()
        self.subtitle_langs_row.setEnabled(enabled)
        self.subtitle_langs_hint.setEnabled(enabled)

    def update_cookie_widgets_state(self):
        tr = self.translator.translate
        source = account_source(self.settings, tr)
        enabled = self.settings.value('use_cookies', False, type=bool)
        self.cookies_checkbox.setChecked(enabled)
        for widget in (self.cookies_checkbox, self.disconnect_account, self.account_local):
            widget.setVisible(bool(source or enabled))
        self.change_account.setText(tr('account_change' if source else 'account_connect'))
        if source:
            status = tr('account_unknown').format(source=source)
        else:
            status = tr('account_error' if enabled else 'account_intro')
        self.account_status.setText(status)

    def toggle_account(self, enabled):
        self.settings.setValue('use_cookies', enabled)
        self.settings.sync()
        self.update_cookie_widgets_state()

    def replace_account(self):
        dialog = AccountDialog(self)
        if dialog.exec():
            self.update_cookie_widgets_state()
        dialog.deleteLater()

    def forget_account(self):
        for key in ('use_cookies', 'cookies_path', 'cookie_browser', 'cookie_source',
                    'cookie_source_type', 'cookie_profile'):
            self.settings.remove(key)
        self.settings.sync()
        self.load_settings()

    def on_select_save_path(self):
        # От текущей папки: её обычно меняют на соседнюю.
        current = self.settings.value('save_path', '', type=str)
        folder = QFileDialog.getExistingDirectory(self, self.translator.translate('select_save_folder'),
                                                  current if os.path.isdir(current) else '')
        if folder:
            self.settings.setValue('save_path', folder)
            self.update_save_path()
            self.settings.sync()

    def set_combo_by_data(self, combo, data):
        index = combo.findData(data)
        if index != -1:
            combo.setCurrentIndex(index)
