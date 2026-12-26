import json
import time

import pytest

from app.download_task import DownloadTask
from app.player_routing import (KEY, LIFETIME, failure_reason, identity, ranked_results,
                                read_results, remember_result, routing_config, same_selection, site_key)
from app.windows_player import parse_stream
from .conftest import FakeSettings, StubTranslator
from .test_download_choices import window  # noqa: F401

KINO = 'https://mirror.sbs/series/123/?_from=kinopoisk.one'
MOVIE = 'https://example-mirror.sbs/film/123456/?utm_referrer=example.org'
CATALOG = 'https://old.yummyani.me/catalog/item/test'


def episode(source='Turbo', **params):
    data = dict(url=f'https://example.org/{source}/index.m3u8', voice='AlexFilm', episode=4, season=2,
                provider=source, remaining=['Alloha', 'Turbo'], title='Show', heightLimit=1080, quickDownload=True,
                playerKind='kino', priority=1, playbackWidth=1280, playbackHeight=720)
    data.update(params)
    return parse_stream(json.dumps(data))


def test_site_priority_scoped_bounded_and_expires():
    assert site_key(MOVIE) == site_key(KINO) == 'kino'
    assert site_key('https://new.example/film/123?_from=kinopoisk.one') == 'kino'
    assert site_key('https://yummyanime.tv/show.html') == 'tv'
    assert not site_key('https://yummyanime.tv.example/show.html')
    settings = FakeSettings()
    for _ in range(10):
        remember_result(settings, KINO, 'Turbo', 'denied')
    remember_result(settings, MOVIE, 'Alloha', 'complete')
    remember_result(settings, CATALOG, 'Kodik', 'verified')
    remember_result(settings, MOVIE, 'not a player', 'verified')
    assert len(read_results(settings)) == 3
    assert 'https' not in settings.values[KEY]
    assert ranked_results(read_results(settings), 'kino')[0][0] == 'Alloha'
    assert ranked_results(read_results(settings), 'catalog')[0][0] == 'Kodik'
    config = routing_config(settings, MOVIE, StubTranslator().translate)
    assert config['playerOrder'].startswith('Alloha,')
    assert 'denied' in json.loads(config['playerNotes'])['Turbo'].lower()
    assert read_results(settings, time.time()+LIFETIME) == []
    settings.values[KEY] = 'not json'
    assert read_results(settings) == []


@pytest.mark.parametrize('msg', [
    'CERTIFICATE_VERIFY_FAILED while trying to download fragment', 'TLS handshake failed HTTP 403',
    'Permission denied: fragment.ts', 'DRM protected video HTTP 403', 'Sign in 403',
    'Unable to open for writing: fragment 2', 'FileNotFoundError', 'No space left on device',
    'FFmpeg exited with code 403', 'Postprocessing: HTTP Error 403'])
def test_local_errors_do_not_switch(msg):
    assert not failure_reason(msg)


@pytest.mark.parametrize('msg,reason', [
    ('HTTP Error 403: Forbidden', 'denied'), ('HTTP Error 410', 'missing'),
    ('fragment not found', 'missing'), ('timed out', 'network'),
    ('requested format is not available', 'quality'), ('HTTP Error 502', 'network')])
def test_source_errors(msg, reason):
    assert failure_reason(msg) == reason


def test_identical_recipe_only():
    expected = identity(episode())
    assert same_selection(expected, episode('Alloha'))
    assert episode('Alloha')['fixed_height'] == 720
    assert episode()['remaining'] == ['Alloha']
    for changes in [dict(season=1), dict(episode=3), dict(voice='Other'), dict(heightLimit=720),
                    dict(movie=True), dict(playerKind='catalog')]:
        assert not same_selection(expected, episode('Alloha', **changes))
    with pytest.raises(ValueError):
        episode(playbackHeight=1440)
    film = episode(movie=True, episode=1, season=0)
    assert film['number'] == '' and 'E01' not in film['title']


def prepare(window, monkeypatch):
    workers = []
    m = window.download_manager
    monkeypatch.setattr(m.thread_pool, 'start', workers.append)
    task = DownloadTask(KINO, '1080')
    window._start_player_selection(task, episode(), folder='Show · S02 · AlexFilm')
    return task, m, workers


@pytest.mark.parametrize('late', (False, True))
def test_switch_once_preserves_card_folder_and_limit(window, monkeypatch, qapp, late):
    task, manager, workers = prepare(window, monkeypatch)
    calls, history = [], []
    monkeypatch.setattr(window, '_save_to_history', history.append)
    monkeypatch.setattr('app.windows_player.select_stream',
                        lambda *a, **k: calls.append(k['retry_task']) or {'episodes': [episode('Alloha')]})
    window.url_input.setText('https://example.com/new')
    if late:
        workers[0].signals.info_fetched.emit(dict(id='master', title='master'))
        assert manager.active_downloads == 1
        task.error_details = 'HTTP Error 403: fragment 7'
        workers[1].signals.error.emit('download failed')
        qapp.processEvents()
        assert not calls and manager.active_downloads == 1
        workers[1].signals.finished.emit()
    else:
        workers[0].signals.error.emit('HTTP Error 403: Forbidden')
    assert task.switching_player and not history
    qapp.processEvents()
    assert calls == [task] and manager.tasks == [task] and not history
    assert task.player_provider == 'Alloha' and task.player_remaining == []
    assert task.episode_number == 'S02E04' and task.season_folder == 'Show · S02 · AlexFilm'
    assert task.choice == '1080' and task.fixed_height == 720
    assert not workers[-1].account and manager.active_downloads == 0
    assert window.url_input.text() == 'https://example.com/new'
    workers[-1].signals.error.emit('HTTP Error 403: Forbidden')
    qapp.processEvents()
    assert task.status == task.Status.ERROR and calls == [task] and history == [task]


@pytest.mark.parametrize('case', ['stop', 'removed', 'wrong-dub', 'disabled', 'tls', 'format'])
def test_stop_or_incompatible_source(window, monkeypatch, qapp, case):
    task, manager, workers = prepare(window, monkeypatch)
    calls = []

    def picker(*args, **kwargs):
        calls.append(True)
        if case == 'removed':
            manager.remove_task(task)
        return {'episodes': [episode('Alloha', voice='Another')]}
    monkeypatch.setattr('app.windows_player.select_stream', picker)
    if case == 'disabled':
        window.settings.setValue('player_fallback', False)
    if case == 'format':
        task.format_override = '123'
    workers[0].signals.error.emit('TLS certificate verify failed' if case == 'tls' else 'HTTP Error 403')
    if case == 'stop':
        manager.stop_all()
    qapp.processEvents()
    assert bool(calls) == (case in ('wrong-dub', 'removed'))
    assert len(workers) == 1 and task.player_provider == 'Turbo'
    assert task.status == (task.Status.STOPPED if case in ('stop', 'removed') else task.Status.ERROR)
    if case == 'wrong-dub':
        assert '403' in task.error_details and task.error_key == 'route_exhausted'


def test_real_hls_late_403_restarts_in_same_folder(window, tmp_path, monkeypatch, qapp):
    """Keep yt-dlp, the download queue, HLS and FFmpeg real. Substitute only the page picker."""
    from functools import partial
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
    import shutil
    import subprocess
    import threading
    from app import paths

    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg or not shutil.which('ffprobe'):
        pytest.skip('Requires FFmpeg and ffprobe')
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=1280x720:rate=5',
                    '-t', '3', '-g', '5', '-c:v', 'libx264', '-preset', 'ultrafast',
                    '-f', 'hls', '-hls_time', '1', '-hls_playlist_type', 'vod', 'working.m3u8'],
                   check=True, cwd=tmp_path, **paths.subprocess_kwargs())
    playlist = (tmp_path / 'working.m3u8').read_text()
    assert 'working1.ts' in playlist
    (tmp_path / 'broken.m3u8').write_text(playlist.replace('working1.ts', 'denied.ts'))
    hits = []

    class Serve(SimpleHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            if self.path == '/denied.ts':
                self.send_error(403)
            else:
                super().do_GET()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Serve, directory=str(tmp_path)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{server.server_port}/'
    manager = window.download_manager
    manager.ffmpeg_path = ffmpeg
    window.settings.setValue('save_path', str(tmp_path))
    task = DownloadTask(KINO, '1080')
    switches, saved = [], []
    monkeypatch.setattr(window, '_save_to_history', lambda t: saved.append(t.status))
    monkeypatch.setattr(window, '_request_cover', lambda t: None)

    def alternate(*args, **kwargs):
        switches.append((kwargs['retry_task'], manager.active_downloads))
        return {'episodes': [episode('Alloha', url=url+'working.m3u8')]}

    monkeypatch.setattr('app.windows_player.select_stream', alternate)
    try:
        window._start_player_selection(task, episode(url=url+'broken.m3u8'), folder='Show')
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline and (not saved or manager.active_downloads):
            qapp.processEvents()
            time.sleep(.02)
        assert '/denied.ts' in hits and '/working1.ts' in hits, (hits, task.error_details)
        assert switches == [(task, 0)] and saved == [task.Status.COMPLETED], task.error_details
        assert task.player_provider == 'Alloha' and task.file_details['video']['height'] == 720
        assert len(list((tmp_path / 'Show').iterdir())) == 1
        duration = subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                                            '-of', 'csv=p=0', task.final_filepath], **paths.subprocess_kwargs())
        assert float(duration) == pytest.approx(3, abs=.08)
    finally:
        server.shutdown()
        server.server_close()
