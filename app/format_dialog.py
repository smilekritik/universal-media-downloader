from PyQt6.QtCore import Qt, QLocale, QThreadPool, QSize
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel,
                             QPushButton, QFormLayout, QTableWidget, QTableWidgetItem,
                             QHeaderView, QAbstractItemView, QTabBar, QLineEdit)

from . import coub
from .controls import ComboBox
from .media_options import AUDIO, HEIGHTS, choice_label, thumbnail_candidates
from .threads import ThumbnailWorker
from .timecode import format_timecode
from .safe_text import plain_label, tooltip


def codec_name(vcodec):
    codec = (vcodec or '').split('.')[0].lower()
    return {'avc1': 'H.264', 'h264': 'H.264', 'hev1': 'H.265', 'hvc1': 'H.265',
            'hevc': 'H.265', 'av01': 'AV1', 'vp09': 'VP9', 'vp9': 'VP9',
            'vp8': 'VP8'}.get(codec, codec.upper() or '—')


def format_size(size, translator):
    if not size:
        return translator.translate('size_unknown')
    unit, divisor = ('gb', 1024**3) if size >= 1024**3 else (
        ('mb', 1024**2) if size >= 1024**2 else ('kb', 1024))
    return translator.translate(f'size_{unit}').format(value=f'{size / divisor:.2f}')


def stream_size(fmt, duration, audio=False):
    if fmt.get('filesize') or fmt.get('filesize_approx'):
        return fmt.get('filesize') or fmt['filesize_approx']
    rate = (fmt.get('abr') or fmt.get('tbr')) if audio else fmt.get('total_rate')
    if not audio and not rate and not fmt.get('has_audio'):
        rate = fmt.get('bitrate')
    return rate * 125 * duration if duration and rate else None


def _rate(value, tr):
    return f"{value:.0f} {tr('rate_unit')}" if value else ''


def language_name(language, tr):
    if not language:
        return ''
    code = language.replace('_', '-').split('-')[0].lower()
    locale = QLocale(code)
    if locale.language() == QLocale.Language.C:
        return language
    # Keep explicit regional variants; don't infer one from a bare code.
    iso = QLocale.languageToCode(locale.language())
    native = locale.nativeLanguageName()
    name = tr('lang_' + iso, native[:1].upper() + native[1:] or language)
    return f'{name} ({language})' if len(language) > len(code) else name


def audio_fields(fmt, tr):
    name = language_name(fmt.get('language'), tr)
    for level in ('high', 'med', 'low'):
        if fmt.get('format_id') == 'html5-audio-' + level:
            name = tr('coub_' + level)
    codec = fmt.get('acodec') or ''
    if codec.startswith('mp4a.40.'):
        codec = 'AAC'
    channels = fmt.get('audio_channels')
    return [name, _rate(fmt.get('abr') or fmt.get('tbr'), tr), codec.upper(),
            str(channels) if channels else '', (fmt.get('ext') or '').upper()]


def video_fields(fmt, tr):
    size = f"{fmt['width']} × {fmt['height']}" if fmt.get('width') else f"{fmt['height']}p"
    if not fmt.get('height') and fmt.get('quality_level'):
        size = tr('coub_' + fmt['quality_level'])
    return [size, f"{fmt['fps']:g} {tr('fps_unit')}" if fmt.get('fps') else '',
            _rate(fmt.get('bitrate') or fmt.get('total_rate'), tr), codec_name(fmt['vcodec']),
            (fmt.get('ext') or '').upper()]


class ModeTabs(QTabBar):
    def wheelEvent(self, event):
        event.ignore()

    def currentData(self):
        return self.tabData(self.currentIndex())


class FormatTable(QTableWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName('FormatList')
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setIconSize(QSize(90, 50))
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(38)
        self.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    def prepare(self, mode, tr):
        self.clearSpans()
        self.setRowCount(0)
        headers = {
            'video': ['format_resolution', 'format_fps', 'format_rate', 'format_codec', 'format_container'],
            'audio': ['format_lang', 'format_rate', 'format_codec', 'format_channels', 'format_container'],
            'thumbnail': ['mode_thumbnail', 'format_resolution', 'format_container'],
        }[mode] + ['format_size']
        self.setColumnCount(len(headers))
        for col in range(len(headers)):
            self.showColumn(col)
        self.setHorizontalHeaderLabels([tr(k) for k in headers])
        head = self.horizontalHeader()
        head.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for i in (0, len(headers)-1):
            head.setSectionResizeMode(i, QHeaderView.ResizeMode.Fixed)
            self.setColumnWidth(i, 163)
        self.setAccessibleName(tr('audio_track' if mode == 'audio' else 'choose_format'))

    def add(self, fields, value=None, hint='', row=None):
        row = self.rowCount() if row is None else row
        self.insertRow(row)
        if len(fields) == 1:
            self.setSpan(row, 0, 1, self.columnCount())
        for col, field in enumerate(fields):
            item = QTableWidgetItem(field or '—')
            if col == 0:
                item.setData(Qt.ItemDataRole.UserRole, value)
            if col in (0, self.columnCount()-1):
                font = item.font()
                font.setBold(True)
                item.setFont(font)
            item.setToolTip(tooltip(hint or field))
            self.setItem(row, col, item)
        return self.item(row, 0)

    def selected(self):
        item = self.item(self.currentRow(), 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def hide_missing_fields(self):
        if self.rowCount() < 2:
            return
        for col in range(1, self.columnCount() - 1):
            if all(self.item(i, col).text() == '—' for i in range(1, self.rowCount())):
                self.hideColumn(col)

    def choose(self, value):
        for row in range(self.rowCount()):
            if self.item(row, 0).data(Qt.ItemDataRole.UserRole) == value:
                self.setCurrentCell(row, 0)
                return
        self.setCurrentCell(0, 0)


class FormatDialog(QDialog):
    """Review formats for one link without changing other queued tasks."""
    def __init__(self, translator, task, parent=None):
        super().__init__(parent)
        self.task = task
        self.translator = translator
        self.start_now = False
        self.workers = []
        self.checked_images = False
        self.images = {}
        tr = translator.translate
        self.setWindowTitle(tr('format_title'))
        self.resize(840, 662)
        self.setMinimumSize(740, 490)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)
        title = plain_label(QLabel(task.title))
        title.setMaximumHeight(58)
        title.setToolTip(tooltip(task.title))
        title.setWordWrap(True)
        title.setObjectName('TitleLabel')
        if task.media_url:
            self.media_title = QLineEdit(task.title)
            self.media_title.setMaxLength(160)
            self.media_title.setAccessibleName(tr('history_column_title'))
            self.media_title.setCursorPosition(0)
            layout.addWidget(self.media_title)
            if task.duration:
                duration = QLabel(format_timecode(task.duration))
                duration.setObjectName('HintLabel')
                layout.addWidget(duration)
            if not task.audio_formats:
                self.setMinimumHeight(300)
                self.resize(840, min(660, 352 + 38 * len(task.formats)))
        else:
            layout.addWidget(title)
        form = self.form = QFormLayout()
        form.setSpacing(10)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        layout.addLayout(form)
        self.selections = {}
        self.previous_mode = None
        self.mode = ModeTabs()
        self.mode.setObjectName('FormatModes')
        self.mode.setDrawBase(False)
        self.mode.setExpanding(False)
        self.mode.setAccessibleName(tr('download_kind'))
        for mode in ('video', 'audio', 'thumbnail'):
            if task.media_url and mode == 'thumbnail' and not task.thumbnail_urls:
                continue
            if task.choice == 'thumbnail' and not task.formats and not task.audio_formats and mode != 'thumbnail':
                continue
            index = self.mode.addTab(tr(f'mode_{mode}'))
            self.mode.setTabData(index, mode)
            if task.choice == mode or (task.choice in AUDIO and mode == 'audio'):
                self.mode.setCurrentIndex(index)
        if self.mode.count() > 1:
            form.addRow(self.mode)
        else:
            self.mode.setParent(self)
            self.mode.hide()
        self.output = ComboBox()
        for choice in AUDIO:
            self.output.addItem(choice_label(choice, translator), choice)
        self.output.setCurrentIndex(max(0, self.output.findData(task.choice)))
        form.addRow(tr('audio_output'), self.output)
        self.coub = coub.is_coub(task.url)
        if self.coub:
            self.coub_combo = ComboBox()
            for option in coub.MODES:
                self.coub_combo.addItem(tr('coub_' + option), option)
            self.coub_combo.setCurrentIndex(self.coub_combo.findData(task.coub_mode))
            self.coub_combo.setToolTip(tr('coub_hint'))
            form.addRow(tr('coub_duration'), self.coub_combo)
        self.hint = plain_label(QLabel())
        self.hint.setObjectName('HintLabel')
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.list = FormatTable()
        layout.addWidget(self.list, 3)
        self.track_heading = QLabel(tr('audio_track'))
        self.track_heading.setObjectName('TitleLabel')
        layout.addWidget(self.track_heading)
        self.audio = FormatTable()
        self.audio.prepare('audio', tr)
        if self.coub:
            self.audio.horizontalHeaderItem(0).setText(tr('audio_quality'))
        self.audio.add([tr('best_quality')])
        for fmt in task.audio_formats:
            size = stream_size(fmt, task.duration, True)
            text = ('≈ ' if size and not fmt.get('filesize') else '') + format_size(size, translator)
            self.audio.add([*audio_fields(fmt, tr), text], str(fmt['format_id']), self.format_tip(fmt))
        self.audio.hide_missing_fields()
        self.audio.choose(task.audio_stream)
        layout.addWidget(self.audio, 2)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        cancel = QPushButton(tr('cancel'))
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        buttons.addStretch()
        self.apply = QPushButton(tr('queue_link'))
        self.apply.clicked.connect(self.accept)
        buttons.addWidget(self.apply)
        self.start = QPushButton(tr('download_now'))
        self.start.setObjectName('ActionButton')
        self.start.setDefault(True)
        self.start.clicked.connect(self._download)
        buttons.addWidget(self.start)
        self.list.itemDoubleClicked.connect(self._download)
        self.mode.currentChanged.connect(self.fill)
        self.audio.currentCellChanged.connect(self.update_sizes)
        self.output.currentIndexChanged.connect(self.update_sizes)
        self.list.currentCellChanged.connect(self.refresh)
        self.fill()

    @staticmethod
    def format_tip(fmt):
        return ' · '.join(filter(None, (fmt.get('format_note'), fmt.get('language'),
                                         f"#{fmt['format_id']}")))

    def fill(self):
        if self.previous_mode:
            self.selections[self.previous_mode] = self.list.selected()
        self.previous_mode = self.mode.currentData()
        self.list.blockSignals(True)
        self.list.prepare(self.mode.currentData(), self.translator.translate)
        self.list.horizontalHeader().show()
        task = self.task
        mode = self.mode.currentData()
        self.form.setRowVisible(self.output, mode == 'audio')
        if self.coub:
            self.form.setRowVisible(self.coub_combo, mode == 'video')
        selected = None
        tr = self.translator.translate
        if mode == 'thumbnail':
            self.list.add([tr('thumb_default')])
            selected = task.selected_image
            self.probe_images()
            for url in self.images:
                self.add_image(url)
        elif mode == 'audio':
            self.list.add([tr('best_quality')])
            selected = task.audio_stream
            for fmt in task.audio_formats:
                self.list.add([*audio_fields(fmt, tr), ''], str(fmt['format_id']), self.format_tip(fmt))
            self.list.hide_missing_fields()
        else:
            limited = task.media_url and not task.formats
            label = tr('player_selected') if limited else tr('best_quality')
            if limited and task.playback_size:
                label += '   ·   ' + task.playback_size
            self.list.add([label])
            self.list.horizontalHeader().setVisible(not limited)
            selected = task.video_stream
            for fmt in task.formats:
                self.list.add([*video_fields(fmt, tr), ''], str(fmt['format_id']), self.format_tip(fmt))
            self.list.hide_missing_fields()
            if task.choice in HEIGHTS and not limited:
                selected = 'limit-' + task.choice
                self.list.add([choice_label(task.choice, self.translator)], selected)
            for preset in ('auto', 'silent'):
                if task.choice == preset:
                    selected = preset
                    self.list.add([choice_label(preset, self.translator)], preset)
            if task.audio_formats and any(not f['has_audio'] for f in task.formats):
                self.list.horizontalHeaderItem(5).setText(tr('size_with_audio'))
        if self.coub and mode in ('audio', 'video'):
            self.list.horizontalHeaderItem(0).setText(tr(mode + '_quality'))
            if mode == 'video':
                self.list.horizontalHeaderItem(5).setText(tr('coub_size'))
        self.list.choose(self.selections.get(mode, selected))
        self.list.blockSignals(False)
        self.refresh()

    def selected_video(self):
        if self.mode.currentData() == 'video':
            index = self.list.currentRow() - 1
            if 0 <= index < len(self.task.formats):
                return self.task.formats[index]
        return {}

    def refresh(self):
        mode = self.mode.currentData()
        video = self.selected_video()
        selectable = (mode == 'video' and not video.get('has_audio')
                      and self.list.selected() not in ('silent', 'auto')
                      and any(not f['has_audio'] for f in self.task.formats))
        self.audio.setVisible(bool(self.task.audio_formats and selectable))
        self.track_heading.setVisible(bool(self.task.audio_formats and selectable))
        tr = self.translator.translate
        hint = ''
        self.start.setText(tr({'thumbnail': 'save_image', 'audio': 'save_audio'}.get(mode, 'download_now')))
        available = mode != 'thumbnail' or bool(self.images)
        self.apply.setEnabled(available)
        self.start.setEnabled(available)
        if mode == 'thumbnail':
            if self.workers:
                hint = tr('checking_images')
            elif not self.images:
                hint = tr('thumbnail_unavailable')
        elif self.coub and mode == 'video':
            hint = tr('coub_quality_hint')
        elif video.get('has_audio'):
            hint = ' · '.join(filter(None, (tr('embedded_audio'), language_name(video.get('language'), tr),
                                             video.get('acodec'), _rate(video.get('abr'), tr))))
        elif not self.task.audio_formats:
            hint = tr('player_audio') if self.task.media_url else tr('no_audio_tracks')
        self.hint.setText(hint)
        self.hint.setVisible(bool(hint))
        self.update_sizes()

    def update_sizes(self):
        task = self.task
        mode = self.mode.currentData()
        if mode == 'thumbnail':
            return
        audio = task.audio_formats
        # The first track follows yt-dlp's preference order. Muxing overhead
        # and extractor estimates mean these are estimates, not byte counts.
        sound = audio[max(0, self.audio.currentRow() - 1)] if audio else {}
        for row, fmt in enumerate(audio if mode == 'audio' else task.formats, 1):
            if mode == 'audio':
                choice = self.output.currentData()
                if choice == 'original':
                    size = stream_size(fmt, task.duration, True)
                else:
                    size = int(choice.split('-')[1]) * 125 * task.duration if task.duration and not self.coub else None
            else:
                size = stream_size(fmt, task.duration)
                if not fmt['has_audio'] and audio:
                    extra = stream_size(sound, task.duration, True)
                    size = size + extra if size and extra else None
            suffix = ('≈ ' if size else '') + format_size(size, self.translator)
            size_cell = self.list.item(row, self.list.columnCount() - 1)
            size_cell.setText(suffix)
            size_cell.setToolTip(suffix)

    def probe_images(self):
        if self.checked_images:
            return
        self.checked_images = True
        settings = getattr(self.parent(), 'settings', None)
        for url in thumbnail_candidates(self.task):
            worker = ThumbnailWorker(url, self.task, settings)
            worker.check_size = True
            worker.signals.image_checked.connect(self.image_checked)
            worker.signals.finished.connect(self.image_finished)
            self.workers.append(worker)
            QThreadPool.globalInstance().start(worker)

    def image_checked(self, url, image, size, ext):
        self.images[url] = (image, size, ext)
        if self.mode.currentData() == 'thumbnail':
            self.add_image(url)
            self.refresh()

    def add_image(self, url):
        image, size, ext = self.images[url]
        area = image.width() * image.height()
        row = 1
        while row < self.list.rowCount():
            other = self.images[self.list.item(row, 0).data(Qt.ItemDataRole.UserRole)][0]
            if other.width() * other.height() < area:
                break
            row += 1
        item = self.list.add(['', f'{image.width()} × {image.height()}', ext.upper(),
                              format_size(size, self.translator)], url, row=row)
        self.list.setRowHeight(row, 66)
        item.setText('')
        item.setIcon(QIcon(QPixmap.fromImage(image)))
        if self.selections.get('thumbnail', self.task.selected_image) == url:
            self.list.setCurrentItem(item)

    def image_finished(self):
        self.workers = [w for w in self.workers if w.signals is not self.sender()]
        if not self.workers:
            self.refresh()

    def done(self, result):
        for worker in self.workers:
            worker.cancel()
        super().done(result)

    def _download(self):
        if not self.start.isEnabled():
            return
        self.start_now = True
        self.accept()

    def accept(self):
        task = self.task
        mode = self.mode.currentData()
        if task.media_url:
            task.media_title = self.media_title.text().strip() or task.title
            task.title = task.media_title
        video = self.list.selected() if mode == 'video' else None
        audio = self.list.selected() if mode == 'audio' else (
            None if self.audio.isHidden() else self.audio.selected())
        if self.coub and mode == 'video':
            task.coub_mode = self.coub_combo.currentData()
        task.video_stream = video
        task.audio_stream = audio
        task.track_summary = None
        task.format_override = None
        task.selected_image = None
        labels = []
        if mode == 'thumbnail':
            task.choice = 'thumbnail'
            task.selected_image = self.list.selected()
            if task.selected_image:
                labels.append(self.list.item(self.list.currentRow(), 1).text())
        elif mode == 'audio':
            task.choice = self.output.currentData()
            task.format_override = audio
        elif video and video.startswith('limit-'):
            task.choice = video[6:]
            task.video_stream = None
            if audio:
                task.format_override = f'bestvideo[height<={task.choice}]+{audio}'
        elif video in ('auto', 'silent'):
            task.choice = video
        else:
            task.choice = 'best'
            if video is not None:
                fmt = self.selected_video()
                if fmt['height']:
                    labels.append(f"{fmt['height']}p" + (f" {codec_name(fmt['vcodec'])}" if fmt['vcodec'] else ''))
                elif fmt.get('quality_level'):
                    labels.append(self.translator.translate('coub_' + fmt['quality_level']))
                if fmt['has_audio'] or not task.audio_formats:
                    task.format_override = video
                else:
                    task.format_override = f"{video}+{audio or 'bestaudio'}"
            elif audio is not None:
                task.format_override = f'bestvideo+{audio}'
        if audio is not None:
            fmt = next(f for f in task.audio_formats if str(f['format_id']) == audio)
            task.track_summary = dict(fmt)
        if task.choice in ('thumbnail', 'silent', 'original'):
            task.clip_start = task.clip_end = None
        task.format_label = ' · '.join(labels)
        super().accept()
