import os
import re
import threading
from enum import Enum
from PyQt6.QtCore import QObject, pyqtSignal, QUrl
from PyQt6.QtGui import QPixmap, QImage


class DownloadTask(QObject):
    class Status(Enum):
        PENDING = "pending"
        FETCHING_INFO = "fetching_info"
        DOWNLOADING = "downloading"
        PROCESSING = "processing"
        COMPLETED = "completed"
        ERROR = "error"
        STOPPED = "stopped"

    info_updated = pyqtSignal()
    status_changed = pyqtSignal(Status)
    progress_updated = pyqtSignal(int, str)
    thumbnail_loaded = pyqtSignal(QPixmap)
    thumbnail_load_requested = pyqtSignal(str, object)

    def __init__(self, url, choice='auto'):
        super().__init__()
        self.url = url
        self.choice = choice
        self.media_url = None
        self.background_player = None
        self.player_identity = None
        self.player_provider = ''
        self.player_remaining = []
        self.player_failures = []
        self.switching_player = False
        self.coub_mode = 'once'
        self.coub_outputs = []
        self.coub_looped = False
        self.referer = ''
        self.media_headers = {}
        self.media_title = ''
        self.media_duration = 0
        self.playback_size = ''
        self.fixed_height = 0
        self.can_open_player = False
        self.player_action = ''
        self.info_generation = 0
        self.error_details = ''
        self.error_key = ''
        self.error_values = {}
        self.stream_details = {}
        self.file_details = {}
        self.subtitle_opts = None
        self.save_path = ''
        self.season_folder = ''
        self.episode_number = ''
        self.title = "..."
        self.thumbnail_url = None
        self.thumbnail_urls = []
        self.selected_image = None
        self.thumbnail = None
        self.platform = "Unknown"
        self._status = self.Status.FETCHING_INFO
        self.progress = 0
        self.progress_text = ""
        self.error_message = ""
        # Something went wrong but the file was still produced.
        self.warning_message = ""
        # Set when the info fetch was retried on purpose and the download
        # should follow it without another click.
        self.auto_start = False
        self.list_item = None
        self._stop_event = threading.Event()
        self.output_path = ""
        self.temp_path = ""
        self.video_id = None
        self.current_tmpfilename = None
        self.current_filename = None
        self.final_filepath = None
        self.thumbnail_loading = False
        self.duration = None
        # Границы обрезки в секундах; None — «от начала» и «до конца»,
        # так что от нуля их надо отличать.
        self.clip_start = None
        self.clip_end = None
        # Форматы храним сокращённо: полный ответ yt-dlp — десятки килобайт
        # на видео, а в очереди их бывают сотни.
        self.formats = []
        self.audio_formats = []
        self.format_override = None
        self.video_stream = None
        self.audio_stream = None
        self.show_options = False
        self.try_player = False
        self.error_stage = ''
        self.warning_key = ''
        self.format_label = ''
        self.track_summary = None

    @property
    def has_clip(self):
        return self.clip_start is not None or self.clip_end is not None

    @property
    def status(self):
        return self._status

    def close_player(self):
        if self.background_player is not None:
            player, self.background_player = self.background_player, None
            player.close()

    def set_status(self, new_status):
        if new_status in (self.Status.ERROR, self.Status.COMPLETED, self.Status.STOPPED):
            self.close_player()
        if self._status != new_status:
            self._status = new_status
            self.status_changed.emit(new_status)

    def update_info(self, info):
        self.title = self.media_title or info.get('title') or self.url
        self.thumbnail_url = info.get('thumbnail')
        # yt-dlp orders the alternatives from worst to best.
        images = [t.get('url') for t in reversed(info.get('thumbnails') or []) if t]
        self.thumbnail_urls = list(dict.fromkeys(filter(None, [self.thumbnail_url, *images])))[:8]
        if self.thumbnail_urls:
            self.thumbnail_url = self.thumbnail_urls[0]
        self.platform = info.get('extractor_key', 'Unknown')
        self.video_id = info.get('id')
        self.duration = info.get('duration') or self.media_duration or None
        formats = [f for f in info.get('formats') or [] if f.get('format_id') and not f.get('has_drm')]
        self.formats = self._compact_formats(formats)
        self.audio_formats = [
            {key: f.get(key) for key in ('format_id', 'ext', 'language', 'acodec',
                                         'abr', 'tbr', 'audio_channels', 'format_note',
                                         'filesize', 'filesize_approx')}
            for f in reversed(formats)
            if f.get('vcodec') == 'none' and f.get('acodec') not in ('none', None)
        ]
        self.info_updated.emit()
        self.set_status(self.Status.PENDING)
        if self.choice != 'thumbnail' and self.thumbnail_url and not self.thumbnail_loading:
            self.thumbnail_loading = True
            self.thumbnail_load_requested.emit(self.thumbnail_url, self)

    @staticmethod
    def _compact_formats(formats):
        """Оставляет от списка форматов только показываемые поля.

        HLS может указывать RESOLUTION без CODECS. Неизвестный кодек не
        означает отсутствие видео. Исключаем аудио и раскадровки.
        """
        compact = []
        for fmt in formats or []:
            if fmt.get('vcodec') == 'none' or fmt.get('ext') == 'mhtml' or fmt.get('protocol') == 'mhtml':
                continue
            height = fmt.get('height')
            level = re.fullmatch(r'html5-video-(high|med|low)', str(fmt.get('format_id')))
            if not height and not level:
                continue
            compact.append({
                'format_id': fmt.get('format_id'),
                'ext': fmt.get('ext'),
                'height': height,
                'quality_level': level[1] if level else '',
                'width': fmt.get('width'),
                'bitrate': fmt.get('vbr') or (fmt.get('tbr') if fmt.get('acodec') == 'none' else None),
                'total_rate': fmt.get('tbr'),
                'language': fmt.get('language'),
                'acodec': fmt.get('acodec'),
                'abr': fmt.get('abr'),
                'fps': fmt.get('fps'),
                'vcodec': fmt.get('vcodec') or '',
                'has_audio': fmt.get('acodec') not in (None, 'none'),
                'filesize': fmt.get('filesize'),
                'filesize_approx': fmt.get('filesize_approx'),
            })
        levels = {'low': 1, 'med': 2, 'high': 3}
        compact.sort(key=lambda f: (f['height'] or 0, levels.get(f['quality_level'], 0),
                                    f['fps'] or 0, f['filesize'] or 0), reverse=True)
        return compact

    def update_current_paths(self, tmpfilename=None, filename=None):
        if tmpfilename:
            self.current_tmpfilename = tmpfilename
        if filename:
            self.current_filename = filename

    def set_thumbnail(self, pixmap):
        self.thumbnail = pixmap
        self.thumbnail_loaded.emit(pixmap)
        self.thumbnail_loading = False

    def update_progress(self, percent, text):
        self.progress = percent
        self.progress_text = text
        self.progress_updated.emit(percent, text)

    def set_error(self, message):
        self.error_message = message
        self.set_status(self.Status.ERROR)

    def release_resources(self):
        """Drops what is only needed before or during the download.

        Finished cards stay in the list for as long as the user keeps them, and
        a session with hundreds of them would otherwise hold every full-size
        thumbnail and format list.
        """
        self.thumbnail = None
        self.thumbnail_urls = []
        self.formats = []
        self.audio_formats = []

    def set_completed(self, filepath):
        self.final_filepath = filepath
        # Progress first: the card builds its "completed" text from the status
        # change, and a progress update arriving after it wipes that text.
        self.update_progress(100, "")
        self.set_status(self.Status.COMPLETED)

    def reset_for_retry(self):
        """Makes the task startable again after a stop or an error.

        The stop flag is one-shot per attempt; without a fresh one every new
        worker would stop at its first progress report.
        """
        self._stop_event = threading.Event()
        self.progress = 0
        self.coub_outputs = []
        self.coub_looped = False
        self.progress_text = ''
        self.warning_message = ""
        self.stream_details = {}
        self.file_details = {}
        self.error_details = ""
        self.error_key = ''
        self.error_values = {}
        self.error_message = ""
        self.warning_key = ''
        self.error_stage = ''
        self.current_tmpfilename = None
        self.current_filename = None
        self.set_status(self.Status.PENDING)

    def request_stop(self):
        self.switching_player = False
        self.close_player()
        self._stop_event.set()
        self.auto_start = False
        self.try_player = False
        self.show_options = False
        if self.status in (self.Status.FETCHING_INFO, self.Status.PENDING,
                           self.Status.DOWNLOADING, self.Status.PROCESSING):
            self.set_status(self.Status.STOPPED)

    def is_stop_requested(self):
        return self._stop_event.is_set()
