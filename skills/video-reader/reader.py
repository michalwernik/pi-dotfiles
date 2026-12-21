#!/usr/bin/env python3
"""One public video or local file -> timed text and inspectable frames. No LLM calls."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tiktok
import subprocess as sp
import tempfile
import video_cache as cache
from html import unescape
from urllib.parse import urlsplit

HOME = Path.home()
TOOLS = HOME / '.local/share/pi-video-reader'
CACHE = HOME / '.cache/pi-video'
YTD = ['yt-dlp', '--ignore-config', '--no-cache-dir', '--no-playlist', '--socket-timeout', '12', '--retries', '1', '--extractor-retries', '1', '--no-progress', '--js-runtimes', 'node']
FF = ['ffmpeg', '-nostdin', '-loglevel', 'error', '-y']


def run(cmd, timeout=100, raw=False):
    try:
        p = sp.run(cmd, stdout=sp.PIPE, stderr=sp.PIPE, timeout=timeout, stdin=sp.DEVNULL)
    except sp.TimeoutExpired:
        raise ValueError(f'{cmd[0]}: timeout') from None
    if p.returncode:
        msg = p.stderr.decode(errors='replace')
        for pattern, reason in [('429|rate.limit', 'rate limited'), ('login|sign in|cookies', 'login or access restriction'), ('403|forbidden', 'access denied')]:
            if re.search(pattern, msg, re.I):
                raise ValueError(f'{cmd[0]}: {reason}')
        raise ValueError(f'{cmd[0]}: ' + re.sub(r'https?://\S+', '[url]', msg.strip().split('\n')[-1])[:220])
    return p.stdout if raw else p.stdout.decode(errors='replace')


def seconds(text):
    t = 0
    for part in str(text).replace(',', '.').split(':'):
        t = 60 * t + float(part)
    if not 0 <= t < 1e7:
        raise ValueError('invalid timestamp')
    return round(t, 3)


def clock(t):
    return f'{int(t)//3600:02}:{int(t)//60%60:02}:{t%60:06.3f}'


def parse_sub(path):
    data = path.read_text(encoding='utf-8-sig', errors='replace')
    rows = []
    if path.suffix == '.json3':
        for e in json.loads(data)['events']:
            text = ''.join(seg.get('utf8', '') for seg in e.get('segs', []))
            t = e.get('tStartMs', 0)
            rows.append((t / 1000, (t + e.get('dDurationMs', 0)) / 1000, text))
    else:
        prev, end = [], -1
        for block in re.split(r'\n\s*\n', data):
            m = re.search(r'(?m)^([\d:.,]+)\s+-->\s+([\d:.,]+).*\n', block)
            if not m:
                continue
            a, b = map(seconds, m.groups())
            lines = unescape(re.sub('<[^>]+>', '', block[m.end():])).strip().splitlines()
            skip = 0
            if path.suffix == '.vtt' and a <= end + .05:
                for n in range(min(len(lines), len(prev)), 0, -1):
                    if prev[-n:] == lines[:n]:
                        skip = n
                        break
            prev, end = lines, b
            rows.append((a, b, ' '.join(lines[skip:])))
    return [(a,b,' '.join(s.split())) for a,b,s in rows if s.strip() and b >= a]


def track(info, lang):
    manual = info.get('subtitles') or {}
    auto = info.get('automatic_captions') or {}
    originals = [k for k in auto if k.endswith('-orig')]
    target = lang or info.get('language') or (originals[0][:-5] if len(originals)==1 else None)
    if not target and len(originals)>1:
        return None  # ambiguous dubs: prefer audio detection to an arbitrary transcript
    orig = (target or '').split('-')[0] + '-orig'
    for kind, table in [('manual', manual), ('auto', auto)]:
        for key in sorted(table, key=lambda k: (k != orig, k != target)):
            if key == 'live_chat' or not re.fullmatch(r'[\w.-]+', key):
                continue
            if target and key.lower().split('-')[0] != target.lower().split('-')[0]:
                continue
            if any('tlang=' in (f.get('url') or '') for f in table[key]):
                continue
            return kind, key
    return None


def probe(path):
    obj = json.loads(run(['ffprobe','-v','error','-protocol_whitelist','file,pipe','-show_entries','format=duration:stream=codec_type,duration','-of','json',path]))
    streams = {s['codec_type']: float(s.get('duration') or 0) for s in obj['streams']}
    return float(obj['format'].get('duration') or max(streams.values(), default=0)), streams


def whisper(path, work, lang):
    model = TOOLS/'ggml-small.bin'
    cli = TOOLS/'whisper/bin/whisper-cli'
    vad = TOOLS/'silero.bin'
    if not all(p.is_file() for p in (cli,model,vad)):
        raise ValueError('local whisper.cpp, Whisper small or Silero VAD missing; check setup.sh')
    wav = work/'speech.wav'
    run(FF+['-protocol_whitelist','file,pipe','-i',path,'-vn','-ac','1','-ar','16000','-c:a','pcm_s16le',wav], 300)
    run([cli,'-m',model,'-f',wav,'-l',lang or 'auto','-t','4','-ng','-oj','-of',work/'speech',
         '--vad','--vad-model',vad,'--vad-min-silence-duration-ms','650','--vad-speech-pad-ms','400'], 3600)
    doc = json.loads((work/'speech.json').read_text())
    rows = [(x['offsets']['from']/1000,x['offsets']['to']/1000,x['text'].strip()) for x in doc['transcription'] if x['text'].strip()]
    return rows, doc['result']['language'] if rows else None


def picks(path, duration, count):
    # Sample the full timeline, reserve half the budget for scene or overlay changes.
    step = max(.5, duration/600)
    size = 64*48
    raw = run(FF+['-protocol_whitelist','file,pipe','-i',path,'-an','-vf',f'fps=1/{step},scale=64:48,format=gray','-f','rawvideo','-'], 240, True)
    scores = []
    for i in range(size,len(raw),size):
        delta = sum(abs(a-b) for a,b in zip(raw[i-size:i],raw[i:i+size]))/size
        scores.append((delta, (i//size+.5)*step))
    n = max(1,(count+1)//2)
    times = {(i+.5)*duration/n for i in range(n)}
    for delta,t in sorted(scores,reverse=True):
        if len(times) >= count or delta < 1.5:
            break
        if t < duration and min(abs(t-x) for x in times) >= min(1,duration/count/2):
            times.add(t)
    return sorted(times)


def images(path, times, out):
    frames = []
    for t in times:
        name = f'{t:.3f}.jpg'
        run(FF+['-protocol_whitelist','file,pipe','-ss',str(t),'-i',path,'-frames:v','1','-vf','scale=min(1440\\,iw):-2','-q:v','2',out/name])
        if (out/name).is_file():
            frames.append((t,name))
    return frames


def remote(url):
    u = urlsplit(url)
    if not u.scheme:
        return False
    hosts = ('youtube.com','youtu.be','tiktok.com','instagram.com','vimeo.com','x.com','twitter.com','reddit.com','redd.it','facebook.com','fb.watch','twitch.tv','dailymotion.com')
    if u.scheme != 'https' or u.username or u.port or not any(u.hostname == h or (u.hostname or '').endswith('.'+h) for h in hosts):
        raise ValueError('expected a public HTTPS video link on a supported platform or a local file')
    return True


def ocr_text(tsv, threshold=60):
    # Tesseract TSV level 5 is a word. Avoid stitching words across omissions.
    words = []
    gap = False
    for line in tsv.splitlines():
        fields = line.split('\t',11)
        if len(fields) != 12 or fields[0] != '5':
            continue
        word = fields[11].strip()
        try:
            keep = float(fields[10]) >= threshold and any(c.isalnum() for c in word)
        except ValueError:
            keep = False
        if not keep:
            gap = bool(words)
            continue
        if gap:
            words.append('…')
            gap = False
        words.append(word)
    return ' '.join(words)


def screen_text(out, frames, lang, slides=False):
    langs = {'ru':'rus+eng','pl':'pol+eng','en':'eng','de':'deu+eng','es':'spa+eng','fr':'fra+eng'}
    code = (lang or '').split('-')[0]
    lang = langs.get({'pol':'pl','rus':'ru','eng':'en'}.get(code,code), 'eng+pol')
    events, last = [], ''
    for t, name in frames:
        text = ocr_text(run([TOOLS/'ocr/bin/tesseract',out/name,'stdout','-l',lang,'--psm','11','tsv'],30))
        if text and text != last:
            label = f'SLIDE {t}' if slides else clock(t)
            events.append((t,f'[{label}] OCR? {text[:1500]}'))
        last = text
    return events


def carousel(info, args, work, out, session):
    slides = info.pop('slides')
    frames, warnings = [], []
    if args.at or args.speech:
        raise ValueError('photo post: no video timestamps or speech track')
    if len(slides)>35:
        warnings.append('Only first 35 slides requested')
    for i,slide in enumerate(slides[:35],1):
        name = f'slide-{i:02}.jpg'
        try:
            url = slide['imageURL']['urlList'][0]
            session.fetch(url,15_000_000,work/'image')
            run(FF+['-protocol_whitelist','file,pipe','-i',work/'image','-frames:v','1','-q:v','2',out/name])
            frames.append((i,name))
        except (ValueError,KeyError,IndexError,OSError) as exc:
            warnings.append(f'Slide {i}: {exc}')
            if 'HTTP 429' in str(exc) or 'HTTP 403' in str(exc):
                break
    if not frames:
        raise ValueError('; '.join(warnings) or 'No slides available')
    events = [(i,f'[SLIDE {i}] FRAME {name}') for i,name in frames]
    if not args.no_ocr:
        try:
            events.extend(screen_text(out,frames,args.lang,slides=True))
        except (ValueError,OSError) as e:
            warnings.append(f'OCR unavailable: {e}')
    (out/'timeline.txt').write_text('\n'.join(s for _,s in sorted(events))+'\n')
    (out/'metadata.json').write_text(json.dumps(info,ensure_ascii=False,indent=2))
    return dict(id=info['id'],title=info['title'],author=info['uploader'],source='tiktok-photos',slides=len(slides),frames=[name for _,name in frames],warnings=warnings)


def read(src, args, work, out):
    warnings, rows, frames = [], [], []
    method = language = None
    online = remote(src)
    media = None
    streams = {}
    tt = None
    if online and ('.'+urlsplit(src).hostname).endswith('.tiktok.com'):
        session = tiktok.Session()
        tt = tiktok.public(src, session)
    if tt:
        info,video = tt
        if info.get('slides'):
            return carousel(info,args,work,out,session)
        duration = float(info.get('duration') or 0)
        for sub in video.get('subtitleInfos') or []:
            key = sub.get('LanguageCodeName') or ''
            iso = {'eng':'en','pol':'pl','rus':'ru','deu':'de','fra':'fr','spa':'es'}.get(key.split('-')[0],key.split('-')[0])
            if args.speech or not sub.get('Url') or (args.lang and iso != args.lang):
                continue
            try:
                path = work/'caps.vtt'
                path.write_bytes(session.fetch(sub['Url'],4_000_000))
                rows = parse_sub(path)
                if rows:
                    method,language = 'tiktok-captions',key
                    break
            except ValueError as e:
                warnings.append(str(e))
    elif online:
        data = run(YTD+['--skip-download','--dump-single-json','--playlist-end','1','--',src])
        info = json.loads(data)
        if info.get('_type') in ('playlist','multi_video') or info.get('is_live'):
            raise ValueError('expected a single finished video; for playlists use --list')
        duration = float(info.get('duration') or 0)
        meta = work/'info.json'
        meta.write_text(data)
        load = YTD+['--load-info-json',meta]
        choice = track(info,args.lang)
        if choice and not args.speech:
            kind,key = choice
            try:
                run(load+['--skip-download','--write-subs' if kind=='manual' else '--write-auto-subs','--sub-langs',re.escape(key),'--sub-format','json3/vtt/srt','-o',work/'caps.%(ext)s'])
                for file in work.glob('caps.*'):
                    if file.suffix in ('.json3','.vtt','.srt'):
                        rows = parse_sub(file)
                        if rows:
                            method,language = kind,key
                            break
            except (ValueError, KeyError) as e:
                warnings.append(str(e))
    else:
        media = Path(src).expanduser().resolve(strict=True)
        if not media.is_file() or media.suffix.lower() not in ('.mov','.webm','.mp4','.m4v','.mkv','.avi','.wav','.mp3','.m4a','.opus','.ogg','.flac'):
            raise ValueError('expected a local video or audio file')
        duration,streams = probe(media)
        info = {'title':media.name}
    mode = args.frames
    if mode == 'auto':
        mode = 'overview' if duration <= 180 or info.get('extractor_key') in ('TikTok','Instagram') else 'none'
    if online and (not rows or mode != 'none' or args.at):
        fmt = 'ba/b/bv' if mode=='none' and not args.at else 'b[height<=1080]/bv[height<=1080]+ba/b/bv/ba'
        try:
            if tt:
                session.fetch(video.get('playAddr') or '',700_000_000,work/'media.mp4')
            else:
                run(load+['--max-filesize','700M','-f',fmt,'-o',work/'media.%(ext)s'], 420)
            media = next((p for p in work.glob('media.*') if p.suffix not in ('.part','.ytdl')),None)
            if not media:
                raise ValueError('media unavailable or too large')
            actual,streams = probe(media)
            if duration and actual < .9*duration:
                warnings.append('Downloaded track shorter than expected; partial coverage')
            duration = actual or duration
        except ValueError as e:
            warnings.append(str(e))
    if media and not rows:
        if 'audio' in streams:
            if 0 < streams['audio'] < duration*.9:
                warnings.append('Audio shorter than video; do not assume complete speech')
            try:
                rows,language = whisper(media,work,args.lang)
                if rows:
                    method = 'whisper.cpp-small'
                else:
                    warnings.append('No speech recognized')
            except ValueError as e:
                warnings.append(str(e))
        else:
            warnings.append('No audio stream in selected file')
    if media and 'video' in streams and duration and (mode=='overview' or args.at or (not rows and args.frames=='auto')):
        try:
            times = args.at or picks(media,duration,args.count)
            if any(t >= duration for t in times):
                raise ValueError('timestamp outside video')
            frames = images(media,times,out)
            if len(frames) < len(times):
                warnings.append('Some requested frames missing')
        except ValueError as e:
            warnings.append(str(e))
    if not frames and (mode=='overview' or args.at) and not warnings:
        warnings.append('No video frames available')
    if not rows and not frames:
        raise ValueError('; '.join(warnings) or 'No transcript or frames available')
    events = [(a,f'[{clock(a)}–{clock(b)}] {s}') for a,b,s in rows]
    events.extend((t,f'[{clock(t)}] FRAME {name}') for t,name in frames)
    if frames and not args.no_ocr:
        try:
            events.extend(screen_text(out,frames,args.lang or language))
        except (ValueError,OSError) as e:
            warnings.append(f'OCR unavailable: {e}')
    (out/'timeline.txt').write_text('\n'.join(s for _,s in sorted(events))+'\n')
    if rows and duration and duration-rows[-1][1] > max(10,duration*.1):
        warnings.append('Transcript ends early; check for silence or missing captions')
    metadata = {k: info.get(k) for k in ('title','uploader','id','description','chapters','upload_date')}
    (out/'metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2))
    return dict(title=info.get('title'),author=info.get('uploader'),id=info.get('id'),duration=duration,source=method,language=language,segments=len(rows),last_text=rows[-1][1] if rows else None,frames=[name for _,name in frames],warnings=warnings)


def process(src,args):
    online = remote(src)
    if args.list:
        if not online:
            raise ValueError('expected channel or playlist URL')
        lines = run(YTD+['--yes-playlist','--flat-playlist','--playlist-end',str(args.list),'--dump-json','--',src])
        return {'catalog_only':[{k:item.get(k) for k in ('id','title','duration','webpage_url')} for item in map(json.loads,lines.splitlines())]}
    if online:
        identity = cache.identity(src)
    else:
        path = Path(src).expanduser().resolve(strict=True)
        stat = path.stat()
        identity = (str(path),stat.st_mtime_ns,stat.st_size)
    key = repr((cache.MARK,identity,args.frames,args.count,args.at,args.speech,args.lang,args.no_ocr))
    out = CACHE/hashlib.sha256(key.encode()).hexdigest()[:24]
    out.mkdir(mode=0o700,parents=True,exist_ok=True)
    with cache.locked(out):
        marker = out/cache.MARK
        if not any(out.iterdir()):
            marker.touch(exist_ok=False)
        files = cache.managed(out)
        if files is None:
            raise ValueError('Unexpected files in cache directory; refusing to overwrite')
        marker.touch()
        result = None if args.refresh else cache.cached(out)
        hit = result is not None
        if not hit:
            for file in files:
                file.unlink()
            with tempfile.TemporaryDirectory() as tmp:
                result = read(src,args,Path(tmp),out)
            (out/'result.json').write_text(json.dumps(result,ensure_ascii=False))
            marker.touch()
        return dict(result,cached=hit,timeline=str(out/'timeline.txt'))


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('sources',nargs='+')
    p.add_argument('--lang',help='ISO code, otherwise original language')
    p.add_argument('--speech',action='store_true',help='transcribe even when subtitles exist')
    p.add_argument('--frames',choices=['auto','none','overview'],default='auto')
    p.add_argument('--count',type=int,default=10)
    p.add_argument('--at',type=lambda x:[seconds(t) for t in x.split(',')])
    p.add_argument('--list',type=int,metavar='N')
    p.add_argument('--refresh',action='store_true')
    p.add_argument('--no-ocr',action='store_true')
    args = p.parse_args()
    if not 1<=args.count<=30 or len(args.at or [])>30 or (args.list is not None and not 1<=args.list<=200):
        p.error('1–30 frames, 1–200 catalog items')
    if args.lang and not re.fullmatch('[a-z]{2,3}',args.lang):
        p.error('invalid language')
    if not args.list:
        cache.prune(CACHE)
    failed = False
    for i,src in enumerate(args.sources,1):
        try:
            result = process(src,args)
        except (ValueError,OSError,KeyError,TypeError,AttributeError,IndexError) as e:
            result = {'error':str(e)}
            failed = True
        print(json.dumps(dict(result,item=i),ensure_ascii=False),flush=True)
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())
