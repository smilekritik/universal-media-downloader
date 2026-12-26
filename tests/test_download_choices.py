import pytest
from PyQt6.QtCore import QSettings, Qt, QThreadPool, QPoint, QPointF
from PyQt6.QtGui import QImage, QWheelEvent
from PyQt6.QtWidgets import QApplication, QMessageBox, QMenu

from app import paths
from app.account_dialog import AccountDialog
from app.download_manager import DownloadManager
from app.download_task import DownloadTask
from app.format_dialog import FormatDialog, stream_size
from app.history_tab import HistoryTab
from app.main_window import MainWindow
from app.media_options import format_selector, youtube_id
from app.threads import DownloadWorker, ThumbnailWorker
from app.translation import LANGUAGES, Translator
from app.ydl_options import common_options, TempFiles
from .conftest import FakeSettings, StubTranslator

URL = 'https://www.youtube.com/watch?v=testClip123'
FORMATS = [
    dict(format_id='137', height=1080, width=1920, vcodec='avc1', acodec='none', filesize=20000000),
    dict(format_id='18', height=360, vcodec='h264', acodec='aac'),
    dict(format_id='140', vcodec='none', acodec='mp4a.40.2', language='ru', abr=128),
    dict(format_id='251', vcodec='none', acodec='opus', language='en', abr=160),
]


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(paths, 'data_dir', lambda: str(tmp_path))
    monkeypatch.setattr(MainWindow, '_startup_checks', lambda self: None)
    monkeypatch.setattr(MainWindow, 'check_ffmpeg', lambda self: None)
    settings = QSettings(str(tmp_path / 'test.ini'), QSettings.Format.IniFormat)
    settings.setValue('language', 'ru')
    translator = Translator()
    translator.set_language('ru')
    w = MainWindow(translator, settings)
    w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    w.show()
    qapp.processEvents()
    yield w
    w.close()


def task_with_formats(choice='best'):
    task = DownloadTask(URL, choice)
    task.update_info(dict(title='Test', id='abc', duration=100, formats=FORMATS))
    return task


def test_preselect_and_switch_modes_before_paste(window):
    w = window
    assert [b.text() for b in w.modes.values()] == ['Видео', 'Аудио', 'Превью']
    assert w.quality_combo.currentText() == 'Лучшее качество'
    w.quality_combo.setCurrentIndex(w.quality_combo.findData('720'))
    w.modes['audio'].click()
    assert w.quality_label.text() == 'Качество аудио'
    w.quality_combo.setCurrentIndex(w.quality_combo.findData('mp3-320'))
    w.modes['thumbnail'].click()
    assert w.quality_picker.isVisible()
    w.url_input.setText(URL)
    w.btn_add.click()
    assert w.download_manager.tasks[0].choice == 'thumbnail'
    assert w.download_manager.active_downloads == 0
    w.modes['video'].click()
    assert w.quality_combo.currentData() == '720'
    w.modes['audio'].click()
    assert w.quality_combo.currentData() == 'mp3-320'


def test_table_sizes_selected_stream_and_embedded_audio(qapp):
    task = task_with_formats()
    dialog = FormatDialog(StubTranslator(), task)
    assert dialog.list.rowCount() == 3
    assert dialog.list.item(1, 0).text() == '1920 × 1080'
    assert 'unknown' in dialog.list.item(2, 5).text().lower()
    dialog.list.setCurrentCell(1, 0)
    initial = dialog.list.item(1, 5).text()
    dialog.audio.setCurrentCell(2, 0)
    assert dialog.list.item(1, 5).text() != initial
    dialog.accept()
    assert task.format_override == '137+140'
    dialog = FormatDialog(StubTranslator(), task)
    assert dialog.audio.selected() == '140'
    dialog.list.setCurrentCell(2, 0)
    assert dialog.audio.isHidden()
    dialog.accept()
    assert task.format_override == '18'
    assert task.audio_stream is None


def test_audio_only_and_resolution_limit(qapp):
    task = task_with_formats('720')
    d = FormatDialog(StubTranslator(), task)
    d.audio.choose('251')
    d.accept()
    assert task.format_override == 'bestvideo[height<=720]+251'
    assert format_selector('720', '') == 'bestvideo[height<=720]+bestaudio/best[height<=720]'
    d = FormatDialog(StubTranslator(), task)
    d.mode.setCurrentIndex(1)
    d.list.choose('140')
    d.output.setCurrentIndex(d.output.findData('mp3-320'))
    d.accept()
    assert task.choice == 'mp3-320'
    assert task.format_override == '140'
    assert stream_size({}, None) is None


def test_thumbnail_only_fallback_and_exact_selection(qapp, tmp_path, monkeypatch):
    task = DownloadTask(URL, 'thumbnail')
    path = tmp_path / 'data.png'
    image = QImage(32, 18, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.blue)
    image.save(str(path))
    data = path.read_bytes()
    calls = []

    def download(worker):
        calls.append(worker.url)
        return b'bad image' if 'maxres' in worker.url else data

    monkeypatch.setattr(ThumbnailWorker, '_download', download)
    settings = FakeSettings(save_path=str(tmp_path), use_cookies=True)
    DownloadWorker(task, settings, None, StubTranslator()).run()
    assert task.status == task.Status.COMPLETED
    assert len(calls) == 2
    assert task.final_filepath.endswith('.png')
    first = task.final_filepath
    task.selected_image = calls[-1]
    DownloadWorker(task, settings, None, StubTranslator()).run()
    assert len(calls) == 3 and calls[-1] == task.selected_image
    assert first != task.final_filepath
    assert youtube_id(URL + '&list=test') is None
    assert youtube_id(URL.replace('www.youtube.com', 'example.com')) is None


def test_no_start_of_unrelated_tasks(qapp):
    manager = DownloadManager(FakeSettings(), None, QThreadPool(), StubTranslator())
    tasks = [task_with_formats() for _ in range(3)]
    manager.tasks = tasks
    started = []
    manager.start_task = started.append
    manager.start_or_retry_task(tasks[1])
    manager.on_task_finished(tasks[1])
    assert started == [tasks[1]]


def test_theme_confirm_and_fixed_nav(window, monkeypatch, qapp):
    w = window
    positions = []
    for button in w.nav_buttons:
        button.click()
        qapp.processEvents()
        positions.append(w.btn_downloads.mapTo(w, QPoint(0, 0)))
    assert all(pos == positions[0] for pos in positions)
    page = w.settings_page
    messages = []
    def answer(*args):
        messages.append(args[2])
        return QMessageBox.StandardButton.No if len(messages) == 1 else QMessageBox.StandardButton.Yes
    monkeypatch.setattr(QMessageBox, 'warning', answer)
    monkeypatch.setattr('app.settings_tab.ThemeManager.apply_theme', lambda self: None)
    page.theme_combo.setCurrentIndex(1)
    assert page.theme_combo.currentData() == 'dark'
    assert 'яркая вспышка' in messages[0]
    page.theme_combo.setCurrentIndex(1)
    assert w.settings.value('theme') == 'light'
    page.theme_combo.setCurrentIndex(0)
    assert len(messages) == 2


def test_wheel_does_not_change_closed_controls(window):
    page = window.settings_page
    for control in (page.container_combo, page.theme_combo, page.speed_spin, page.parallel_downloads_spin,
                    window.quality_combo, window.language_combo, *page.quality_combos.values()):
        value = getattr(control, 'value', None) or control.currentIndex
        old = value()
        for delta in (-120, 120):
            event = QWheelEvent(QPointF(), QPointF(), QPoint(), QPoint(0, delta),
                                Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                                Qt.ScrollPhase.ScrollUpdate, False)
            QApplication.sendEvent(control, event)
            assert old == value() and not event.isAccepted()


def test_session_settings_without_real_cookies(window, tmp_path, monkeypatch):
    p = window.settings_page
    assert p.cookies_checkbox.isHidden()
    assert p.change_account.text() == 'Подключить аккаунт'
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    (tmp_path / 'Google/Chrome/User Data/Profile 4').mkdir(parents=True)
    dialog = AccountDialog(p)
    dialog.next.click()
    assert dialog.pages.currentIndex() == 1 and not dialog.next.isEnabled()
    dialog.profile.setCurrentText('Profile 4')
    dialog.next.click()
    assert dialog.pages.currentIndex() == 3
    assert 'cookiesfrombrowser' not in common_options(window.settings)
    dialog.next.click()
    assert common_options(window.settings)['cookiesfrombrowser'] == ('chrome', 'Profile 4', None, None)
    p.load_settings()
    assert 'Profile 4' in p.account_status.text()
    p.cookies_checkbox.click()
    assert 'cookiesfrombrowser' not in common_options(window.settings)
    p.cookies_checkbox.click()
    cookiefile = tmp_path / 'example.txt'
    cookiefile.write_text('# Netscape HTTP Cookie File\n')
    monkeypatch.setattr('app.account_dialog.QFileDialog.getOpenFileName', lambda *args: (str(cookiefile), ''))
    for confirmed in (False, True):
        dialog = AccountDialog(p)
        dialog.from_file.click()
        dialog.next.click()
        assert dialog.pages.currentIndex() == 2
        dialog.choose_file()
        dialog.next.click()
        assert dialog.pages.currentIndex() == 3
        if not confirmed:
            dialog.cancel.click()
            assert common_options(window.settings)['cookiesfrombrowser'][1] == 'Profile 4'
        else:
            dialog.next.click()
            assert not window.settings.contains('cookie_profile')
    temp = TempFiles()
    try:
        opts = common_options(window.settings, temp)
        assert opts['cookiefile'] != str(cookiefile)
        assert 'cookiesfrombrowser' not in opts
    finally:
        temp.close()
    p.disconnect_account.click()
    assert not window.settings.contains('cookies_path')
    assert not window.settings.contains('cookie_profile')
    assert cookiefile.exists() and 'cookiefile' not in common_options(window.settings)


def test_existing_error_and_labels_switch_languages(window):
    w = window
    task = DownloadTask(URL)
    w.download_manager.register_task(task)
    w.download_manager.on_info_error(task, 'unrecognized failure')
    card = w.downloads_list.itemWidget(task.list_item)
    for i, (code, _) in enumerate(LANGUAGES):
        w.language_combo.setCurrentIndex(i)
        tr = StubTranslator(code).translate
        assert tr('error_getting_info') in card.status_label.text()
        assert w.btn_open_save.text() == tr('open_save_folder')
        assert w.btn_open_logs.text() == tr('open_logs')
        assert w.settings_page.theme_combo.currentText() == tr('theme_dark')
        assert w.btn_add.text() == tr('queue_link')
        assert w.btn_now.text() == tr('download_now')
        for mode, button in w.modes.items():
            assert button.text() == tr('mode_' + mode)


def test_live_labels_and_formats_in_every_language(window, qapp):
    w = window
    task = task_with_formats()
    dialog = FormatDialog(w.translator, task)
    dialog.list.choose('137')
    dialog.audio.choose('251')
    dialog.accept()
    w.download_manager.register_task(task)
    card = w.downloads_list.itemWidget(task.list_item)
    w.modes['thumbnail'].click()
    w.quality_picker.click()
    for code, _ in LANGUAGES:
        w.language_combo.setCurrentIndex(w.language_combo.findData(code))
        qapp.processEvents()
        tr = StubTranslator(code).translate
        assert w.btn_now.text() == tr('save_image')
        assert w.quality_picker.text() == tr('choose_image')
        assert w.link_feedback.text() == tr('image_link_prompt')
        assert w.link_feedback.isVisible()
        assert w.settings_page.speed_spin.suffix().strip() == tr('speed_unit')
        assert w.settings_page.account_status.text() == tr('account_intro')
        assert w.about_page.lbl_author.text() == tr('author')
        assert '@smilekritik' in w.about_page.lbl_author.text()
        assert tr('lang_en') in card.url_label.text() and tr('rate_unit') in card.url_label.text()
        w._more_actions()
        menu = [a.text() for a in w.more_menu.actions() if not a.isSeparator()]
        assert menu == list(map(tr, ('player_button', 'load_from_file', 'open_save_folder', 'open_logs')))
        assert w.history_page.empty_state.text() == tr('history_empty')
        assert w.history_page.copy_button.text() == tr('copy_link')
        assert w.history_page.redownload_button.text() == tr('redownload')
        assert w.subtitle_check.text() == tr('download_subtitles')
        assert w.subtitle_help.text() == tr('subtitle_langs_hint')
        dialog = FormatDialog(w.translator, task)
        assert dialog.windowTitle() == tr('format_title')
        assert dialog.audio.item(1, 0).text() == tr('lang_en')
        assert dialog.audio.item(2, 0).text() == tr('lang_ru')
        dialog.reject()


def test_preview_only_dialog_waits_for_real_images(window, monkeypatch):
    task = DownloadTask(URL, 'thumbnail')
    monkeypatch.setattr(FormatDialog, 'probe_images', lambda self: None)
    dialog = FormatDialog(window.translator, task, window)
    assert not dialog.start.isEnabled() and not dialog.apply.isEnabled()
    tr = window.translator.translate
    assert dialog.hint.text() == tr('thumbnail_unavailable')
    assert dialog.start.text() == tr('save_image')
    for w, h, size in [(320, 180, 0), (1280, 720, 54000)]:
        image = QImage(w, h, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.gray)
        dialog.image_checked(f'https://image.example/{w}', image, size, 'jpg')
    assert dialog.list.item(1, 1).text() == '1280 × 720'
    assert tr('size_kb').format(value='52.73') == dialog.list.item(1, 3).text()
    assert dialog.list.item(2, 3).text() == tr('size_unknown')
    assert dialog.start.isEnabled() and dialog.apply.isEnabled()
    dialog.list.choose('https://image.example/320')
    dialog.apply.click()
    assert task.selected_image == 'https://image.example/320'
    assert '320 × 180' in task.format_label


def test_contextual_links_queue_and_busy_stop(window, monkeypatch):
    workers, calls = [], []
    manager = window.download_manager
    monkeypatch.setattr(manager.thread_pool, 'start', workers.append)
    monkeypatch.setattr('app.windows_player.select_stream',
                        lambda url, parent, offer: calls.append((url, offer)) or {})
    series = 'https://old.yummyani.me/catalog/item/test'
    link = 'https://test.example/movie?id=5&other=1'
    window._import_lines([series, 'x', link])
    assert window.link_feedback.isVisible()
    assert len(manager.tasks) == 2 and len(workers) == 1
    episode, regular = manager.tasks
    card = window.downloads_list.itemWidget(episode.list_item)
    assert card.start_button.text() == window.translator.translate('select_episode')
    card.start_button.click()
    assert calls == [(series, True)]
    manager.start_all()
    assert not episode.auto_start and regular.auto_start
    manager.stop_all()
    assert regular.status == regular.Status.STOPPED
    manager.start_or_retry_task(regular)
    workers[0].signals.info_fetched.emit(dict(id='late'))
    workers[0].signals.error.emit('old error')
    assert regular.status == regular.Status.FETCHING_INFO and regular.video_id is None
    workers[1].signals.error.emit('connection refused')
    assert regular.status == regular.Status.ERROR
    task = task_with_formats()
    task.set_completed('done.mp4')
    manager.register_task(task)
    window.clear_completed_items()
    assert manager.tasks == [episode, regular]
    assert window._get_recent() == [link, series]
    window.recent_buttons_layout.itemAt(0).widget().click()
    assert window.url_input.text() == link and len(manager.tasks) == 2


def test_source_change_after_error_updates_same_card(window, monkeypatch):
    task = DownloadTask('https://mirror.example/film/42/', 'best')
    task.media_url = 'https://cdn.example/old.m3u8'
    task.set_error('HTTP 403')
    task.error_details = 'HTTP Error 403'
    task.can_open_player = True
    manager = window.download_manager
    manager.register_task(task)
    card = window.downloads_list.itemWidget(task.list_item)
    calls = []
    monkeypatch.setattr(manager.thread_pool, 'start', lambda worker: None)
    def player(url, parent, offer):
        calls.append((url, offer))
        return dict(url='https://cdn.example/new.m3u8', headers={}, quick_download=True)
    monkeypatch.setattr('app.windows_player.select_stream', player)
    window.url_input.setText(URL)
    for code, _ in LANGUAGES:
        window.language_combo.setCurrentIndex(window.language_combo.findData(code))
        tr = StubTranslator(code).translate
        assert card.player_button.text() == tr('change_stream')
        assert card.player_button.toolTip() == tr('change_stream_hint')
        assert card.start_button.toolTip() == tr('retry_hint')
        assert tr('player_denied') in card.status_label.text()
    card.player_button.click()
    assert calls == [(task.url, False)]
    assert manager.tasks == [task] and task.media_url.endswith('new.m3u8')
    assert window.url_input.text() == URL
    assert task.status == task.Status.FETCHING_INFO and not task.error_details


def test_toolbar_and_card_buttons_fit_small_windows(window, qapp):
    if qapp.platformName() == 'offscreen':
        pytest.skip('requires system font metrics')
    from app.theme_manager import ThemeManager
    from PyQt6.QtWidgets import QPushButton
    old_style = qapp.styleSheet()
    try:
        ThemeManager(window.settings).apply_theme()
        manager = window.download_manager
        for i in range(5):
            task = task_with_formats()
            task.title = 'A' * 180 + ' ' + str(i)
            task.media_url = 'https://cdn.example/master.m3u8'
            task.can_open_player = True
            task.error_details = 'HTTP Error 403'
            task.set_error('403')
            manager.register_task(task)
        manager._update_summary()
        card = window.downloads_list.itemWidget(manager.tasks[0].list_item)
        viewport = window.downloads_list.viewport()
        for width, height in ((960, 600), (1020, 650)):
            window.resize(width, height)
            for code, _ in LANGUAGES:
                window.language_combo.setCurrentIndex(window.language_combo.findData(code))
                for mode in ('video', 'audio', 'thumbnail'):
                    window.modes[mode].click()
                    for _ in range(4):
                        qapp.processEvents()
                    assert window.width() == width
                    assert window.downloads_list.horizontalScrollBar().maximum() == 0
                    assert card.width() <= viewport.width()
                    assert card.height() < 220, (code, card.height())
                    assert window.url_input.width() >= 180
                    for button in (window.btn_now, window.more, window.quality_picker,
                                   window.quality_combo, window.subtitle_button, *window.modes.values()):
                        if button.isVisible():
                            right = button.mapTo(window, button.rect().topRight()).x()
                            assert right < width, (code, mode, button.objectName(), right)
                    for button in card.findChildren(QPushButton):
                        if button.isVisible():
                            edge = button.mapTo(card, button.rect().bottomRight())
                            assert card.rect().contains(edge), (code, button.text(), edge, card.rect())
                            assert button.width() >= button.minimumSizeHint().width()
    finally:
        qapp.setStyleSheet(old_style)


@pytest.mark.parametrize('error,key', [
    ('Unsupported URL: https://example.org/a?private=test', 'player_error'),
    ('Failed to decrypt with DPAPI', 'account_error'),
    ('Sign in to confirm your age', 'login_required'),
    ('HTTP Error 403', 'err_access'),
    ('HTTP Error 404: Not Found', 'err_missing'),
    ('HTTP Error 429: Too Many Requests', 'err_limit'),
    ('Requested format is not available', 'err_format'),
    ('connection timed out', 'err_network'),
    ('Permission denied', 'err_file'),
    ('[WinError 5] Access is denied', 'err_file'),
    ('SSL certificate problem: self-signed certificate', 'cert_error_hint'),
    ('403 Client Error: Forbidden', 'err_access'),
    ('CERTIFICATE_VERIFY_FAILED', 'cert_error_hint'),
])
def test_error_category_and_details(qapp, error, key):
    tr = StubTranslator()
    manager = DownloadManager(FakeSettings(), None, QThreadPool(), tr)
    task = DownloadTask(URL)
    manager.on_info_error(task, error)
    assert tr.translate(key) in task.error_message
    assert task.error_details and 'private=test' not in task.error_details
    assert task.can_open_player == (key == 'player_error')


def test_history_copy_and_redownload_after_reload(window, qapp, monkeypatch):
    tab = window.history_page
    url = URL + '&t=32'
    tab.add_to_history(url, 'Clip', 'YouTube', 'completed', choice='thumbnail')
    tab.flush()
    tab = HistoryTab(StubTranslator('ru'))
    tab.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    tab.show()
    captured = []
    class Clipboard:
        def setText(self, text):
            captured.append(text)
    monkeypatch.setattr(QApplication, 'clipboard', lambda: Clipboard())
    def trigger_copy(menu, pos):
        next(a for a in menu.actions() if a.text() == 'Копировать ссылку').trigger()
    monkeypatch.setattr(QMenu, 'exec', trigger_copy)
    for grid in (False, True):
        tab.switch_view(grid)
        qapp.processEvents()
        view = tab.views.currentWidget()
        tab.show_context_menu(view.visualRect(view.model().index(0, 0)).center())
        assert tab.selected_entries()[0]['url'] == url
    assert captured == [url, url]
    tab.redownload_requested.connect(window._redownload_from_history)
    tab.redownload(tab.selected_entries()[0])
    assert window.download_manager.tasks[-1].choice == 'thumbnail'
    tab.close()


def test_no_invented_rates_for_muxed_stream(qapp):
    task = task_with_formats()
    worker = DownloadWorker(task, FakeSettings(), None, StubTranslator())
    worker._report_streams({'vcodec': 'h264', 'acodec': 'aac', 'tbr': 1000})
    assert task.stream_details['video']['rate'] is None
    assert task.stream_details['audio']['rate'] is None
    worker._report_streams({'vcodec': 'none', 'acodec': 'opus', 'abr': 145})
    assert task.stream_details['audio']['rate'] == 145


def test_cancel_before_queue_and_edit_already_queued(window, monkeypatch):
    monkeypatch.setattr(FormatDialog, 'probe_images', lambda self: None)
    monkeypatch.setattr(FormatDialog, 'exec', lambda self: self.DialogCode.Rejected)
    window.modes['thumbnail'].click()
    window.url_input.setText(URL)
    window.quality_picker.click()
    assert window.url_input.text() == URL
    assert not window.download_manager.tasks
    assert not window.history_page.history_manager.get_all()
    window.btn_add.click()
    item, = window.download_manager.tasks
    window.on_format_requested(item, window.downloads_list.itemWidget(item.list_item))
    assert item in window.download_manager.tasks and item.status == item.Status.PENDING


def test_switch_modes_remembers_chosen_streams(qapp):
    task = task_with_formats()
    dialog = FormatDialog(StubTranslator(), task)
    dialog.list.choose('137')
    dialog.audio.choose('251')
    dialog.mode.setCurrentIndex(1)
    dialog.list.choose('140')
    dialog.mode.setCurrentIndex(0)
    assert dialog.list.selected() == '137'
    assert dialog.audio.selected() == '251'
    dialog.mode.setCurrentIndex(1)
    assert dialog.list.selected() == '140'
    dialog.reject()


def test_browser_profile_list_uses_only_directory_names(window, tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    root = tmp_path / 'Google/Chrome/User Data'
    for name in ('Default', 'Profile 3', 'Cache'):
        (root / name).mkdir(parents=True)
    (root / 'Profile 12').touch()
    page = window.settings_page
    dialog = AccountDialog(page)
    dialog.next.click()
    combo = dialog.profile
    combo.refresh_profiles()
    assert [combo.itemText(i) for i in range(combo.count())] == ['Default', 'Profile 3']
    assert not combo.currentText()
    combo.setCurrentIndex(1)
    dialog.next.click()
    dialog.next.click()
    assert window.settings.value('cookie_profile') == 'Profile 3'
    page.disconnect_account.click()
    assert not window.settings.contains('cookie_profile')
    assert AccountDialog(page).profile.currentText() == ''


def test_subtitles_saved_per_task(window, monkeypatch):
    manager = window.download_manager
    monkeypatch.setattr(manager, 'fetch_video_info', lambda task: None)
    window.subtitle_check.click()
    window.subtitle_codes.setText('ru, en, ru')
    window.apply_subtitle_codes()
    manager.add_urls([URL])
    window.subtitle_check.click()
    manager.add_urls([URL])
    assert manager.tasks[0].subtitle_opts == {'writesubtitles': True, 'subtitleslangs': ['ru', 'en']}
    assert manager.tasks[1].subtitle_opts == {}


def test_late_info_after_removal_does_not_open_dialog(qapp):
    manager = DownloadManager(FakeSettings(), None, QThreadPool(), StubTranslator())
    task = DownloadTask(URL)
    manager.register_task(task)
    task.show_options = True
    ready = []
    manager.options_ready.connect(ready.append)
    manager.remove_task(task)
    manager.on_info_fetched(task, {'formats': FORMATS})
    assert not ready and not task.formats


def test_player_selection_only_forwards_media_context(window, monkeypatch):
    import json
    from app.windows_player import parse_stream
    selection = parse_stream(json.dumps({
        'url': 'https://media.example/selected.m3u8?temporary=yes',
        'headers': {'Referer': 'https://player.example/film?private=1',
                    'Origin': 'https://player.example', 'User-Agent': 'test',
                    'Authorization': 'test', 'Cookie': 'test'},
        'seconds': 1384, 'title': 'Episode 12', 'playbackWidth': 1280, 'playbackHeight': 720,
    }))
    assert selection['headers'] == {'Referer': 'https://player.example/film',
                                    'Origin': 'https://player.example', 'User-Agent': 'test'}
    monkeypatch.setattr('app.windows_player.select_stream', lambda *args: selection)
    workers = []
    monkeypatch.setattr(window.download_manager.thread_pool, 'start', workers.append)
    task = DownloadTask('https://new-site.example/film/123/', 'best')
    window.open_player(task)
    worker, = workers
    assert worker.account is False
    assert worker.media_headers == selection['headers']
    assert worker.url == selection['url']
    assert task.url == 'https://new-site.example/film/123/'
    task.update_info({'title': 'master', 'id': 'master'})
    assert task.title == 'Episode 12' and task.duration == 1384
    dialog = FormatDialog(window.translator, task)
    assert dialog.list.item(0, 0).text() == 'Поток из плеера   ·   1280 × 720'
    assert dialog.mode.count() == 2
    dialog.media_title.setText('Episode 12 · StudioBand')
    dialog.accept()
    assert task.title == 'Episode 12 · StudioBand'
    assert task.choice == 'best'


@pytest.mark.parametrize('bad_url', ['file:///C:/bad', 'data:text/plain,x', 'https://a:b@example.org/file'])
def test_non_media_source_rejected(bad_url):
    from app.windows_player import parse_stream
    import json
    with pytest.raises(ValueError):
        parse_stream(json.dumps({'url': bad_url}))


def test_player_cancel_does_not_queue_or_launch_fallback(window, monkeypatch):
    monkeypatch.setattr('app.windows_player.select_stream', lambda *args: {})
    monkeypatch.setattr(window, '_qt_player', lambda url: pytest.fail('unexpected fallback'))
    window.url_input.setText('https://example.com/film/123456/')
    window.open_link_player()
    assert not window.download_manager.tasks
    assert window.url_input.text() == 'https://example.com/film/123456/'


def test_player_master_resolutions_without_codec_metadata(window):
    task = DownloadTask('https://mirror.example/film/42/', 'best')
    task.media_url = 'https://cdn.example/film/master.m3u8'
    task.update_info(dict(duration=6738, formats=[
        dict(format_id='352', height=240, width=426, tbr=352, ext='mp4'),
        dict(format_id='5192', height=1080, width=1920, tbr=5192, ext='mp4'),
        dict(format_id='audio', height=540, vcodec='none'),
        dict(format_id='story', height=80, ext='mhtml'),
        dict(format_id='protected', height=2160, has_drm=True),
    ]))
    assert [f['height'] for f in task.formats] == [1080, 240]
    dialog = FormatDialog(window.translator, task)
    assert dialog.list.selected() is None
    assert dialog.list.item(1, 0).text() == '1920 × 1080'
    assert dialog.list.item(1, 2).text() == '5192 кбит/с'
    assert dialog.list.item(1, 3).text() == '—'
    assert dialog.list.isColumnHidden(1) and dialog.list.isColumnHidden(3)
    dialog.mode.setCurrentIndex(1)
    assert not dialog.list.isColumnHidden(1)
    dialog.mode.setCurrentIndex(0)
    assert dialog.list.item(1, 5).text().startswith('≈ ')
    dialog.list.choose('352')
    dialog.accept()
    assert task.format_override == '352'
    assert task.format_label == '240p'


def test_player_denied_offers_another_player_without_repeating_stale_request(qapp):
    from unittest.mock import Mock
    task = DownloadTask('https://mirror.example/film/42/', 'best')
    task.media_url = 'https://cdn.example/film/master.m3u8'
    tr = StubTranslator('ru')
    worker = DownloadWorker(task, FakeSettings(), None, tr)
    ydl = Mock(params={})
    error = 'HTTP Error 403: Forbidden'
    ydl.download.side_effect = RuntimeError(error)
    with pytest.raises(RuntimeError, match='403'):
        worker._download_with_retry(ydl)
    ydl.download.assert_called_once_with([task.media_url])
    assert worker._explain_error(error) == tr.translate('player_denied')
    assert worker._explain_error('CERTIFICATE_VERIFY_FAILED') == tr.translate('cert_error_hint')
    task.media_url = ''
    assert worker._explain_error(error) == tr.translate('err_access')


@pytest.mark.parametrize('denied, expected', [('/main.m3u8', '403'), ('/init.mp4', '403'), ('/0.m4s', '401'), ('', 'OK')])
def test_player_probes_first_fragment_before_dismissing_page(denied, expected):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread
    from app.windows_player import check_hls_access
    visited = []
    playlists = {
        '/main.m3u8': '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=900000\nmedia.m3u8',
        '/media.m3u8': '#EXTM3U\n#EXT-X-MAP:URI="init.mp4"\n#EXTINF:3,\n0.m4s\n#EXT-X-ENDLIST',
        '/multi': '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\na\n#EXT-X-STREAM-INF:BANDWIDTH=2\nb',
    }

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            visited.append((self.path, self.headers.get('Referer'), self.headers.get('Cookie')))
            self.send_response(int(expected) if self.path == denied else 200)
            self.end_headers()
            self.wfile.write(playlists.get(self.path, '').encode())

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            root = f'http://127.0.0.1:{server.server_port}'
            stream = {'url': root + '/main.m3u8', 'headers': {'Referer': root}}
            assert check_hls_access(stream, {'proxy': ''}) == expected
            assert all(origin == root and cookie is None for _, origin, cookie in visited)
            assert visited[-1][0] == (denied or '/0.m4s')
            detailed = 'FRAGMENT_' + expected if denied.endswith(('.m4s', '.mp4')) else expected
            assert check_hls_access(stream, {'proxy': ''}, detailed=True) == detailed
            stream['url'] = root + '/multi'
            assert check_hls_access(stream, {'proxy': ''}) == 'OK'
            assert visited[-1][0] == '/multi'
        finally:
            server.shutdown()
            thread.join(timeout=2)


@pytest.mark.parametrize('quick', [True, False])
@pytest.mark.parametrize('existing', [True, False])
def test_player_action_after_analysis(window, monkeypatch, quick, existing):
    import json
    from app.windows_player import parse_stream

    selection = parse_stream(json.dumps({
        'url': 'https://video.example/episode.m3u8',
        'title': 'Episode 12', 'quickDownload': quick,
    }))
    monkeypatch.setattr('app.windows_player.select_stream', lambda *_: selection)
    dialogs = []
    workers = []
    manager = window.download_manager
    monkeypatch.setattr(manager.thread_pool, 'start', workers.append)
    monkeypatch.setattr(window, 'on_format_requested', lambda task, widget: dialogs.append(task) or True)
    task = DownloadTask('https://example.com/show/', '720')
    if existing:
        manager.register_task(task)
        task.set_error('Previous stream failed')
        task.format_override = 'stale'
        task.show_options = quick
        task.auto_start = not quick

    window.open_player(task)
    assert manager.tasks == [task]
    assert task.status == task.Status.FETCHING_INFO
    assert task.choice == '720' and task.format_override is None
    assert task.auto_start is quick and task.show_options is not quick
    info, = workers
    info.signals.info_fetched.emit({'title': 'playlist', 'formats': FORMATS})
    assert not task.show_options and not task.auto_start
    if quick:
        assert not dialogs
        assert len(workers) == 2 and isinstance(workers[1], DownloadWorker)
        assert workers[1].task is task and task.status == task.Status.DOWNLOADING
        task.set_status(task.Status.STOPPED)
        manager.on_task_finished(task)
    else:
        assert dialogs == [task] and len(workers) == 1
        assert task.status == task.Status.PENDING


@pytest.mark.parametrize('url', [
    'https://yummyanime.tv/123-sample-show.html',
    'https://old.yummyani.me/catalog/item/a-show',
    'https://new-mirror.example/film/123456/?_from=kinopoisk.one&test=1',
    'https://new-mirror.example/series/123456/?_from=kinopoisk.one',
    'https://example-mirror.sbs/series/123/',
])
def test_download_opens_player_and_cancel_keeps_link(window, monkeypatch, url):
    calls = []
    monkeypatch.setattr('app.windows_player.select_stream',
                        lambda link, parent, offer: calls.append((link, offer)) or {})
    window.url_input.setText(url)
    window.btn_now.click()
    window.player_button.click()
    window.quality_picker.click()
    assert calls == [(url, True), (url, False), (url, False)]
    assert window.url_input.text() == url
    assert not window.download_manager.tasks


def test_unknown_page_falls_back_once_without_losing_new_input(window, monkeypatch):
    calls, workers = [], []
    manager = window.download_manager
    monkeypatch.setattr(manager.thread_pool, 'start', workers.append)
    monkeypatch.setattr('app.windows_player.select_stream', lambda *args: calls.append(args[0]) or {})
    link = 'https://yummyanime.tv.other.example/page.html'
    window.url_input.setText(link)
    window.btn_now.click()
    window.url_input.setText(URL)
    assert not calls
    workers[0].signals.error.emit('Unsupported URL')
    assert calls == [link] and not manager.tasks
    assert window.url_input.text() == URL


@pytest.mark.parametrize('action', ['stop', 'certificate', 'queued'])
def test_no_automatic_browser_on_stop_cert_or_bulk_add(window, monkeypatch, action):
    workers, calls = [], []
    manager = window.download_manager
    monkeypatch.setattr(manager.thread_pool, 'start', workers.append)
    monkeypatch.setattr('app.windows_player.select_stream', lambda *args: calls.append(args) or {})
    window.url_input.setText('https://other.example/movie')
    window.on_add_link(auto_start=action != 'queued')
    if action == 'stop':
        manager.stop_all()
    reason = 'Unsupported URL'
    if action == 'certificate':
        reason += ' [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed'
    workers[0].signals.error.emit(reason)
    task, = manager.tasks
    assert not calls and not task.try_player
    assert task.status == (task.Status.STOPPED if action == 'stop' else task.Status.ERROR)


def test_season_queues_distinct_tasks_with_one_recent_link(window, monkeypatch):
    import json
    from app.windows_player import parse_stream
    link = 'https://yummyanime.tv/test.html'
    episodes = [parse_stream(json.dumps(dict(url=f'https://cdn.example/{n}.m3u8', episode=n,
                                            title='Show', voice='Dub', season=1, quickDownload=True)))
                for n in (1, 2, 3)]
    manager = window.download_manager
    workers, recent = [], []
    monkeypatch.setattr(window, '_add_recent', recent.append)
    monkeypatch.setattr(manager.thread_pool, 'start', workers.append)
    monkeypatch.setattr('app.windows_player.select_stream', lambda *_: {'episodes': episodes})
    window.url_input.setText(link)
    window.url_input.returnPressed.emit()
    assert len(manager.tasks) == len(workers) == 3
    assert recent == [link] and not window.url_input.text()
    assert {task.season_folder for task in manager.tasks} == {'Show · S01 · Dub'}
    assert [task.episode_number for task in manager.tasks] == ['S01E01','S01E02','S01E03']
    for n, (task, worker) in enumerate(zip(manager.tasks, workers[:]), 1):
        assert task.title.startswith(f'S01E0{n} · Dub')
        assert task.choice == 'best' and task.url == link and not worker.account
        assert task.media_url.endswith(f'/{n}.m3u8')
        worker.signals.info_fetched.emit({'title': 'master', 'formats': FORMATS})
    assert manager.active_downloads == 2 and manager.tasks[2].auto_start
    for task in manager.tasks:
        assert task.status == task.Status.DOWNLOADING
        task.set_status(task.Status.STOPPED)
        manager.on_task_finished(task)
    assert manager.active_downloads == 0


def test_season_prefers_resolution_then_bandwidth():
    from app.windows_player import top_variant
    body = ('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=4000,RESOLUTION=1920x1080\r\nfull.m3u8\r\n'
            '#EXT-X-STREAM-INF:BANDWIDTH=2000,RESOLUTION=1920x1080\nlow.m3u8\n'
            '#EXT-X-STREAM-INF:BANDWIDTH=5000,RESOLUTION=1280x720\nsmall.m3u8')
    assert top_variant(body) == 'full.m3u8'
    assert top_variant(body, 720) == 'small.m3u8'
    assert top_variant(body, 480) is None
    assert top_variant('#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=4000\na', 1080) is None
    assert top_variant('#EXTM3U') is None


def test_series_respects_link_quality_cap(window, monkeypatch):
    import json
    from app.windows_player import parse_stream
    url = 'https://other.example/series/654321/?_from=kinopoisk.one'
    streams = [dict(url=f'https://example.org/{n}.m3u8', episode=n, heightLimit=1080,
                    season=11, title='Test', wholeSeason=True) for n in (1, 2)]
    calls = []
    monkeypatch.setattr('app.windows_player.select_stream', lambda link, parent, offer:
                        calls.append((offer, parent.last_choices['video'])) or
                        {'episodes': [parse_stream(json.dumps(s)) for s in streams]})
    monkeypatch.setattr(window.download_manager.thread_pool, 'start', lambda _: None)
    window.quality_combo.setCurrentIndex(window.quality_combo.findData('1080'))
    window.url_input.setText(url)
    window.btn_now.click()
    assert calls == [(True, '1080')]
    assert [t.choice for t in window.download_manager.tasks] == ['1080', '1080']
    with pytest.raises(ValueError):
        parse_stream(json.dumps(dict(streams[0], playbackHeight=2160)))


def test_background_scan_translations():
    import json
    import re
    from pathlib import Path
    root = Path(__file__).parents[1]
    keys = set()
    for name in ('Scan.cs', 'Series.cs', 'PlayerBar.cs', 'Player.cs', 'Routing.cs'):
        source = (root / 'tools' / name).read_text(encoding='utf8')
        keys.update(re.findall(r'config\["(\w+)"\]', source))
        keys.update(re.findall(r'Action\("(\w+)"', source))
    keys -= {'profile', 'url', 'theme', 'requestSeries'}
    bridge = (root / 'app/windows_player.py').read_text(encoding='utf8')
    for key in keys:
        assert f"'{key}'" in bridge, key
    for lang in ('en', 'ru', 'fr', 'uk', 'es', 'zh'):
        strings = json.loads((root / 'assets' / f'{lang}.json').read_text(encoding='utf8'))
        assert all(strings.get(key) for key in keys)
        assert '{n}' in strings['download_episode']


def test_unsupported_best_link_requests_scan_only(window, monkeypatch):
    workers, calls = [], []
    monkeypatch.setattr(window.download_manager.thread_pool, 'start', workers.append)
    monkeypatch.setattr('app.windows_player.select_stream',
                        lambda url, parent, offer: calls.append(offer) or {})
    window.url_input.setText('https://new.example/video')
    window.btn_now.click()
    workers[0].signals.error.emit('Unsupported URL')
    assert calls == [True]
    assert window.url_input.text() == 'https://new.example/video'


def test_partial_season_keeps_folder_even_with_one_episode(window, monkeypatch, tmp_path):
    import json
    from app.windows_player import parse_stream
    episode = parse_stream(json.dumps(dict(url='https://cdn.example/video.m3u8', episode=9, season=2,
                                          title='../A:B/100%', voice='Dub', wholeSeason=True)))
    monkeypatch.setattr('app.windows_player.select_stream', lambda *_: {'episodes': [episode]})
    monkeypatch.setattr(window.download_manager.thread_pool, 'start', lambda _: None)
    window.open_player(DownloadTask(URL), True)
    task, = window.download_manager.tasks
    assert task.season_folder == 'A B 100 · S02 · Dub'
    assert task.episode_number == 'S02E09'
    directory = paths.season_directory(str(tmp_path), task.season_folder)
    assert (tmp_path / task.season_folder).is_dir()
    assert paths.season_directory(str(tmp_path), task.season_folder) == directory
    with pytest.raises(ValueError):
        paths.season_directory(str(tmp_path), '../bad')
    assert paths.season_directory(str(tmp_path), '') == str(tmp_path)


def test_thumbnail_falls_back_to_metadata_list(qapp):
    task = DownloadTask(URL)
    seen = []
    task.thumbnail_load_requested.connect(lambda url, _: seen.append(url))
    task.update_info({'title': 'Clip', 'thumbnails': [{'url': 'https://cdn.example/a.jpg'}]})
    assert seen == ['https://cdn.example/a.jpg']


def test_cover_rejects_flat_video_frames(qapp):
    from app.covers import tile, useful
    image = QImage(90, 160, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.black)
    assert not useful(image)
    for x in range(45):
        for y in range(160):
            image.setPixelColor(x, y, Qt.GlobalColor.green)
    assert useful(image)
    assert (tile(image).width(), tile(image).height()) == (320, 180)


def test_cover_sources_exclude_arbitrary_history_urls():
    from app.covers import public_source, display_title
    assert not public_source('https://localhost/a')
    assert not public_source('https://old.yummyani.me.example/catalog/item/movie')
    assert public_source('https://old.yummyani.me/catalog/item/test?secret=1') == (
        'https://old.yummyani.me/catalog/item/test')
    assert public_source(URL + '&private=secret') == 'https://i.ytimg.com/vi/testClip123/mqdefault.jpg'
    assert display_title(URL, '...') == 'YouTube · testClip123'


@pytest.mark.parametrize("event", ["error", "completed", "stopped", "remove", "cancel_info", "close"])
def test_hidden_player_released_once(window, monkeypatch, event):
    from unittest.mock import Mock
    player = Mock()
    link = 'https://example.org/series/test/'
    episode = dict(episode=1, url='https://cdn.example/one.m3u8', headers={}, title='Episode',
                   quick_download=True, background_player=player)
    monkeypatch.setattr('app.windows_player.select_stream', lambda *_: {'episodes': [episode]})
    monkeypatch.setattr(window.download_manager.thread_pool, 'start', lambda _: None)
    window.open_player(DownloadTask(link), True)
    task, = window.download_manager.tasks
    assert task.background_player is player
    player.close.assert_not_called()
    if event == 'remove':
        window.remove_download_item(task)
    elif event == 'close':
        window.close()
    elif event == 'cancel_info':
        window.download_manager.stop_all()
    else:
        task.set_status(task.Status.DOWNLOADING)
        task.set_status(task.Status[event.upper()])
    task.request_stop()
    player.close.assert_called_once_with()
    assert task.background_player is None


def test_background_player_closes_on_gui_thread(qapp):
    from contextlib import ExitStack
    import sys
    from threading import Thread
    from PyQt6.QtCore import QProcess, QThread
    from app.windows_player import BackgroundPlayer
    process = QProcess(qapp)
    process.start(sys.executable, ['-c', 'import time; time.sleep(20)'])
    assert process.waitForStarted(3000)
    closed = []
    stack = ExitStack()
    stack.callback(lambda: closed.append(QThread.currentThread()))
    player = BackgroundPlayer(process, stack)
    worker = Thread(target=player.close)
    worker.start()
    worker.join()
    qapp.processEvents()
    if player.process is not None:
        player._shutdown()
    assert closed == [qapp.thread()]
    assert player.process is None
