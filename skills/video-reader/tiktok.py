"""Read public TikTok page data, without executing scripts or using account cookies."""
from http.cookiejar import CookieJar
import json
import re
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPCookieProcessor, HTTPRedirectHandler, Request


class Restricted(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def check(url):
    p = urlsplit(url)
    if p.scheme != 'https' or p.port or p.username or not any(p.hostname == h or (p.hostname or '').endswith('.'+h) for h in ('tiktok.com','tiktokcdn.com','tiktokcdn-eu.com','tiktokcdn-us.com','tiktokv.com')):
        raise ValueError('unsupported media host')


class Session:
    """One public post, one ephemeral cookie jar. No browser or on-disk state."""
    def __init__(self):
        self.opener = build_opener(Restricted(), HTTPCookieProcessor(CookieJar()))
        self.referer = None

    def fetch(self, url, max_bytes, path=None):
        check(url)
        req = Request(url)
        if self.referer:
            req.add_header('Referer', self.referer)
        return _fetch(self.opener, req, max_bytes, path)


def _fetch(opener, req, max_bytes, path):
    try:
        with opener.open(req,timeout=15) as response:
            if path is None:
                data = response.read(max_bytes+1)
                if len(data)>max_bytes:
                    raise ValueError('response too large')
                return data
            with path.open('wb') as f:
                while chunk := response.read(256*1024):
                    if f.tell()+len(chunk)>max_bytes:
                        raise ValueError('media too large')
                    f.write(chunk)
    except HTTPError as e:
        raise ValueError(f'TikTok HTTP {e.code}') from None
    except OSError:
        raise ValueError('TikTok network error') from None


def public(url, session):
    # The public /photo/ shell lacks slide data. The same post ID has a media page.
    url = re.sub(r'(/@[^/?]+/)photo/(?=\d+)', r'\1video/', url, count=1)
    page = session.fetch(url,8_000_000).decode(errors='replace')
    session.referer = url.split('?',1)[0].split('#',1)[0]
    script = re.search(r'<script[^>]+id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>',page,re.S)
    if not script:
        return None
    detail = json.loads(script[1]).get('__DEFAULT_SCOPE__',{}).get('webapp.video-detail')
    if not detail:
        return None
    item = detail.get('itemInfo',{}).get('itemStruct') or {}
    if detail.get('statusCode') or not item or item.get('privateItem'):
        raise ValueError('TikTok: video unavailable')
    wanted = re.search(r'/video/(\d+)',urlsplit(url).path)
    if wanted and wanted[1] != str(item.get('id')):
        raise ValueError('unexpected video id')
    video = item.get('video') or {}
    info = dict(title=item.get('desc'),id=item.get('id'),uploader=(item.get('author') or {}).get('uniqueId'),duration=video.get('duration'),extractor_key='TikTok')
    info['slides'] = (item.get('imagePost') or {}).get('images') or []
    return info,video
