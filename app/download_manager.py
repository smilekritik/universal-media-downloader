import logging
import re
from PyQt6.QtCore import QObject, pyqtSignal
from .threads import InfoWorker, DownloadWorker, ThumbnailWorker, is_certificate_error
from .download_task import DownloadTask
from .media_options import youtube_id
from . import coub
from .player_routing import can_switch, failure_reason, remember_result
from .ydl_options import error_hint, subtitle_options
from .logutil import safe_url, scrub

logger = logging.getLogger(__name__)


def pool_size(parallel_downloads):
    """Threads for the shared pool.

    Downloads occupy one thread each for their whole run; info fetches and
    thumbnails need threads of their own so they are not queued behind them.
    One formula, used at startup and whenever the setting changes.
    """
    return max(int(parallel_downloads) + 6, 8)


class DownloadManager(QObject):
    task_added = pyqtSignal(DownloadTask)
    player_needed = pyqtSignal(DownloadTask)
    retry_player_requested = pyqtSignal(DownloadTask)
    options_ready = pyqtSignal(DownloadTask)
    playlist_found = pyqtSignal(DownloadTask, str, list)
    download_started = pyqtSignal()
    all_downloads_finished = pyqtSignal()
    status_updated = pyqtSignal(str)
    summary_updated = pyqtSignal(str)
    active_threads_changed = pyqtSignal(int, int)

    def __init__(self, settings, ffmpeg_path, thread_pool, translator):
        super().__init__()
        self.settings = settings
        self.ffmpeg_path = ffmpeg_path
        self.thread_pool = thread_pool
        self.translator = translator
        self.tasks = []
        self.active_downloads = 0
        self.is_downloading_active = False
        self._workers = {}
        self.max_thumbnail_workers = 5  # Increased for better parallelism
        self.active_thumbnail_workers = 0
        self.thumbnail_queue = []
        self._thumbnail_workers = set()
        # Tasks whose old worker is still winding down after a stop; starting a
        # second worker then would put two writers on the same file.
        self._restart_after_finish = set()

    def _update_summary(self):
        total = len(self.tasks)
        done = len([t for t in self.tasks if t.status == DownloadTask.Status.COMPLETED])
        errs = len([t for t in self.tasks if t.status == DownloadTask.Status.ERROR])
        self.summary_updated.emit(self.translator.translate('queue_summary').format(
            done=done, total=total, errors=errs))
        self.active_threads_changed.emit(self.active_downloads, int(self.settings.value('parallel_downloads', 2)))

    def _normalize_url(self, url: str) -> str:
        u = url.strip()
        m = re.search(r"https?://(?:www\.)?kick\.com/[^/]+/videos/([0-9a-fA-F-]{6,})", u)
        if m:
            return f"https://kick.com/video/{m.group(1)}"
        return u

    def add_urls(self, urls, choice='auto', auto_start=False, show_options=False, subtitle_opts=None,
                 *, try_player=False, coub_mode='once'):
        for url in urls:
            url = self._normalize_url(url)
            if coub.is_coub(url):
                url = re.sub(r'^(https?://)www\.', r'\1', url, flags=re.I)
            task = DownloadTask(url, choice)
            if coub.is_coub(url) and coub_mode in coub.MODES:
                task.coub_mode = coub_mode
            task.auto_start = auto_start
            task.show_options = show_options
            task.try_player = try_player
            self.register_task(task, subtitle_opts)
            self.fetch_video_info(task)
        self._update_summary()

    def register_task(self, task, subtitle_opts=None):
        task.subtitle_opts = subtitle_options(self.settings) if subtitle_opts is None else subtitle_opts
        task.thumbnail_load_requested.connect(self.queue_thumbnail_load)
        self.tasks.append(task)
        self.task_added.emit(task)

    def queue_thumbnail_load(self, url, task):
        self.thumbnail_queue.append((url, task))
        self.process_thumbnail_queue()

    def process_thumbnail_queue(self):
        while self.thumbnail_queue and self.active_thumbnail_workers < self.max_thumbnail_workers:
            url, task = self.thumbnail_queue.pop(0)
            self.load_thumbnail(url, task)

    def load_thumbnail(self, url, task):
        self.active_thumbnail_workers += 1
        worker = ThumbnailWorker(url, task, self.settings)
        worker.signals.thumbnail_loaded.connect(lambda pixmap: self.on_thumbnail_loaded(task, pixmap))
        worker.signals.finished.connect(lambda: self.on_thumbnail_finished(task, worker))
        self._thumbnail_workers.add(worker)
        self.thread_pool.start(worker)

    def cancel_thumbnails(self):
        """Drops queued thumbnails and cuts the running ones, so a slow image
        host cannot keep the process alive after the window is closed."""
        self.thumbnail_queue = []
        for worker in list(self._thumbnail_workers):
            worker.cancel()

    def on_thumbnail_loaded(self, task, pixmap):
        task.set_thumbnail(pixmap)

    def on_thumbnail_finished(self, task, worker=None):
        self._thumbnail_workers.discard(worker)
        if (worker is not None and task in self.tasks and not task.thumbnail
                and not task.is_stop_requested() and worker.url in task.thumbnail_urls):
            index = task.thumbnail_urls.index(worker.url) + 1
            if index < min(len(task.thumbnail_urls), 3):
                self.thumbnail_queue.append((task.thumbnail_urls[index], task))
        # Runs for success and failure alike, so the worker count cannot leak.
        self.active_thumbnail_workers = max(0, self.active_thumbnail_workers - 1)
        task.thumbnail_loading = False
        self.process_thumbnail_queue()

    def fetch_video_info(self, task):
        task.info_generation += 1
        attempt = task.info_generation
        video_id = youtube_id(task.url) if task.choice == 'thumbnail' else None
        if video_id:
            self.on_info_fetched(task, {'title': f'YouTube · {video_id}', 'id': video_id,
                                        'extractor_key': 'YouTube'})
            return
        worker = InfoWorker(task.media_url or task.url, self.settings)
        worker.referer = task.referer
        worker.media_headers = task.media_headers
        worker.account = not task.media_url
        worker.thumbnail_only = task.choice == 'thumbnail'
        # A stopped lookup can finish after a retry has cleared the stop flag.
        def current(callback):
            def receive(data):
                if attempt == task.info_generation and not task.is_stop_requested():
                    callback(task, data)
            return receive
        worker.signals.info_fetched.connect(current(self.on_info_fetched))
        worker.signals.playlist_fetched.connect(current(self.on_playlist_fetched))
        worker.signals.error.connect(current(self.on_info_error))
        self.thread_pool.start(worker)

    def on_info_fetched(self, task, info):
        if task.is_stop_requested():
            return
        task.try_player = False
        task.update_info(info)
        if task.show_options:
            task.auto_start = False
            task.show_options = False
            self.options_ready.emit(task)
        elif task.auto_start:
            # "Retry all failed" asked for a download, not just for the info.
            task.auto_start = False
            if self.is_downloading_active:
                self.start_task(task)
            else:
                self._begin_downloads([task])
        self._update_summary()

    def on_playlist_fetched(self, task, info):
        """Заменяет задачу-заглушку отдельной задачей на каждое видео.

        Одной задачей плейлист качать нельзя: был бы общий прогресс и одно
        имя файла на всех.
        """
        if task.is_stop_requested():
            return
        entries = info.get('entries') or []
        urls = []
        for entry in entries:
            url = entry.get('url') or entry.get('webpage_url')
            if url:
                urls.append(url)

        if not urls:
            self.on_info_error(task, 'playlist has no entries')
            return

        # Спрашиваем до того, как очередь вырастет на несколько сотен.
        self.playlist_found.emit(task, info.get('title') or '', urls)

    def _switch_source(self, task, error):
        if not task.player_identity or is_certificate_error(error) or task.is_stop_requested():
            return False
        reason = failure_reason(error)
        if not reason:
            return False
        remember_result(self.settings, task.url, task.player_provider, reason)
        if not can_switch(task, self.settings):
            if task.player_failures:
                task.error_details = '\n'.join([*task.player_failures, task.error_details])
            return False
        task.player_failures.append(f'{task.player_provider} · {scrub(error)[:500]}')
        task.close_player()
        task.switching_player = True
        task.auto_start = False
        task.set_status(DownloadTask.Status.FETCHING_INFO)
        task.info_updated.emit()
        # A previous worker must release its slot and finish cleaning partial files first.
        if task not in self._workers:
            self.retry_player_requested.emit(task)
        return True

    def on_info_error(self, task, error):
        if task.is_stop_requested():
            return
        task.auto_start = False
        message = self.translator.translate('error_getting_info')
        task.error_stage = 'info'
        task.error_details = scrub(error)
        if self._switch_source(task, error):
            return
        task.can_open_player = ('unsupported url' in str(error).lower()
                                and task.url.startswith(('http://', 'https://')))
        try_player, task.try_player = task.try_player, False
        if try_player and task.can_open_player and not task.media_url and not is_certificate_error(error):
            self.player_needed.emit(task)
            return
        if task.media_url:
            task.can_open_player = True
        if task.can_open_player:
            message = self.translator.translate('player_error')
        if is_certificate_error(error):
            message = self.translator.translate('cert_error_hint')
        else:
            message = error_hint(error, self.translator, embedded=bool(task.media_url)) or message
        task.set_error(message)
        logger.error(f"Error fetching info for {safe_url(task.url)}: {scrub(error)}")
        self._update_summary()

    def start_all(self):
        for task in self.tasks:
            if task.status == DownloadTask.Status.FETCHING_INFO and not (task.show_options or task.switching_player):
                task.auto_start = True
        tasks_to_start = [t for t in self.tasks if t.status == DownloadTask.Status.PENDING
                          and not t.player_action and not t.auto_start]
        if not tasks_to_start:
            if not any(t.auto_start for t in self.tasks):
                self.status_updated.emit(self.translator.translate('no_links_to_download'))
            self._update_summary()
            return
        self._begin_downloads(tasks_to_start)

    def _begin_downloads(self, tasks):
        self.is_downloading_active = True
        self.download_started.emit()
        self.status_updated.emit(self.translator.translate('starting_download'))

        for task in tasks:
            self.start_task(task)
        self._update_summary()

    def retry_failed(self):
        """Requeues every task that ended in an error. Returns how many.

        Only those: other waiting tasks are left for the user to start. A task
        whose info never arrived has nothing to download yet, so its info is
        fetched again instead.
        """
        failed = [t for t in self.tasks if t.status == DownloadTask.Status.ERROR]
        to_download = []
        for task in failed:
            task.error_message = ''
            if task.video_id is None:
                task.auto_start = True
                task.set_status(DownloadTask.Status.FETCHING_INFO)
                self.fetch_video_info(task)
            else:
                task.reset_for_retry()
                to_download.append(task)

        if to_download:
            if self.is_downloading_active:
                for task in to_download:
                    self.start_task(task)
            else:
                self._begin_downloads(to_download)
        self._update_summary()
        return len(failed)

    def start_task(self, task):
        max_concurrent = int(self.settings.value('parallel_downloads', 2))
        if self.active_downloads >= max_concurrent:
            task.auto_start = True
            task.info_updated.emit()
            return
        task.auto_start = False

        self.active_downloads += 1
        task.set_status(DownloadTask.Status.DOWNLOADING)

        worker = DownloadWorker(
            task,
            self.settings,
            self.ffmpeg_path,
            self.translator
        )
        self._workers[task] = worker
        worker.signals.thumbnail_loaded.connect(task.set_thumbnail)
        worker.signals.finished.connect(lambda t=task: self.on_task_finished(t))
        worker.signals.error.connect(lambda error, t=task: self.on_task_error(t, error))

        self.thread_pool.start(worker)
        self._update_summary()

    def on_task_finished(self, task):
        if self.active_downloads > 0:
            self.active_downloads -= 1
        if task in self._workers:
            self._workers.pop(task, None)
        if task.status == DownloadTask.Status.COMPLETED:
            remember_result(self.settings, task.url, task.player_provider, 'complete')
            task.release_resources()
        if task.switching_player and task in self.tasks:
            self.retry_player_requested.emit(task)

        if task in self._restart_after_finish:
            self._restart_after_finish.discard(task)
            task.reset_for_retry()
            if self.is_downloading_active:
                self.start_task(task)
            else:
                self._begin_downloads([task])
            self._update_summary()
            return

        pending_tasks = [t for t in self.tasks if t.auto_start and t.status == DownloadTask.Status.PENDING]
        if pending_tasks:
            self.start_task(pending_tasks[0])
        elif self.active_downloads == 0 and not any(t.switching_player for t in self.tasks):
            self.is_downloading_active = False
            self.all_downloads_finished.emit()
        self._update_summary()

    def on_task_error(self, task, error_msg):
        # The worker's finished signal follows and does the bookkeeping; doing
        # it here as well released the slot twice.
        if task.is_stop_requested():
            return
        task.error_stage = 'download'
        if not self._switch_source(task, task.error_details or error_msg):
            task.set_error(error_msg)

    def stop_all(self):
        self._restart_after_finish.clear()

        for task in self.tasks:
            if task.status in (DownloadTask.Status.FETCHING_INFO, DownloadTask.Status.DOWNLOADING,
                               DownloadTask.Status.PENDING, DownloadTask.Status.PROCESSING):
                if task.status == DownloadTask.Status.PENDING and not task.auto_start:
                    continue
                task.request_stop()
                worker = self._workers.get(task)
                if worker:
                    worker.cancel()

        self.status_updated.emit(self.translator.translate('stopping_downloads'))
        self.is_downloading_active = False
        self._update_summary()

    def remove_task(self, task):
        if task in self.tasks:
            self.tasks.remove(task)
            task.request_stop()
            self._restart_after_finish.discard(task)
            worker = self._workers.pop(task, None)
            if worker:
                worker.cancel()
            self.thumbnail_queue = [(u, t) for u, t in self.thumbnail_queue if t is not task]
            task.release_resources()
            self._update_summary()

    def start_or_retry_task(self, task):
        if task.status in (DownloadTask.Status.ERROR, DownloadTask.Status.STOPPED, DownloadTask.Status.PENDING):
            if task in self._workers:
                # The previous attempt has not finished stopping yet.
                self._restart_after_finish.add(task)
                task.update_progress(task.progress, self.translator.translate('stopping_downloads'))
                return
            task.reset_for_retry()
            if task.video_id is None:
                task.auto_start = True
                task.set_status(DownloadTask.Status.FETCHING_INFO)
                self.fetch_video_info(task)
                self._update_summary()
            elif not self.is_downloading_active:
                self._begin_downloads([task])
            else:
                self.start_task(task)

    def get_completed_tasks(self):
        return [t for t in self.tasks if t.status == DownloadTask.Status.COMPLETED]
