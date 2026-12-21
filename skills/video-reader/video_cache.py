"""Private cache for video-reader. Never purge unmarked legacy entries."""
from contextlib import contextmanager
import fcntl
import json
import os
import re
import time
from urllib.parse import parse_qs, urlsplit

TTL = 86400
LIMIT = 256 * 1024**2
MARK = '.pi-video-v5'
FILES = re.compile(r'(?:timeline\.txt|metadata\.json|result\.json|(?:slide-\d{2}|\d+\.\d{3})\.jpg)')


def identity(url):
    """Normalize individual public posts only, not the URL used for fetching."""
    u = urlsplit(url)
    host = (u.hostname or '').removeprefix('www.').removeprefix('m.')
    path = u.path.rstrip('/')
    if host in ('youtu.be','youtube.com'):
        vid = ''
        if host == 'youtu.be':
            vid = path[1:]
        elif path == '/watch':
            vid = parse_qs(u.query).get('v',[''])[0]
        elif re.fullmatch(r'/(?:shorts|embed|live)/[^/]+',path):
            vid = path.split('/')[-1]
        if re.fullmatch(r'[\w-]{11}',vid,re.ASCII):
            return 'youtube:'+vid
    if host == 'tiktok.com' and re.fullmatch(r'/@[^/]+/(?:video|photo)/\d+',path):
        return 'tiktok:'+path.split('/')[-1]
    if host == 'instagram.com' and re.fullmatch(r'/(?:reels?|p|tv)/[\w-]+',path) and 'img_index' not in parse_qs(u.query):
        return 'instagram:'+path.split('/')[-1]
    return url


@contextmanager
def locked(directory, nonblocking=False):
    fd = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0))
        yield
    finally:
        os.close(fd)


def managed(directory):
    marker = directory/MARK
    if directory.is_symlink() or marker.is_symlink() or not marker.is_file():
        return None
    files = [p for p in directory.iterdir() if p != marker]
    if any(p.is_symlink() or not p.is_file() or not FILES.fullmatch(p.name) for p in files):
        return None
    return files


def prune(root, limit=LIMIT):
    if not root.is_dir() or root.is_symlink():
        return
    now = time.time()
    entries = []
    total = 0
    for directory in root.iterdir():
        if not re.fullmatch('[a-f0-9]{24}',directory.name):
            continue
        try:
            files = managed(directory)
            if files is None:
                continue
            size = sum(p.stat().st_size for p in files)
            stamp = (directory/MARK).stat().st_mtime
            entries.append((stamp,directory,size))
            total += size
        except OSError:
            continue
    for stamp,directory,size in sorted(entries):
        # Allow Pi time to open a recently returned timeline, even above budget.
        if now-stamp < 600 or (now-stamp < TTL and total <= limit):
            break
        try:
            with locked(directory,nonblocking=True):
                files = managed(directory)
                marker = directory/MARK
                if files is None or marker.stat().st_mtime != stamp:
                    continue
                for p in files:
                    p.unlink()
                marker.unlink()
                directory.rmdir()
                total -= size
        except OSError:
            continue


def cached(directory):
    receipt = directory/'result.json'
    try:
        if time.time()-receipt.stat().st_mtime >= TTL:
            return None
        result = json.loads(receipt.read_text())
        if not isinstance(result['frames'],list):
            return None
        for name in ['timeline.txt','metadata.json',*result['frames']]:
            if not FILES.fullmatch(name) or not (directory/name).is_file():
                return None
        return result
    except (OSError,ValueError,TypeError,KeyError):
        return None
