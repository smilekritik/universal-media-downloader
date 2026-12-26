"""Small covers for cards. Decode frames and fetch public artwork off the GUI thread."""
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import requests
from PyQt6.QtCore import QObject, QRunnable, Qt, QThreadPool, pyqtSignal
from PyQt6.QtGui import QImage, QPixmap, QColor, QFont, QPainter
from . import paths
from .media_options import youtube_id
from .ydl_options import requests_proxies


def hostname(url):
    try:
        return urlsplit(url).hostname or ''
    except ValueError:
        return ''


def platform_name(url, platform=''):
    host = hostname(url).removeprefix('www.')
    for site, label in (('youtube.com', 'YouTube'), ('youtu.be', 'YouTube'), ('tiktok.com', 'TikTok'),
                        ('yummyani.me', 'Yummy Anime'), ('yummyanime.tv', 'Yummy Anime'), ('bilibili.com', 'Bilibili')):
        if host == site or host.endswith('.' + site):
            return label
    return (platform if platform not in ('Generic', 'Unknown') else '') or host or '—'


def display_title(url, title):
    if title and title.strip() not in ('', '...', '…', url):
        return title
    host = platform_name(url)
    try:
        slug = urlsplit(url).path.strip('/').split('/')[-1]
    except ValueError:
        slug = ''
    label = youtube_id(url) or slug
    if host == 'Yummy Anime':
        label = label.removesuffix('.html').replace('-', ' ').capitalize()
    return f'{host} · {label[:85]}' if label else host


def tile(image):
    """Keep portrait artwork intact on a subdued background."""
    if image.isNull():
        return image
    size = Qt.AspectRatioMode.KeepAspectRatio
    smooth = Qt.TransformationMode.SmoothTransformation
    scaled = image.scaled(320, 180, size, smooth)
    if scaled.width() >= 316 and scaled.height() >= 178:
        return scaled
    backdrop = image.scaled(14, 8).scaled(320, 180, Qt.AspectRatioMode.IgnoreAspectRatio, smooth)
    canvas = backdrop.convertToFormat(QImage.Format.Format_RGB32)
    painter = QPainter(canvas)
    painter.fillRect(canvas.rect(), QColor(0, 0, 0, 125))
    painter.drawImage((320-scaled.width())//2, (180-scaled.height())//2, scaled)
    painter.end()
    return canvas


def fallback(name, theme, *, compact=False):
    pix = QPixmap(128, 72) if compact else QPixmap(224, 126)
    pix.fill(QColor('#e6edf2' if theme == 'light' else '#222b33'))
    painter = QPainter(pix)
    painter.setPen(QColor('#3b5863' if theme == 'light' else '#acc5d1'))
    font = QFont('Segoe UI', 11, QFont.Weight.DemiBold)
    if compact:
        font.setPixelSize(13)
    painter.setFont(font)
    painter.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter,
                     painter.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, pix.width() - 18))
    painter.end()
    return pix


def useful(image):
    if image.isNull():
        return False
    sample = image.scaled(20, 12, Qt.AspectRatioMode.IgnoreAspectRatio,
                          Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_Grayscale8)
    values = bytes(sample.constBits().asstring(sample.sizeInBytes()))
    return max(values) - min(values) > 22 and sum(16 < n < 244 for n in values) > 12


def local_image(path):
    if not path or not os.path.isfile(path):
        return QImage()
    if path.lower().endswith(('.jpg', '.jpeg', '.png', '.gif', '.webp', '.avif')):
        return QImage(path)
    ffmpeg = paths.ffmpeg_path()
    if not ffmpeg:
        return QImage()
    # Seek via the container index, avoiding a decode of the entire intro.
    for second in (8, 35, 92, 1, 0):
        args = [ffmpeg, '-nostdin', '-loglevel', 'error', '-protocol_whitelist', 'file', '-threads', '1']
        if second:
            args += ['-ss', str(second)]
        result = subprocess.run(args + ['-i', path, '-frames:v', '1', '-an', '-vf',
            'scale=320:320:force_original_aspect_ratio=decrease', '-f', 'image2pipe', '-vcodec', 'mjpeg', '-'],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=4, **paths.subprocess_kwargs())
        image = QImage.fromData(result.stdout)
        if useful(image):
            return image
    return QImage()


class Poster(HTMLParser):
    image = ''

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == 'meta' and values.get('property') == 'og:image':
            self.image = values.get('content') or ''


def public_source(url):
    """No generic replay of history links, query strings, cookies or authenticated sessions."""
    video = youtube_id(url)
    if video:
        return 'https://i.ytimg.com/vi/' + video + '/mqdefault.jpg'
    host = hostname(url)
    if not host:
        return ''
    path = urlsplit(url).path
    if host in ('old.yummyani.me', 'yummyani.me', 'www.yummyani.me') and re.fullmatch(r'/catalog/item/[\w-]+/?', path):
        return 'https://' + host + path
    if host in ('yummyanime.tv', 'www.yummyanime.tv') and re.fullmatch(r'/[\w-]+\.html', path):
        return 'https://' + host + path
    if host in ('www.tiktok.com', 'tiktok.com', 'vt.tiktok.com', 'vm.tiktok.com') and re.fullmatch(
            r'/(?:@[\w.-]*/(?:video|photo)/\d+|(?:t/)?[\w-]+)/?', path):
        return 'https://' + host + path
    return ''


def public_image(source, proxies):
    if not source:
        return QImage()
    deadline = time.monotonic() + 9

    def read(url, limit):
        with requests.get(url, timeout=(3, 4), proxies=proxies, allow_redirects=False, stream=True,
                          auth=lambda r: r, headers={'User-Agent': (
                              'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                              '(KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36')}) as response:
            if getattr(response, "is_redirect", False) and hostname(url) in ('vm.tiktok.com', 'vt.tiktok.com'):
                canonical = public_source(response.headers.get('Location', ''))
                if hostname(canonical) == 'www.tiktok.com':
                    return read(canonical, limit)
            if response.status_code != 200:
                return b''
            data = bytearray()
            for chunk in response.iter_content(16384):
                data.extend(chunk)
                if len(data) > limit or time.monotonic() > deadline:
                    return b''
            return data

    host = hostname(source)
    if host == 'i.ytimg.com':
        image_url = source
    elif host.endswith('tiktok.com'):
        html = read(source, 2_500_000).decode('utf-8', 'replace')
        data = re.search(r'<script[^>]+__UNIVERSAL_DATA_FOR_REHYDRATION__[^>]*>(.*?)</script>', html, re.S)
        if not data:
            return QImage()
        detail = json.loads(data[1]).get('__DEFAULT_SCOPE__', {}).get('webapp.video-detail', {})
        item = detail.get('itemInfo', {}).get('itemStruct', {})
        video = item.get('video') or {}
        photos = item.get('imagePost') or {}
        poster = photos.get('cover') or {}
        image_url = video.get('cover') or video.get('originCover') or next(iter(poster.get('urlList') or []), '')
        if not image_url and photos.get('images'):
            image_url = next(iter(photos['images'][0].get('imageURL', {}).get('urlList') or []), '')
        if not hostname(image_url).endswith(('.tiktokcdn.com', '.tiktokcdn-us.com', '.tiktokcdn-eu.com', '.tiktok.com')):
            return QImage()
    else:
        page = Poster()
        page.feed(read(source, 2_000_000).decode('utf-8', 'replace'))
        image_url = urljoin(source, page.image)
        if not page.image or hostname(image_url) not in ('static.yani.tv', 'yummyanime.tv', 'www.yummyanime.tv'):
            return QImage()
    parts = urlsplit(image_url)
    if parts.scheme != 'https' or parts.username is not None or parts.port not in (443, None):
        return QImage()
    body = bytes(read(image_url, 5_000_000))
    if not body:
        return QImage()
    return QImage.fromData(body)


def cache_path(directory, key):
    return os.path.join(directory, hashlib.sha256(key.encode('utf-8', 'replace')).hexdigest() + '.jpg')


def save_image(directory, key, image):
    if image.isNull():
        return
    os.makedirs(directory, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=directory, suffix='.tmp', delete=False) as tmp:
        name = tmp.name
    try:
        if image.save(name, 'JPG', 84):
            os.replace(name, cache_path(directory, key))
    finally:
        if os.path.exists(name):
            os.unlink(name)


class CoverWorker(QRunnable):
    def __init__(self, owner, key, path, url, image=None):
        super().__init__()
        self.owner, self.key, self.path, self.url = owner, key, path, url
        self.image = image
        self.proxies = requests_proxies(owner.settings) if owner.settings else None

    def run(self):
        image = QImage()
        try:
            directory = self.owner.directory
            disk_key = self.key
            if self.image is None:
                cached = cache_path(directory, disk_key)
                if (not self.path or not os.path.isfile(self.path) or
                        (os.path.isfile(cached) and os.path.getmtime(cached) >= os.path.getmtime(self.path))):
                    image = QImage(cached)
                if not image.isNull():
                    return
                try:
                    image = local_image(self.path)
                except (OSError, subprocess.SubprocessError):
                    image = QImage()
                if image.isNull() and self.path:
                    image = QImage(cache_path(directory, self.url))
                if image.isNull():
                    image = public_image(public_source(self.url), self.proxies)
            else:
                image = self.image
            if not image.isNull():
                image = tile(image)
                save_image(directory, disk_key, image)
        except (OSError, ValueError, TypeError, subprocess.SubprocessError, requests.RequestException, AttributeError):
            pass
        finally:
            try:
                self.owner.ready.emit(self.key, image)
            except RuntimeError:
                pass  # The window has closed.


class Covers(QObject):
    ready = pyqtSignal(str, QImage)

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.directory = os.path.join(paths.data_dir(), 'covers')
        self.ready.connect(self._finish)
        self.cache = {}
        self.pending = {}
        self.waiting = []
        self.forgotten = set()
        self.active = 0

    def request(self, path, url, callback, image=None):
        key = path or url
        self.forgotten.discard(key)
        if image is None and key in self.cache:
            callback(self.cache[key])
            return
        if key in self.pending:
            self.pending[key].append(callback)
            return
        self.pending[key] = [callback]
        self.waiting.append(CoverWorker(self, key, path, url, image))
        self._start()

    def forget(self, keys):
        for key in keys:
            if key in self.pending:
                self.forgotten.add(key)
            self.cache.pop(key, None)
            try:
                os.unlink(cache_path(self.directory, key))
            except OSError:
                pass

    def _start(self):
        while self.active < 2 and self.waiting:
            self.active += 1
            QThreadPool.globalInstance().start(self.waiting.pop(0))

    def _finish(self, key, image):
        self.active -= 1
        pix = QPixmap.fromImage(image) if not image.isNull() else None
        if len(self.cache) >= 128:
            del self.cache[next(iter(self.cache))]
        self.cache[key] = pix
        callbacks = self.pending.pop(key, [])
        if key in self.forgotten:
            self.forgotten.discard(key)
            self.forget([key])
            pix = None
        self._start()
        for callback in callbacks:
            callback(pix)
