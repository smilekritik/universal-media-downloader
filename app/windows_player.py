"""Launch the isolated WebView2 window and accept only a confirmed HTTP stream."""
import json
import os
import re
import tempfile
import time
from contextlib import contextmanager, ExitStack
from urllib.parse import urljoin, urlsplit

from PyQt6.QtCore import QEventLoop, QObject, QProcess, QRunnable, QThreadPool, QTimer, pyqtSignal, pyqtSlot
from PyQt6.QtWidgets import QApplication
from . import paths
from .ydl_options import common_options
from .media_options import HEIGHTS
from .player_routing import PROVIDERS, remember_result, routing_config


def top_variant(body, limit=0):
    levels = []
    for attrs, path in re.findall(r'#EXT-X-STREAM-INF:([^\n]*)\n([^#\r\n]+)', body):
        height = re.search(r'RESOLUTION=\d+x(\d+)', attrs)
        if limit and (not height or int(height[1]) > limit):
            continue
        rate = re.search(r'(?:^|,)BANDWIDTH=(\d+)', attrs)
        levels.append((int(height[1]) if height else 0, int(rate[1]) if rate else 0, path.strip()))
    return max(levels)[2] if levels else None


def check_hls_access(selection, options, *, detailed=False):
    """For a season require a verified first segment. Keep manual selection permissive."""
    import yt_dlp
    from yt_dlp.networking import Request
    from yt_dlp.networking.exceptions import HTTPError, RequestError

    def open_media(url):
        parts = urlsplit(url)
        if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username is not None:
            raise ValueError('Invalid playlist entry')
        return ydl.urlopen(Request(url, headers=selection['headers']))

    checking_fragment = False
    try:
        with yt_dlp.YoutubeDL({**options, 'quiet': True, 'socket_timeout': 5}, auto_init=False) as ydl:
            url = selection['url']
            verified = False
            for _ in range(2):
                with open_media(url) as response:
                    body = response.read(1024 * 1024).decode('utf-8-sig', 'replace')
                    base = response.url
                if not body.lstrip().startswith('#EXTM3U'):
                    break
                if '#EXT-X-STREAM-INF:' in body:
                    # A denied variant must not prevent choosing a different resolution.
                    variants = re.findall(r'#EXT-X-STREAM-INF:[^\n]*\n([^#\r\n]+)', body)
                    if selection.get('episode'):
                        variants = [top_variant(body, selection.get('height_limit', 0))]
                    if len(variants) != 1 or not variants[0]:
                        break
                    url = urljoin(base, variants[0].strip())
                    continue
                if '#EXT-X-BYTERANGE:' in body or '#EXT-X-ENDLIST' not in body:
                    break
                init = re.search(r'#EXT-X-MAP:[^\n]*?URI="([^"]+)"', body)
                first = next((line.strip() for line in body.splitlines()
                              if line.strip() and not line.lstrip().startswith('#')), None)
                # A master or media playlist returning 200 says nothing about the segments.
                # Close after response headers. Do not write a partial video to disk.
                checking_fragment = True
                for part in (init[1] if init else None, first):
                    if part:
                        with open_media(urljoin(base, part)):
                            pass
                verified = bool(first)
                break
            if selection.get('episode') and not verified:
                return 'FAILED'
    except HTTPError as exc:
        exc.close()
        if detailed and checking_fragment and exc.status in (401, 403):
            return f'FRAGMENT_{exc.status}'
        if exc.status in (401, 403) or selection.get('episode'):
            return str(exc.status)
    except (RequestError, OSError, ValueError) as exc:
        if detailed and ('certificate' in str(exc).lower() or 'tls' in str(exc).lower()):
            return 'TLS'
        if selection.get('episode'):
            return 'FAILED'
    return 'OK'


class _Probe(QRunnable):
    def __init__(self, selection, settings, result_path):
        super().__init__()
        self.result_path = result_path
        self.selection = selection
        self.options = common_options(settings, account=False)
        self.options.pop('nocheckcertificate', None)

    def run(self):
        result = 'FAILED' if self.selection.get('episode') else 'OK'
        try:
            result = check_hls_access(self.selection, self.options, detailed=True)
        except Exception:
            # A failed optional check must not raise out of a Qt worker or
            # prevent the main downloader from reporting the actual error.
            pass
        try:
            with open(self.result_path + '.tmp', 'x', encoding='ascii') as reply:
                reply.write(result)
            os.replace(self.result_path + '.tmp', self.result_path)
        except OSError:
            # The user can close the window before the check finishes.
            pass


@contextmanager
def _player_profile():
    # WebView2 can keep files locked briefly after the window closes.
    # Only retry cleanup of the private folder created by this invocation.
    profile = tempfile.TemporaryDirectory(prefix='umd-view-', ignore_cleanup_errors=True)

    def cleanup():
        for delay in (0.2, 0.6, 1.5, 3):
            time.sleep(delay)
            profile.cleanup()
            if not os.path.isdir(profile.name):
                break

    try:
        yield profile.name
    finally:
        QThreadPool.globalInstance().start(cleanup)


class BackgroundPlayer(QObject):
    """Keep the original muted window alive for one confirmed download."""
    stopped = pyqtSignal()

    def __init__(self, process, resources):
        super().__init__(process.parent())
        self.process = process
        self.resources = resources
        process.finished.connect(self._finished)
        self.stopped.connect(self._terminate)
        QApplication.instance().aboutToQuit.connect(self._shutdown)

    def _finished(self, *_):
        if self.process is None:
            return
        self.process.deleteLater()
        self.process = None
        self.resources.close()
        self.deleteLater()

    def close(self):
        # Completion is also signalled directly by the worker thread.
        if self.process is not None:
            self.stopped.emit()

    @pyqtSlot()
    def _terminate(self):
        process = self.process
        if process is None:
            return
        if process.state() == QProcess.ProcessState.NotRunning:
            self._finished()
            return
        process.terminate()
        QTimer.singleShot(1500, self._kill_if_running)

    @pyqtSlot()
    def _shutdown(self):
        self._kill_if_running()
        if self.process is not None:
            self.process.waitForFinished(1500)

    @pyqtSlot()
    def _kill_if_running(self):
        if self.process is not None:
            self.process.kill()


def parse_stream(raw):
    data = json.loads(raw)
    url = data['url']
    link = urlsplit(url)
    if link.scheme not in ('http', 'https') or not link.hostname or link.username is not None:
        raise ValueError('Invalid media URL')
    # No cookies or authorization headers are copied from the page.
    headers = {}
    for key in ('Origin', 'Referer', 'User-Agent'):
        value = data.get('headers', {}).get(key)
        if not value or not isinstance(value, str) or any(ord(c) < 32 for c in value):
            continue
        if key != 'User-Agent':
            parts = urlsplit(value)
            if parts.scheme not in ('https', 'http') or not parts.hostname or parts.username is not None:
                continue
            value = parts._replace(query='', fragment='').geturl()
        headers[key] = value
    width, height = (int(data.get(k) or 0) for k in ('playbackWidth', 'playbackHeight'))
    playback = f'{width} × {height}' if 0 < width <= 32768 and 0 < height <= 32768 else ''
    episode = int(data.get('episode') or 0)
    title = str(data.get('title') or '')[:180]
    series = {}
    if episode > 0:
        season = int(data.get('season') or 0)
        voice = str(data.get('voice') or '')
        if len(voice) > 160:
            raise ValueError('Track label too long')
        movie = data.get('movie') is True
        number = (f'S{season:02}' if season else '') + f'E{episode:02}'
        limit = int(data.get('heightLimit') or 0)
        if not 0 <= limit <= 32768:
            raise ValueError('Invalid quality limit')
        if limit and height and height > limit:
            raise ValueError('Selected stream exceeds quality limit')
        series = dict(series_title=title, season=season, voice=voice, number=number, height_limit=limit,
                      fixed_height=height if playback and data.get('priority') == 1 else 0,
                      whole_season=data.get('wholeSeason') is True)
        if movie:
            series['number'] = ''
        if data.get('provider') in PROVIDERS:
            remaining = data.get('remaining') or []
            series.update(provider=data['provider'], movie=movie, player_kind=data.get('playerKind'),
                          remaining=list(dict.fromkeys(p for p in remaining
                                                       if p in PROVIDERS and p != data['provider'])))
        title = ' · '.join(filter(None, (series['number'], voice, title)))
    return dict(**series, url=url, headers=headers, playback=playback, title=title, episode=episode,
                duration=max(0, int(data.get('seconds') or 0)), quick_download=data.get('quickDownload') is True)


def player_path():
    for folder in ('player', 'vendor/player'):
        path = paths.resource_path(folder, 'Player.exe')
        if os.name == 'nt' and os.path.isfile(path):
            return path
    return None


def select_stream(url, parent, offer_series=False, *, retry_task=None):
    """None means runtime unavailable, {} means cancelled. Let Qt process worker events."""
    exe = player_path()
    if not exe:
        return None
    tr = parent.translator.translate
    config = {k: tr(k) for k in ('player_button', 'player_hint', 'player_wait', 'choose_stream',
                                  'player_max', 'player_master', 'player_no_stream', 'source_streams',
                                  'video_quality', 'best_quality', 'quality_check', 'quality_unknown', 'quality_missing',
                                  'alloha_failed', 'main_player', 'choose_movie', 'route_tls', 'route_switching', 'route_exhausted',
                                  'route_unavailable', 'route_missing', 'route_quality', 'route_playback',
                                  'player_testing', 'player_refused', 'fragment_refused', 'player_error', 'reset_streams', 'cancel',
                                  'download_with_options', 'download_now', 'series_button', 'full_season',
                                  'scan_sources', 'scan_manual_only', 'episode_count_label', 'dub_group', 'scan_unknown',
                                  'scan_page', 'scan_players', 'scan_dubs', 'scan_empty', 'scan_dub_missing',
                                  'scan_incomplete', 'scan_timeout', 'subtitles_short', 'retry',
                                  'download_season', 'download_episode',
                                  'episode_label', 'voice_label', 'series_help', 'series_progress', 'series_hint',
                                  'series_missing', 'series_added', 'season_label', 'video_found', 'stream_label')}
    config.update(routing_config(parent.settings, url, tr))
    generation = retry_task.info_generation if retry_task else None
    if retry_task:
        config['retryPlan'] = json.dumps(dict(retry_task.player_identity, players=retry_task.player_remaining))
    process = QProcess(parent)
    loop = QEventLoop()
    confirmed = b''
    background = False
    transferred = False
    episodes = []
    used = set()

    def receive():
        nonlocal confirmed, background
        while process.canReadLine():
            line = bytes(process.readLine()).strip()
            if line.startswith(b'RESULT '):
                provider, _, result = line[7:].decode('ascii', 'ignore').partition(' ')
                remember_result(parent.settings, url, provider, result)
                if retry_task and result not in ('verified', 'complete') and provider in PROVIDERS:
                    retry_task.player_failures.append(f"{provider} · {tr('route_' + result)}")
                continue
            if line == b'TLS_ERROR':
                if retry_task:
                    retry_task.error_key = 'route_tls'
                    retry_task.player_failures.append(tr('route_tls'))
                continue
            if line == b'BACKGROUND':
                background = True
                loop.quit()
                return
            if line.startswith(b'EPISODE '):
                try:
                    item = parse_stream(line[8:])
                except (ValueError, KeyError, TypeError):
                    continue
                if item.get('episode') and item['episode'] not in used:
                    used.add(item['episode'])
                    episodes.append(item)
                continue
            if not line.startswith(b'CHECK '):
                confirmed = line
                continue
            check_id, _, payload = line[6:].partition(b' ')
            if not re.fullmatch(rb'[0-9]{1,10}', check_id):
                continue
            try:
                selection = parse_stream(payload)
            except (ValueError, KeyError, TypeError):
                continue
            path = os.path.join(folder, 'check-' + check_id.decode('ascii'))
            probe = _Probe(selection, parent.settings, path)
            QThreadPool.globalInstance().start(probe)

    process.readyReadStandardOutput.connect(receive)
    process.finished.connect(loop.quit)
    QApplication.instance().aboutToQuit.connect(loop.quit)
    process.errorOccurred.connect(loop.quit)
    with ExitStack() as resources:
        folder = resources.enter_context(_player_profile())
        preferred = getattr(parent, 'active_player_choice', None) or getattr(parent, 'last_choices', {}).get('video')
        config.update(url=url, profile=folder, theme=parent.settings.value('theme', 'dark'),
                      heightLimit=preferred if preferred in HEIGHTS else '0',
                      requestSeries='1' if offer_series else '0', ownerPid=str(os.getpid()))
        timer = QTimer()
        if retry_task:
            config['heightLimit'] = str(retry_task.player_identity['heightLimit'])
            expires = time.monotonic() + 120

            def check_cancel():
                if (retry_task.info_generation != generation or not retry_task.switching_player
                        or retry_task.is_stop_requested() or time.monotonic() > expires):
                    loop.quit()

            timer.timeout.connect(check_cancel)
            timer.start(200)
        else:
            parent.setEnabled(False)
        try:
            process.start(exe, [])
            if not process.waitForStarted(4000):
                return None
            process.write((json.dumps(config) + '\n').encode())
            process.closeWriteChannel()
            if process.state() != QProcess.ProcessState.NotRunning:
                loop.exec()
            if background and process.state() == QProcess.ProcessState.Running:
                if len(episodes) != 1 or not episodes[0].get('quick_download'):
                    return {}
                process.readyReadStandardOutput.disconnect(receive)
                episodes[0]['background_player'] = BackgroundPlayer(process, resources.pop_all())
                transferred = True
                return {'episodes': episodes}
            if process.exitCode() or process.exitStatus() != QProcess.ExitStatus.NormalExit:
                return None
            receive()
            if episodes:
                return {'episodes': episodes}
            return parse_stream(confirmed) if confirmed else {}
        except (ValueError, KeyError, TypeError):
            return None
        finally:
            if not transferred:
                if process.state() != QProcess.ProcessState.NotRunning:
                    process.kill()
                    process.waitForFinished(2000)
                process.deleteLater()
            timer.stop()
            if not retry_task:
                parent.setEnabled(True)
                parent.activateWindow()
