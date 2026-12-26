"""Per-link choices shared by the toolbar, queue cards and workers."""
import re
from urllib.parse import parse_qs, urlsplit

AUDIO = ('original', 'mp3-192', 'mp3-320', 'mp3-128')
HEIGHTS = ('2160', '1440', '1080', '720', '480', '360', '240', '144')
VIDEO = ('best', *HEIGHTS, 'silent', 'auto')


def youtube_id(url):
    """Only bypass playlist discovery for unambiguous single-video links."""
    try:
        parts = urlsplit(url)
        query = parse_qs(parts.query)
        host = parts.hostname
    except ValueError:
        return None
    if parts.scheme not in ('http', 'https') or 'list' in query:
        return None
    path = parts.path.strip('/').split('/')
    if host in ('youtu.be', 'www.youtu.be') and len(path) == 1:
        value = path[0]
    elif host in ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com',
                  'www.youtube-nocookie.com'):
        if path == ['watch']:
            value = query.get('v', [''])[0]
        elif len(path) == 2 and path[0] in ('shorts', 'live', 'embed'):
            value = path[1]
        else:
            return None
    else:
        return None
    return value if re.fullmatch(r'[a-zA-Z0-9_-]{11}', value) else None


def thumbnail_candidates(task):
    urls = list(task.thumbnail_urls)
    video_id = youtube_id(task.url)
    if video_id:
        sizes = ('maxresdefault', 'sddefault', 'hqdefault', 'mqdefault', 'default')
        urls = [f'https://i.ytimg.com/vi/{video_id}/{size}.jpg' for size in sizes]
    return urls


def choice_label(choice, translator):
    if choice.isdigit():
        return f'≤ {choice}p'
    if choice.startswith('mp3-'):
        return f"MP3 · {choice.split('-')[1]} {translator.translate('rate_unit')}"
    key = {'auto': 'site_default', 'best': 'video_best_quality', 'original': 'original_audio',
           'silent': 'video_only', 'thumbnail': 'mode_thumbnail'}[choice]
    return translator.translate(key)


def format_selector(choice, default):
    if choice.isdigit():
        return f'bestvideo[height<={choice}]+bestaudio/best[height<={choice}]'
    if choice in AUDIO:
        return 'bestaudio/best'
    if choice == 'best':
        return 'bestvideo+bestaudio/best'
    if choice == 'silent':
        return 'video_only_stripped'
    return default
