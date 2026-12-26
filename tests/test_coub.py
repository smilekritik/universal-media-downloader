from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import subprocess
import threading

import pytest
import yt_dlp

from app import coub, paths
from app.download_task import DownloadTask
from app.format_dialog import FormatDialog
from app.threads import DownloadWorker
from .conftest import FakeSettings, StubTranslator
from .test_download_choices import window  # noqa: F401

LINK = 'https://coub.com/view/abcd1'
FFMPEG = shutil.which('ffmpeg')


def test_coub_links_and_controls(window, monkeypatch, qapp):
    assert coub.is_coub(LINK + '?foo=1')
    assert coub.is_coub('https://www.coub.com/embed/abc')
    assert not coub.is_coub('https://coub.com.example/view/abc')
    assert not coub.is_coub('https://example.com/coub.com/view/abc')
    monkeypatch.setattr(window.download_manager.thread_pool, 'start', lambda worker: None)
    window.url_input.setText(LINK)
    assert window.coub_combo.isVisible() and window.coub_combo.currentData() == 'once'
    window.modes['audio'].click()
    assert window.coub_combo.isHidden()
    window.modes['video'].click()
    window.coub_combo.setCurrentIndex(2)
    window.btn_add.click()
    assert window.download_manager.tasks[0].coub_mode == 'both'
    window.url_input.setText(LINK)
    assert window.coub_combo.currentData() == 'once'
    window.url_input.setText('https://other.example/1')
    assert window.coub_combo.isHidden() and window.subtitle_button.isVisible()


def test_coub_dialog_exposes_named_qualities_and_loop_setting(qapp):
    task = DownloadTask(LINK, 'best')
    task.update_info(dict(id='abc', extractor_key='Coub', title='Sample', formats=[
        dict(format_id='html5-video-med', acodec='none', ext='mp4', filesize=3000),
        dict(format_id='html5-video-high', acodec='none', ext='mp4', filesize=5000),
        dict(format_id='html5-audio-med', acodec='mp3', vcodec='none', ext='mp3', filesize=4000),
        dict(format_id='html5-audio-high', acodec='mp3', vcodec='none', ext='mp3', filesize=6000),
    ]))
    dialog = FormatDialog(StubTranslator(), task)
    assert dialog.list.item(1, 0).text() == 'High'
    assert dialog.list.item(2, 0).text() == 'Medium'
    assert dialog.audio.item(1, 0).text() == 'High'
    dialog.list.setCurrentCell(2, 0)
    dialog.audio.setCurrentCell(2, 0)
    dialog.coub_combo.setCurrentIndex(1)
    dialog.accept()
    assert task.coub_mode == 'loop'
    assert task.format_override == 'html5-video-med+html5-audio-med'


def test_coub_both_files_available_from_history(window, monkeypatch, tmp_path):
    task = DownloadTask(LINK, 'best')
    task.coub_mode = 'both'
    task.coub_looped = True
    task.coub_outputs = [str(tmp_path / 'one.mp4'), str(tmp_path / 'loop.mp4')]
    task.title = 'Test video'
    task.set_completed(task.coub_outputs[0])
    window._save_to_history(task)
    entries = window.history_page.history_manager.get_all()
    assert [row['file_path'] for row in entries] == task.coub_outputs[::-1]
    assert [row['choice'] for row in entries] == ['coub_loop', 'coub_once']
    monkeypatch.setattr(window.download_manager.thread_pool, 'start', lambda _: None)
    for row in entries:
        window._redownload_from_history(row['url'], row['choice'])
    assert [task.coub_mode for task in window.download_manager.tasks] == ['loop', 'once']


def run_ff(*args):
    subprocess.run([FFMPEG, '-v', 'error', '-nostdin', *args], check=True, **paths.subprocess_kwargs())


@pytest.mark.skipif(not FFMPEG or not shutil.which('ffprobe'), reason='Requires FFmpeg and ffprobe')
@pytest.mark.parametrize('codec,ext', [('aac', 'm4a'), ('libmp3lame', 'mp3')])
def test_real_coub_worker_two_outputs_without_second_download(tmp_path, monkeypatch, qapp, codec, ext):
    # Local synthetic streams. Only replace Coub metadata discovery, keep yt-dlp and FFmpeg.
    run_ff('-f', 'lavfi', '-i', 'testsrc2=size=128x72:rate=25:duration=1', '-an',
           '-c:v', 'libx264', '-preset', 'ultrafast', str(tmp_path / 'clip.mp4'))
    run_ff('-f', 'lavfi', '-i', 'sine=frequency=600:sample_rate=48000:duration=3.4', '-c:a', codec,
           str(tmp_path / ('audio.' + ext)))
    hits = []

    class MediaHandler(SimpleHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            super().do_GET()

    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(MediaHandler, directory=str(tmp_path)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    root = 'http://127.0.0.1:%s/' % server.server_port

    def fake_extract(ydl, url, download=True, **kwargs):
        assert url == LINK
        data = dict(id='abcd1', title='Coub sample', extractor_key='Coub', extractor='coub',
                    duration=1, webpage_url=url, formats=[
                        dict(format_id='html5-video-high', url=root + 'clip.mp4', acodec='none'),
                        dict(format_id='html5-audio-high', url=root + 'audio.' + ext, vcodec='none')])
        return ydl.process_ie_result(data, download=download)
    monkeypatch.setattr(yt_dlp.YoutubeDL, 'extract_info', fake_extract)
    task = DownloadTask(LINK, 'best')
    task.coub_mode = 'both'
    worker = DownloadWorker(task, FakeSettings(save_path=str(tmp_path)), FFMPEG, StubTranslator())
    try:
        worker.run()
    finally:
        server.shutdown()
        server.server_close()
    assert task.status == task.Status.COMPLETED, task.error_details
    assert len(task.coub_outputs) == 2
    assert hits.count('/clip.mp4') == hits.count('/audio.' + ext) == 1
    assert not list(tmp_path.glob('.umd-coub-*'))
    for expected, filename in zip([1, 3.4], task.coub_outputs):
        assert Path(filename).parent == tmp_path
        durations = coub.track_lengths(filename, FFMPEG)
        for key in ('video', 'audio'):
            assert durations[key] == pytest.approx(expected, abs=.05)
        # Repeated picture must actually have frames throughout, not a long still.
        count = subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                                         '-show_entries', 'stream=nb_frames', '-of', 'csv=p=0', filename],
                                        **paths.subprocess_kwargs())
        assert int(count) == pytest.approx(expected * 25, abs=1)


@pytest.mark.skipif(not FFMPEG or not shutil.which('ffprobe'), reason='Requires FFmpeg and ffprobe')
@pytest.mark.parametrize('mode,audio,expected', [('once', 3, 1), ('loop', 3, 3), ('both', .5, 1)])
def test_coub_lengths(tmp_path, mode, audio, expected):
    work = tmp_path / 'stage'
    work.mkdir()
    src = work / 'source.mp4'
    run_ff('-f', 'lavfi', '-i', 'testsrc2=size=128x72:rate=25:duration=1', '-f', 'lavfi', '-i',
           f'sine=frequency=200:duration={audio}', '-c:v', 'libx264', '-c:a', 'aac', str(src))
    def run(cmd, seconds):
        subprocess.run(cmd, check=True, **paths.subprocess_kwargs())
    outputs = coub.render_versions(src, tmp_path, mode, FFMPEG, run)
    assert len(outputs) == 1
    times = coub.track_lengths(next(iter(outputs.values())), FFMPEG)
    assert times['video'] == pytest.approx(expected, abs=.09)
    assert times['audio'] == pytest.approx(min(expected, audio), abs=.05)
