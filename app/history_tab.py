import os
import json
import logging
import shutil
from datetime import datetime
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, QTableWidgetItem,
    QPushButton, QLineEdit, QLabel, QHeaderView, QAbstractItemView,
    QMessageBox, QMenu, QApplication, QFrame, QStackedWidget
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QDesktopServices, QKeySequence, QShortcut
from PyQt6.QtCore import QUrl

from .history_grid import HistoryGrid
from .covers import display_title, platform_name
from . import paths
from .safe_text import tooltip

logger = logging.getLogger(__name__)


class HistoryManager:
    """Manages download history storage in JSON file."""

    def __init__(self, data_dir, autosave=True):
        self.data_dir = data_dir
        # With autosave off the owner decides when to call flush(); the history
        # tab batches writes instead of rewriting the file per finished task.
        self.autosave = autosave
        self._dirty = False
        os.makedirs(data_dir, exist_ok=True)
        self.history_file = os.path.join(data_dir, 'history.json')
        self._history = []
        self._migrate_legacy_history()
        self._load()

    def _migrate_legacy_history(self):
        """Carry over history from the old location beside the code."""
        if os.path.exists(self.history_file):
            return
        legacy = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            'data', 'history.json')
        if not os.path.isfile(legacy):
            return
        try:
            shutil.copy2(legacy, self.history_file)
            logger.info(f'Migrated download history from {legacy}')
        except Exception as e:
            logger.warning(f'Could not migrate history from {legacy}: {e}')

    def _load(self):
        """Load history from file."""
        if not os.path.exists(self.history_file):
            return
        try:
            with open(self.history_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if not isinstance(data, list):
                raise ValueError('history.json is not a list')
        except Exception as e:
            logger.error(f"Failed to load history: {e}")
            self._set_aside_broken_file()
            self._history = []
            return
        self._history = [self._clean_entry(e) for e in data if isinstance(e, dict)]
        if self._renumber_duplicate_ids():
            self._dirty = True
            if self.autosave:
                self.flush()

    _TEXT_FIELDS = ('url', 'title', 'platform', 'status', 'date')

    @classmethod
    def _clean_entry(cls, entry):
        """Makes the text fields strings: a hand-edited file or an extractor
        that returned null must not break search and the table."""
        for key in cls._TEXT_FIELDS:
            value = entry.get(key)
            if value is None:
                entry[key] = ''
            elif not isinstance(value, str):
                entry[key] = str(value)
        if entry.get('file_path') is not None and not isinstance(entry['file_path'], str):
            entry['file_path'] = str(entry['file_path'])
        return entry

    def _set_aside_broken_file(self):
        """Keeps an unreadable history instead of overwriting it with an empty one.

        An earlier .bad file is never replaced: it may be the only copy of
        something the user can still recover.
        """
        target = self.history_file + '.bad'
        if os.path.exists(target):
            stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
            target = f'{self.history_file}.bad-{stamp}'
            number = 1
            while os.path.exists(target):
                number += 1
                target = f'{self.history_file}.bad-{stamp}-{number}'
        try:
            os.replace(self.history_file, target)
        except OSError as e:
            logger.error(f"Could not set the broken history aside: {e}")

    def _renumber_duplicate_ids(self):
        """Files written by 1.0.0 reuse ids after deletions; removing by id
        then deleted several entries at once. The newest entry keeps its id."""
        seen = set()
        changed = False
        # Entries are stored newest first, so walk oldest first to keep the
        # id of the entry that has had it longest.
        for entry in reversed(self._history):
            entry_id = entry.get('id')
            if isinstance(entry_id, int) and entry_id not in seen:
                seen.add(entry_id)
        next_id = max(seen, default=0) + 1
        seen = set()
        for entry in reversed(self._history):
            entry_id = entry.get('id')
            if isinstance(entry_id, int) and entry_id not in seen:
                seen.add(entry_id)
                continue
            entry['id'] = next_id
            seen.add(next_id)
            next_id += 1
            changed = True
        return changed

    def _save(self):
        """Mark the history changed, and write it now if autosave is on."""
        self._dirty = True
        if self.autosave:
            self.flush()

    def flush(self):
        """Write the history if it changed since the last write.

        Goes through a temporary file and os.replace, so a crash or a full disk
        mid-write cannot leave a truncated history.json behind.
        """
        if not self._dirty:
            return
        tmp_path = self.history_file + '.tmp'
        try:
            with open(tmp_path, 'w', encoding='utf-8') as f:
                json.dump(self._history, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, self.history_file)
            self._dirty = False
        except Exception as e:
            logger.error(f"Failed to save history: {e}")

    def add_entry(self, url, title, platform, status, file_path=None, choice='auto'):
        """Add a new history entry."""
        entry = self._clean_entry({
            # len()+1 repeats an id after any deletion, and removing by id
            # would then delete two entries.
            'id': max((e.get('id') or 0 for e in self._history), default=0) + 1,
            'url': url,
            'title': title,
            'platform': platform,
            'status': status,
            'file_path': file_path,
            'choice': choice,
            'date': datetime.now().isoformat()
        })
        self._history.insert(0, entry)  # Add to beginning (newest first)

        # Keep only last 500 entries
        if len(self._history) > 500:
            self._history = self._history[:500]

        self._save()
        return entry

    def get_all(self):
        """Get all history entries."""
        return self._history.copy()

    def search(self, query):
        """Search history by title or URL."""
        query = query.lower()
        return [
            entry for entry in self._history
            if query in str(entry.get('title') or '').lower() or query in str(entry.get('url') or '').lower()
        ]

    def clear(self):
        """Clear all history."""
        self._history = []
        self._save()

    def remove_entry(self, entry_id):
        """Remove a specific entry by ID."""
        self._history = [e for e in self._history if e.get('id') != entry_id]
        self._save()


class HistoryTab(QWidget):
    """Tab for displaying download history."""

    redownload_requested = pyqtSignal(str, str)

    def __init__(self, translator, parent=None):
        super().__init__(parent)
        self.translator = translator
        self.parent_window = parent

        # Initialize history manager
        self.history_manager = HistoryManager(paths.data_dir(), autosave=False)
        self._stale = False
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(3000)
        self._save_timer.timeout.connect(self.history_manager.flush)

        self.initUI()
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(120)
        self._refresh_timer.timeout.connect(self.load_history)
        self.load_history()

    def initUI(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        # Header
        self.heading = QLabel(self.translator.translate('history_title', 'Download History'))
        self.heading.setObjectName('SectionTitle')
        head = QHBoxLayout()
        head.addWidget(self.heading, 1)
        self.table_button = QPushButton(self.translator.translate('history_list'))
        self.grid_button = QPushButton(self.translator.translate('history_grid'))
        for button in (self.table_button, self.grid_button):
            button.setObjectName('ModeButton')
            button.setCheckable(True)
            button.setAutoExclusive(True)
            head.addWidget(button)
        layout.addLayout(head)

        # Search and actions bar
        search_bar = QHBoxLayout()
        search_bar.setSpacing(10)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            self.translator.translate('search_history', 'Search by title or URL...')
        )
        self.search_input.setMinimumHeight(35)
        self.search_input.textChanged.connect(self.on_search)
        search_bar.addWidget(self.search_input)

        self.btn_refresh = QPushButton(self.translator.translate('refresh', 'Refresh'))
        self.btn_refresh.setObjectName('SecondaryButton')
        self.btn_refresh.clicked.connect(self.refresh_covers)
        search_bar.addWidget(self.btn_refresh)

        self.btn_clear_all = QPushButton(self.translator.translate('clear_all_history', 'Clear All'))
        self.btn_clear_all.setObjectName('SecondaryButton')
        self.btn_clear_all.clicked.connect(self.clear_history)
        search_bar.addWidget(self.btn_clear_all)

        layout.addLayout(search_bar)

        # History table
        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels([
            self.translator.translate('history_date', 'Date'),
            self.translator.translate('history_column_title', 'Title'),
            self.translator.translate('history_platform', 'Platform'),
            self.translator.translate('history_status', 'Status')
        ])

        # Table settings
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        # Несколько строк выделяются мышью с Shift или Ctrl, действие из меню
        # применяется сразу ко всем выделенным.
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setDefaultSectionSize(39)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.show_context_menu)

        self.copy_shortcut = QShortcut(QKeySequence.StandardKey.Copy, self.table)
        self.copy_shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
        self.copy_shortcut.activated.connect(lambda: self.copy_links(self.selected_entries()))

        # ResizeToContents measures the entire table on every setItem while visible.
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 155)
        self.table.setColumnWidth(2, 110)
        self.table.setColumnWidth(3, 138)
        self.table.setWordWrap(False)

        self.views = QStackedWidget()
        self.views.addWidget(self.table)
        self.grid = HistoryGrid(getattr(self.parent_window, 'settings', None))
        self.views.addWidget(self.grid)
        self.empty_state = QLabel()
        self.empty_state.setObjectName('HintLabel')
        self.empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.views, 1)
        layout.addWidget(self.empty_state, 1)
        self.table_button.clicked.connect(lambda: self.switch_view(False))
        self.grid_button.clicked.connect(lambda: self.switch_view(True))
        self.grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self.show_context_menu)
        self.grid.itemDoubleClicked.connect(lambda item: self.open_file(item.data(Qt.ItemDataRole.UserRole)))
        self.table.cellDoubleClicked.connect(lambda row, col: self.open_file(
            self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)))
        self.grid_copy = QShortcut(QKeySequence.StandardKey.Copy, self.grid)
        self.grid_copy.setContext(Qt.ShortcutContext.WidgetShortcut)
        self.grid_copy.activated.connect(lambda: self.copy_links(self.selected_entries()))
        self.settings = getattr(self.parent_window, 'settings', None)
        grid = bool(self.settings and self.settings.value('history_grid', False, type=bool))
        self.views.setCurrentIndex(int(grid))
        (self.grid_button if grid else self.table_button).setChecked(True)

        # Stats bar
        stats_frame = QFrame()
        stats_frame.setObjectName('StatsFrame')
        stats_layout = QHBoxLayout(stats_frame)
        stats_layout.setContentsMargins(10, 5, 10, 5)

        self.stats_label = QLabel()
        stats_layout.addWidget(self.stats_label)
        stats_layout.addStretch()
        self.copy_button = QPushButton(self.translator.translate('copy_link'))
        self.redownload_button = QPushButton(self.translator.translate('redownload'))
        self.copy_button.clicked.connect(lambda: self.copy_links(self.selected_entries()))
        self.redownload_button.clicked.connect(lambda: self.redownload_many(self.selected_entries()))
        stats_layout.addWidget(self.copy_button)
        stats_layout.addWidget(self.redownload_button)
        for view in (self.table, self.grid):
            view.itemSelectionChanged.connect(self._selection_changed)

        layout.addWidget(stats_frame)

    def _selection_changed(self):
        has_links = any(entry.get('url') for entry in self.selected_entries())
        self.copy_button.setVisible(has_links)
        self.redownload_button.setVisible(has_links)

    def refresh_covers(self):
        self.grid.covers.cache.clear()
        self.load_history()

    def switch_view(self, grid):
        self.views.setCurrentIndex(int(grid))
        if self.settings:
            self.settings.setValue('history_grid', grid)
        self.load_history()

    def load_history(self):
        """Load and display history."""
        self._refresh_timer.stop()
        self._stale = False
        self.on_search(self.search_input.text())

    def _populate_table(self, entries):
        """Populate table with entries."""
        self.table.setUpdatesEnabled(False)
        try:
            self._set_rows(entries)
        finally:
            self.table.setUpdatesEnabled(True)

    def _set_rows(self, entries):
        self.table.clearSelection()
        self.table.setRowCount(len(entries))

        for row, entry in enumerate(entries):
            # Date
            date_str = str(entry.get('date') or '')
            try:
                dt = datetime.fromisoformat(date_str)
                date_display = dt.strftime('%Y-%m-%d %H:%M')
            except:
                date_display = date_str[:16] if len(date_str) > 16 else date_str

            date_item = QTableWidgetItem(date_display)
            date_item.setData(Qt.ItemDataRole.UserRole, entry)
            self.table.setItem(row, 0, date_item)

            # Title
            title = display_title(entry['url'], entry['title'])
            title_item = QTableWidgetItem(title)
            title_item.setToolTip(tooltip(title + '\n' + entry['url']))
            self.table.setItem(row, 1, title_item)

            # Platform
            platform_item = QTableWidgetItem(platform_name(entry['url'], entry['platform']))
            self.table.setItem(row, 2, platform_item)

            # Status
            status = str(entry.get('status') or 'unknown')
            status_display = self.translator.translate(f'status_{status}', self.translator.translate('status_unknown'))
            status_item = QTableWidgetItem(status_display)

            self.table.setItem(row, 3, status_item)

    def _update_stats(self, entries):
        """Update statistics label."""
        total = len(entries)
        completed = len([e for e in entries if e.get('status') == 'completed'])
        errors = len([e for e in entries if e.get('status') == 'error'])

        self.stats_label.setText(self.translator.translate('history_stats').format(
            total=total, completed=completed, errors=errors))

    def on_search(self, text):
        """Handle search input."""
        if text.strip():
            entries = self.history_manager.search(text)
        else:
            entries = self.history_manager.get_all()
        self.views.setVisible(bool(entries))
        self.empty_state.setVisible(not entries)
        self.empty_state.setText(self.translator.translate('nothing_found' if text.strip() else 'history_empty'))
        if self.views.currentWidget() is self.grid:
            theme = self.settings.value('theme', 'dark') if self.settings else 'dark'
            self.grid.populate(entries, self.translator, theme)
        else:
            self._populate_table(entries)
        self._update_stats(entries)
        self._selection_changed()

    def selected_entries(self):
        """Записи всех выделенных строк, в порядке таблицы."""
        if self.views.currentWidget() is self.grid:
            return [item.data(Qt.ItemDataRole.UserRole) for item in
                    sorted(self.grid.selectedItems(), key=self.grid.row)]
        rows = sorted({index.row() for index in self.table.selectedIndexes()})
        entries = []
        for row in rows:
            item = self.table.item(row, 0)
            if item is not None:
                entry = item.data(Qt.ItemDataRole.UserRole)
                if entry:
                    entries.append(entry)
        return entries

    def show_context_menu(self, position):
        """Меню для выделенных строк."""
        view = self.views.currentWidget()
        item = view.itemAt(position)
        if item is None:
            return
        if not item.isSelected():
            view.clearSelection()
            if view is self.grid:
                item.setSelected(True)
            else:
                self.table.selectRow(item.row())

        entries = self.selected_entries()
        if not entries:
            return
        count = len(entries)
        suffix = f' ({count})' if count > 1 else ''

        menu = QMenu(self)

        redownload_action = QAction(
            self.translator.translate('redownload', 'Re-download') + suffix, menu)
        redownload_action.triggered.connect(lambda: self.redownload_many(entries))
        menu.addAction(redownload_action)

        copy_action = QAction(
            self.translator.translate('copy_link', 'Copy link') + suffix, menu)
        copy_action.triggered.connect(lambda: self.copy_links(entries))
        copy_action.setEnabled(any(e.get('url') for e in entries))
        menu.addAction(copy_action)

        # «Открыть файл» — действие для одной записи: открывать десяток видео
        # разом никто не просит.
        if count == 1:
            entry = entries[0]
            if entry.get('file_path'):
                open_action = QAction(
                    self.translator.translate('open_file', 'Open file'), menu)
                open_action.triggered.connect(lambda: self.open_file(entry))
                menu.addAction(open_action)

        menu.addSeparator()

        remove_action = QAction(
            self.translator.translate('remove_from_history', 'Remove from history') + suffix, menu)
        remove_action.triggered.connect(lambda: self.remove_many(entries))
        menu.addAction(remove_action)

        menu.exec(view.viewport().mapToGlobal(position))
        menu.deleteLater()

    def redownload_many(self, entries):
        for entry in entries:
            self.redownload(entry)

    def copy_links(self, entries):
        links = [e.get('url', '') for e in entries if e.get('url')]
        if links:
            QApplication.clipboard().setText('\n'.join(links))
            self.stats_label.setText(self.translator.translate('history_copied').format(n=len(links)))

    def _forget_unused(self, removed):
        def keys(entries):
            return {key for e in entries for key in (e.get('file_path'), e.get('url')) if key}
        self.grid.covers.forget(keys(removed) - keys(self.history_manager.get_all()))

    def remove_many(self, entries):
        for entry in entries:
            self.history_manager.remove_entry(entry['id'])
        self._forget_unused(entries)
        self._save_timer.start()
        self.load_history()

    def redownload(self, entry):
        """Re-download the entry."""
        url = entry.get('url')
        if url:
            self.redownload_requested.emit(url, str(entry.get('choice', 'auto')))

    def copy_link(self, entry):
        """Copy link to clipboard."""
        url = entry.get('url', '')
        QApplication.clipboard().setText(url)

    def open_file(self, entry):
        """Open the downloaded file."""
        file_path = entry.get('file_path', '')
        if not (file_path and os.path.isfile(file_path) and QDesktopServices.openUrl(QUrl.fromLocalFile(file_path))):
            self.stats_label.setText(self.translator.translate('file_unavailable'))

    def remove_entry(self, entry):
        """Remove entry from history."""
        entry_id = entry.get('id')
        if entry_id:
            self.history_manager.remove_entry(entry_id)
            self._forget_unused([entry])
            self._save_timer.start()
            self.load_history()

    def clear_history(self):
        """Clear all history."""
        reply = QMessageBox.question(
            self,
            self.translator.translate('confirm', 'Confirm'),
            self.translator.translate('clear_history_confirm', 'Are you sure you want to clear all history?'),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            removed = self.history_manager.get_all()
            self.history_manager.clear()
            self._forget_unused(removed)
            self.flush()
            self.load_history()

    def add_to_history(self, url, title, platform, status, file_path=None, choice='auto'):
        """Add new entry to history (called from download manager)."""
        self.history_manager.add_entry(url, title, platform, status, file_path, choice)
        self._save_timer.start()
        # Rebuilding the table for every finished task is wasted work while the
        # tab is not on screen; it is rebuilt when the tab is shown.
        if self.isVisible():
            if not self._refresh_timer.isActive():
                self._refresh_timer.start()
        else:
            self._stale = True

    def showEvent(self, event):
        super().showEvent(event)
        if self._stale:
            self._stale = False
            self.load_history()

    def flush(self):
        self._save_timer.stop()
        self.history_manager.flush()

    def update_translations(self):
        """Update UI translations."""
        self.heading.setText(self.translator.translate('history_title'))
        self.table_button.setText(self.translator.translate('history_list'))
        self.grid_button.setText(self.translator.translate('history_grid'))
        self.search_input.setPlaceholderText(
            self.translator.translate('search_history', 'Search by title or URL...')
        )
        self.btn_refresh.setText(self.translator.translate('refresh', 'Refresh'))
        self.btn_clear_all.setText(self.translator.translate('clear_all_history', 'Clear All'))
        self.copy_button.setText(self.translator.translate('copy_link'))
        self.redownload_button.setText(self.translator.translate('redownload'))

        self.table.setHorizontalHeaderLabels([
            self.translator.translate('history_date', 'Date'),
            self.translator.translate('history_column_title', 'Title'),
            self.translator.translate('history_platform', 'Platform'),
            self.translator.translate('history_status', 'Status')
        ])

        self.load_history()
