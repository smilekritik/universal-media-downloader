"""Selection identity and short-lived per-site reliability of embedded players."""
import json
import re
import time
from urllib.parse import parse_qs, urlsplit

# These names describe adapters, not a list of allowed domains for manual playback.
PROVIDERS = ('Turbo', 'Main', 'Kodik', 'Alloha', 'Yummy', 'CVH', 'Collaps', 'GetClit', 'TurkPlayer')
EVENTS = {'complete', 'verified', 'denied', 'missing', 'network', 'playback', 'quality', 'unavailable'}
SITE_LABELS = {'catalog': 'Yummy Anime', 'tv': 'YummyAnime.tv', 'kino': 'KinoSave'}
KEY = 'player_results_v1'
LIFETIME = 14 * 86400


def site_key(url):
    try:
        parts = urlsplit(url)
        host = (parts.hostname or '').lower().removeprefix('www.')
    except ValueError:
        return ''
    if parts.scheme not in ('http', 'https') or not host:
        return ''
    if host in ('old.yummyani.me', 'yummyani.me') and parts.path.startswith('/catalog/item/'):
        return 'catalog'
    if host == 'yummyanime.tv' and parts.path.endswith('.html'):
        return 'tv'
    if parts.path.startswith(('/film/', '/series/')) and (
            (host.endswith('.sbs') and parts.path.split('/')[2].isdigit())
            or 'kinopoisk.one' in parse_qs(parts.query).get('_from', [])):
        return 'kino'
    return ''


def failure_reason(message):
    """Retry only source errors, never local writes, account problems, DRM or TLS."""
    text = str(message).lower()
    if any(s in text for s in (
            'certificate', 'cert_verify', 'ssl:', 'tls', 'drm', 'encrypted', 'login required',
            'sign in', 'log in', 'logged-in', 'authentication', 'members-only', 'cookies',
            'private video', 'permission denied', 'access is denied', 'read-only file', 'winerror 112',
            'disk full', 'no space left', 'unable to open for writing', 'winerror 5',
            'postprocessing:', 'postprocessing error', 'ffmpeg exited', 'cancelled')):
        return ''
    if re.search(r'\b(401|403)\b', text) or 'forbidden' in text:
        return 'denied'
    if re.search(r'\b(404|410)\b', text) or 'fragment not found' in text:
        return 'missing'
    if 'requested format is not available' in text or 'no video formats' in text:
        return 'quality'
    if re.search(r'\b(429|50[0234])\b', text) or any(s in text for s in (
            'timed out', 'timeout', 'connection reset', 'connection refused', 'failed to resolve',
            'unable to download', 'fragment', 'playlist has no entries', 'unsupported url',
            'invalid m3u8', 'downloaded file is empty')):
        return 'network'
    return ''


def read_results(settings, now=None):
    now = time.time() if now is None else now
    try:
        rows = json.loads(settings.value(KEY, '[]', type=str))
    except (TypeError, ValueError):
        return []
    if not isinstance(rows, list):
        return []
    return [row for row in rows[-160:] if isinstance(row, list) and len(row) == 4
            and all(isinstance(s, str) for s in row[:3])
            and row[0] in SITE_LABELS and row[1] in PROVIDERS and row[2] in EVENTS
            and type(row[3]) is int and 0 <= now - row[3] < LIFETIME]


def remember_result(settings, url, player, result):
    site = site_key(url)
    if not site or player not in PROVIDERS or result not in EVENTS:
        return
    now = int(time.time())
    rows = read_results(settings, now)
    # A season failing on one CDN must not count as dozens of independent outages.
    if rows and rows[-1][:3] == [site, player, result] and now - rows[-1][3] < 60:
        return
    rows.append([site, player, result, now])
    settings.setValue(KEY, json.dumps(rows[-160:], separators=(',', ':')))


def ranked_results(rows, site, now=None):
    """Favor completed downloads over probes. Old failures decay, never ban a source."""
    now = time.time() if now is None else now
    weights = {'complete': 6, 'verified': 1, 'denied': -5, 'missing': -3,
               'network': -2, 'playback': -3, 'quality': 0, 'unavailable': 0}
    scores = dict.fromkeys(PROVIDERS, 0)
    latest = {}
    counts = dict.fromkeys(PROVIDERS, 0)
    for scope, name, event, stamp in reversed(rows):
        if site != scope:
            continue
        latest.setdefault(name, event)
        if not weights[event] or counts[name] >= 6:
            continue
        if event == 'verified' and counts[name]:
            continue
        scores[name] += weights[event] * .42 ** counts[name] * .5 ** ((now-stamp) / 86400)
        counts[name] += 1
    return sorted(PROVIDERS, key=lambda p: -scores[p]), latest


def routing_config(settings, url, tr):
    site = site_key(url)
    ranked, last = ranked_results(read_results(settings), site)
    enabled = settings.value('player_fallback', True, type=bool)
    return dict(autoFallback='1' if enabled else '0',
                playerOrder=','.join(ranked if enabled else PROVIDERS),
                playerNotes=json.dumps({name: tr('route_' + event) for name, event in last.items()}))


def identity(item):
    """No media addresses, page cookies or headers belong in the selection recipe."""
    provider = item.get('provider')
    kind = item.get('player_kind')
    number = item.get('episode')
    voice = item.get('voice')
    if (provider not in PROVIDERS or kind not in ('catalog', 'tv', 'kino')
            or not voice or not number or len(voice) > 160):
        return None
    return {'site': kind, 'season': item['season'], 'episode': number, 'voice': voice,
            'movie': bool(item.get('movie')), 'heightLimit': item['height_limit']}


def same_selection(expected, item):
    if not expected or identity(item) != expected:
        return False
    height = item.get('fixed_height') or 0
    return not (expected['heightLimit'] and height > expected['heightLimit'])


def can_switch(task, settings):
    state = task.player_identity
    return bool(state and task.player_remaining and not task.is_stop_requested()
                and task.choice == str(state['heightLimit'] or 'best')
                and not (task.format_override or task.has_clip or task.show_options)
                and settings.value('player_fallback', True, type=bool))
