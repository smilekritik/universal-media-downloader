"""Coub provides a short video track and an independent, often longer soundtrack."""
import json
import math
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

from . import paths

MODES = ('once', 'loop', 'both')


def is_coub(url):
    try:
        link = urlsplit(url)
        return bool(link.scheme in ('http', 'https') and link.hostname in ('www.coub.com', 'coub.com')
                    and re.fullmatch(r'/(?:view|embed|coubs)/[a-zA-Z0-9]+/?', link.path))
    except ValueError:
        return False


def track_lengths(path, ffmpeg):
    probe = Path(ffmpeg).with_name('ffprobe.exe')
    result = subprocess.run(
        [str(probe) if probe.exists() else 'ffprobe', '-v', 'error', '-show_entries',
         'stream=codec_type,duration:stream_tags=DURATION', '-of', 'json', str(path)],
        capture_output=True, check=True, timeout=15, **paths.subprocess_kwargs())
    lengths = {}
    for stream in json.loads(result.stdout)['streams']:
        kind = stream['codec_type']
        if kind in lengths or kind not in ('video', 'audio'):
            continue
        value = stream.get('duration') or stream.get('tags', {}).get('DURATION')
        if not value:
            continue
        seconds = 0.0
        for field in value.split(':'):
            seconds = 60 * seconds + float(field)
        if math.isfinite(seconds) and seconds > 0:
            lengths[kind] = seconds
    return lengths


def render_versions(source, folder, mode, ffmpeg, run):
    """Make both outputs from one download in its private staging directory."""
    source = Path(source)
    lengths = track_lengths(source, ffmpeg)
    video, audio = lengths.get('video'), lengths.get('audio')
    if not video or not audio:
        raise ValueError('Missing Coub track duration')
    cmd = [ffmpeg, '-nostdin', '-v', 'error', '-y']
    versions = []
    longer = audio > video + .05
    if mode != 'loop' or not longer:
        single = source.with_name('once' + source.suffix)
        run(cmd + ['-i', str(source), '-map', '0:v:0', '-map', '0:a:0',
                   '-c', 'copy', '-t', str(video), str(single)], video)
        versions.append(('1x', single))
    if mode in ('loop', 'both') and longer:
        # Looping the merged input would repeat the longer container timeline,
        # leaving the picture frozen after its first pass. Isolate video first.
        picture = source.with_name('picture' + source.suffix)
        run(cmd + ['-i', str(source), '-map', '0:v:0', '-c', 'copy', str(picture)], video)
        loop = source.with_name('loop' + source.suffix)
        repeats = math.ceil(audio / video)
        run(cmd + ['-stream_loop', str(repeats), '-i', str(picture), '-i', str(source),
                   '-map', '0:v:0', '-map', '1:a:0', '-c', 'copy', '-t', str(audio), str(loop)], audio)
        versions.append(('loop', loop))
    outputs = {}
    for label, item in versions:
        if not item.is_file() or not item.stat().st_size:
            raise OSError('Missing Coub output')
        name = f'{source.stem} [{label}]'
        for number in range(1, 10001):
            suffix = '' if number == 1 else f' ({number})'
            target = Path(folder) / (name + suffix + item.suffix)
            if target.exists():
                continue
            try:
                # The staging directory lives on the destination volume.
                if os.name == 'nt':
                    item.rename(target)
                else:
                    os.link(item, target)
            except FileExistsError:
                continue
            outputs[label] = str(target)
            break
        else:
            raise FileExistsError(name)
    return outputs
