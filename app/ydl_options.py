"""yt-dlp options that both the info fetch and the download share.

Kept free of Qt so it can be tested with a plain stand-in for QSettings.
"""
import logging
import os
import re
import shutil
import sys
import tempfile
import threading

logger = logging.getLogger(__name__)


class TempFiles:
    """Files a single worker created and must remove when it is done."""

    def __init__(self):
        self.paths = []

    def add(self, path):
        self.paths.append(path)

    def close(self):
        for path in self.paths:
            try:
                os.remove(path)
            except OSError:
                pass
        self.paths = []


# yt-dlp rewrites its cookiefile when the YoutubeDL object closes. With several
# workers on the user's file that truncates it under the others, so each worker
# gets a private copy and the original is never opened for writing.
_snapshot_lock = threading.Lock()


def snapshot_cookie_file(path, temp: TempFiles) -> str:
    with _snapshot_lock:
        fd, copy = tempfile.mkstemp(prefix='umd-cookies-', suffix='.txt')
        os.close(fd)
        temp.add(copy)
        shutil.copyfile(path, copy)
    return copy


def cookie_options(settings, temp: TempFiles = None) -> dict:
    opts = {}
    if not settings.value('use_cookies', False, type=bool):
        return opts
    if settings.value('cookie_source_type', 'file') == 'file':
        cookie_file = settings.value('cookies_path', '')
        if not cookie_file or not os.path.isfile(cookie_file):
            raise ValueError('Missing cookies.txt')
        if temp is None:
            raise ValueError('a cookie file needs a TempFiles to clean up its copy')
        opts['cookiefile'] = snapshot_cookie_file(cookie_file, temp)
    else:
        browser = settings.value('cookie_browser', settings.value('cookie_source', 'none'))
        if not browser or browser == 'none':
            raise ValueError('Missing cookie browser')
        profile = str(settings.value('cookie_profile', '') or '').strip()
        opts['cookiesfrombrowser'] = (browser, profile, None, None) if profile else (browser,)
    return opts


def error_hint(message, translator, *, embedded=False):
    message = str(message).lower()
    if any(s in message for s in ('http error 404', '404 client error', '404 not found')):
        return translator.translate('err_missing')
    if any(s in message for s in ('http error 429', '429 client error', '429 too many requests')):
        return translator.translate('err_limit')
    if 'requested format is not available' in message:
        return translator.translate('err_format')
    if any(marker in message for marker in ('dpapi', 'decrypt cookie', 'cookie database',
                                             'cookies database', 'cookiejar',
                                             'cookie browser', 'cookies.txt', 'cookies file',
                                             'load cookies', 'netscape format')):
        return translator.translate('account_error')
    if any(marker in message for marker in ('sign in', 'log in', 'login required',
                                             'logged-in', 'members-only', 'private video', 'requires authentication',
                                             'authentication is required')):
        return translator.translate('login_required')
    if any(s in message for s in ('http error 403', 'http error 401', '403 client error',
                                   '401 client error', '403 forbidden', '401 unauthorized', 'ip address is blocked')):
        return translator.translate('player_denied' if embedded else 'err_access')
    if any(s in message for s in ('no space left', 'permission denied', 'unable to open for writing', 'access is denied',
                                   'read-only file', 'output file missing', 'winerror 5', 'winerror 112', 'disk full')):
        return translator.translate('err_file')
    if any(s in message for s in ('timed out', 'timeout', 'connection refused', 'connection reset',
                                   'network is unreachable', 'getaddrinfo', 'resolve host',
                                   'name resolution', 'proxyerror', 'unable to connect')):
        return translator.translate('err_network')
    return ''


def proxy_url(settings) -> str:
    return str(settings.value('proxy_url', '') or '').strip()


def requests_proxies(settings):
    """The same proxy for plain `requests` calls (thumbnails, update checks).

    None, not an empty dict, when no proxy is set, so the system settings that
    requests reads from the environment stay in effect.
    """
    proxy = proxy_url(settings)
    return {'http': proxy, 'https': proxy} if proxy else None


def common_options(settings, temp: TempFiles = None, *, account=True) -> dict:
    opts = {
        # EJS support for YouTube (requires Deno runtime)
        'enable_js': True,
        'remote_components': {'ejs:github': True},
    }
    if account:
        opts.update(cookie_options(settings, temp))
    # yt-dlp trusts its bundled certifi list by default, which a company proxy
    # or an antivirus that inspects HTTPS does not sign for. "no-certifi" is a
    # documented yt-dlp compat option that switches to the system store (the
    # Windows one on Windows) while still verifying every certificate.
    if settings.value('use_system_certs', sys.platform == 'win32', type=bool):
        opts['compat_opts'] = ['no-certifi']
    # Off unless the user asks: it used to be forced on for every request,
    # which silently lets anyone on the network read or alter the traffic.
    if settings.value('ignore_ssl_errors', False, type=bool):
        opts['nocheckcertificate'] = True
    # An empty value must stay unset: yt-dlp reads proxy='' as "go direct" and
    # would then ignore the system proxy settings.
    proxy = proxy_url(settings)
    if proxy:
        opts['proxy'] = proxy
    return opts


def speed_limit_bytes(settings) -> int:
    """Per-download cap in bytes per second; 0 means unlimited."""
    try:
        kbps = int(settings.value('speed_limit_kbps', 0))
    except (TypeError, ValueError):
        return 0
    return max(0, kbps) * 1024


def download_options(settings, temp: TempFiles = None, *, account=True) -> dict:
    opts = common_options(settings, temp, account=account)
    limit = speed_limit_bytes(settings)
    if limit:
        opts['ratelimit'] = limit
    return opts


DEFAULT_SUBTITLE_LANGS = 'en,ru,uk'


def parse_subtitle_langs(text) -> list:
    """Language codes from a free-form "en, ru;uk" string, in order, no repeats.

    An empty or missing value falls back to the defaults so that switching
    subtitles on never results in an empty language list.
    """
    seen = []
    for code in re.split(r'[,;\s]+', str(text or '')):
        if code and code not in seen:
            seen.append(code)
    if not seen:
        return parse_subtitle_langs(DEFAULT_SUBTITLE_LANGS)
    return seen


def subtitle_options(settings) -> dict:
    if not settings.value('subtitles_enabled', False, type=bool):
        return {}
    langs = parse_subtitle_langs(settings.value('subtitle_langs', DEFAULT_SUBTITLE_LANGS))
    return {'writesubtitles': True, 'subtitleslangs': langs}
