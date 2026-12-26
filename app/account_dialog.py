"""Configure one download source. Nothing changes until the final confirmation."""
import os

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
                             QFileDialog, QStackedWidget, QWidget, QFormLayout)

from .controls import ComboBox


def profile_root(browser):
    # Windows profile directory names only. Do not inspect cookies or account databases.
    locations = {
        'chrome': 'Google/Chrome/User Data',
        'edge': 'Microsoft/Edge/User Data',
        'brave': 'BraveSoftware/Brave-Browser/User Data',
        'chromium': 'Chromium/User Data',
        'vivaldi': 'Vivaldi/User Data',
        'firefox': 'Mozilla/Firefox/Profiles',
    }
    base = os.environ.get('APPDATA' if browser == 'firefox' else 'LOCALAPPDATA')
    if base and browser in locations:
        return os.path.normpath(os.path.join(base, locations[browser]))
    return ''


class ProfilePicker(ComboBox):
    def __init__(self, browser):
        super().__init__()
        self.browser = browser
        self.setEditable(True)
        self.setInsertPolicy(ComboBox.InsertPolicy.NoInsert)
        self.setSizeAdjustPolicy(ComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(10)

    def refresh_profiles(self):
        browser = self.browser.currentData()
        current = self.currentText()
        try:
            with os.scandir(profile_root(browser)) as dirs:
                names = sorted(d.name for d in dirs if d.is_dir() and (
                    browser == 'firefox' or d.name == 'Default' or d.name.startswith('Profile ')))
        except OSError:
            names = []
        self.clear()
        self.addItems(names)
        self.setCurrentIndex(self.findText(current))
        self.setEditText(current)

    def showPopup(self):
        self.refresh_profiles()
        super().showPopup()


def account_source(settings, tr):
    if settings.value('cookie_source_type', 'file') == 'file':
        return settings.value('cookies_path', '') or ''
    browser = settings.value('cookie_browser', 'none')
    if not browser or browser == 'none':
        return ''
    profile = settings.value('cookie_profile', '') or tr('profile_automatic')
    return f'{browser.capitalize()} · {profile}'


def label(text='', style='HintLabel'):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(True)
    widget.setObjectName(style)
    return widget


class AccountDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.settings = parent.settings
        self.tr_text = tr = parent.translator.translate
        self.setWindowTitle(tr('account_title'))
        self.setMinimumWidth(510)
        self.resize(580, 355)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)
        self.step = label()
        self.title = label('', 'TitleLabel')
        layout.addWidget(self.step)
        layout.addWidget(self.title)
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)

        first = self.page()
        self.from_browser = QPushButton(tr('cookie_browser'))
        self.from_file = QPushButton('cookies.txt')
        row = QHBoxLayout()
        for button in (self.from_browser, self.from_file):
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setObjectName('ModeButton')
            button.clicked.connect(self.explain)
            row.addWidget(button)
        first.addLayout(row)
        self.guidance = label()
        first.addWidget(self.guidance)
        first.addStretch()

        browser_page = self.page()
        browser_page.addWidget(label(tr('profile_instructions')))
        self.browser = ComboBox()
        for name in dict.fromkeys([*parent.available_browsers, 'chrome', 'edge', 'firefox',
                                   'brave', 'chromium', 'opera', 'vivaldi']):
            if name != 'none':
                self.browser.addItem(name.capitalize(), name)
        self.profile = ProfilePicker(self.browser)
        self.profile.lineEdit().setPlaceholderText(tr('choose_profile_hint'))
        self.profile.setAccessibleName(tr('browser_profile'))
        browse = QPushButton(tr('profile_folder'))
        browse.clicked.connect(self.choose_profile)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.addRow(tr('browser_name'), self.browser)
        field = QHBoxLayout()
        field.addWidget(self.profile, 1)
        field.addWidget(browse)
        form.addRow(tr('browser_profile'), field)
        browser_page.addLayout(form)
        self.profile_help = label()
        browser_page.addWidget(self.profile_help)
        browser_page.addStretch()

        file_page = self.page()
        file_page.addWidget(label(tr('file_instructions')))
        choose = QPushButton(tr('select_cookies_file'))
        choose.clicked.connect(self.choose_file)
        file_page.addWidget(choose, 0, Qt.AlignmentFlag.AlignLeft)
        self.file_path = self.settings.value('cookies_path', '') or ''
        self.filename = label(self.file_path or tr('file_not_selected'), 'UrlLabel')
        file_page.addWidget(self.filename)
        file_page.addStretch()

        review = self.page()
        self.summary = label('', 'TitleLabel')
        review.addWidget(self.summary)
        review.addWidget(label(tr('account_review')))
        review.addStretch()

        buttons = QHBoxLayout()
        self.cancel = QPushButton(tr('cancel'))
        self.cancel.clicked.connect(self.reject)
        self.back = QPushButton(tr('wizard_back'))
        self.back.clicked.connect(self.previous)
        self.next = QPushButton()
        self.next.setDefault(True)
        self.next.setObjectName('ActionButton')
        self.next.clicked.connect(self.advance)
        buttons.addWidget(self.cancel)
        buttons.addStretch()
        buttons.addWidget(self.back)
        buttons.addWidget(self.next)
        layout.addLayout(buttons)
        self.browser.setCurrentIndex(max(0, self.browser.findData(self.settings.value('cookie_browser', 'chrome'))))
        self.browser.currentIndexChanged.connect(self.browser_changed)
        self.profile.currentTextChanged.connect(self.validate)
        self.profile.setCurrentText(self.settings.value('cookie_profile', '') or '')
        use_file = bool(self.file_path and self.settings.value('cookie_source_type', 'file') == 'file')
        (self.from_file if use_file else self.from_browser).setChecked(True)
        self.explain()
        self.show_page(0)

    def page(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        self.pages.addWidget(widget)
        return layout

    def explain(self):
        key = 'setup_browser' if self.from_browser.isChecked() else 'setup_file'
        self.guidance.setText(self.tr_text(key))

    def browser_changed(self):
        self.profile.clear()
        self.profile.setEditText('')
        self.validate()

    def choose_profile(self):
        name = self.profile.currentText().strip()
        root = profile_root(self.browser.currentData())
        folder = QFileDialog.getExistingDirectory(self, self.tr_text('profile_folder'),
                                                  name if os.path.isabs(name) else root)
        if folder:
            self.profile.setCurrentText(folder)

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, self.tr_text('select_cookies_file'),
                                              os.path.dirname(self.file_path), '*.txt *.cookies;;*')
        if path:
            self.file_path = path
            self.filename.setText(path)
            self.validate()

    def valid_source(self):
        if self.from_file.isChecked():
            return bool(self.file_path and os.path.isfile(self.file_path) and os.access(self.file_path, os.R_OK))
        value = self.profile.currentText().strip()
        if not value:
            return False
        root = profile_root(self.browser.currentData())
        if os.path.isabs(value):
            return os.path.isdir(value)
        return os.path.basename(value) == value and value not in ('.', '..') and (
            not root or os.path.isdir(os.path.join(root, value)))

    def validate(self):
        page = self.pages.currentIndex()
        if not page:
            self.next.setEnabled(True)
            return
        ok = self.valid_source()
        self.next.setEnabled(ok)
        if page == 1:
            self.profile_help.setText('' if ok else self.tr_text('profile_help'))
        elif page == 2 and self.file_path and not ok:
            self.filename.setText(self.tr_text('missing_cookie_file'))

    def show_page(self, page):
        tr = self.tr_text
        self.pages.setCurrentIndex(page)
        self.step.setText(tr('wizard_step').format(number=(1, 2, 2, 3)[page]))
        self.title.setText(tr(('setup_method', 'setup_profile', 'select_cookies_file', 'setup_review')[page]))
        self.back.setVisible(page > 0)
        self.next.setText(tr('account_connect' if page == 3 else 'wizard_next'))
        if page == 3:
            source = self.file_path if self.from_file.isChecked() else (
                self.browser.currentText() + ' · ' + self.profile.currentText().strip())
            self.summary.setText(source)
        self.validate()

    def previous(self):
        self.show_page((1 if self.from_browser.isChecked() else 2) if self.pages.currentIndex() == 3 else 0)

    def advance(self):
        page = self.pages.currentIndex()
        source_page = 1 if self.from_browser.isChecked() else 2
        if not page or not self.valid_source():
            self.show_page(source_page)
        elif page != 3:
            self.show_page(3)
        else:
            self.accept()

    def accept(self):
        if self.pages.currentIndex() != 3 or not self.valid_source():
            self.show_page(1 if self.from_browser.isChecked() else 2)
            return
        settings = self.settings
        if self.from_browser.isChecked():
            settings.setValue('cookie_source_type', 'browser')
            settings.setValue('cookie_browser', self.browser.currentData())
            settings.setValue('cookie_source', self.browser.currentData())
            settings.setValue('cookie_profile', self.profile.currentText().strip())
            settings.remove('cookies_path')
        else:
            settings.setValue('cookie_source_type', 'file')
            settings.setValue('cookie_source', 'file')
            settings.setValue('cookies_path', self.file_path)
            settings.remove('cookie_profile')
            settings.remove('cookie_browser')
        settings.setValue('use_cookies', True)
        settings.sync()
        super().accept()
