"""Copy a single standalone EPUB into a private Discord forum; verify before removal."""
import hashlib
import http.client
import json
import re
import secrets
import sys
from urllib.parse import urlsplit


def require(ok, reason):
    if not ok:
        sys.exit(reason)


def download(file, max_mib=10):
    url = urlsplit(file['url'])
    require(url.scheme == 'https' and url.netloc == 'cdn.discordapp.com' and url.path.startswith('/attachments/'), 'Nieznany CDN.')
    require(0 < file['size'] <= max_mib * 1024**2, f'Plik poza limitem {max_mib} MiB.')
    conn = http.client.HTTPSConnection('cdn.discordapp.com', timeout=30)
    try:
        conn.request('GET', url.path + '?' + url.query)
        response = conn.getresponse()
        require(response.status == 200, 'Nie udało się pobrać pliku.')
        data = response.read(file['size'] + 1)
        require(len(data) == file['size'], 'Niezgodny rozmiar.')
        return data
    finally:
        conn.close()


def upload(payload, name, data):
    boundary = secrets.token_hex(24)
    start = (f'--{boundary}\r\nContent-Disposition: form-data; name="payload_json"\r\n'
             f'Content-Type: application/json\r\n\r\n{json.dumps(payload)}\r\n'
             f'--{boundary}\r\nContent-Disposition: form-data; name="files[0]"; filename="{name}"\r\n'
             'Content-Type: application/epub+zip\r\n\r\n').encode()
    return 'multipart/form-data; boundary=' + boundary, start + data + f'\r\n--{boundary}--\r\n'.encode()


def stash(api, base, channels, a, confirmation):
    ids = [a.source, a.message_id, *(a.verify or [])]
    require(all(re.fullmatch('[0-9]{17,20}', i) for i in ids), 'Wymagane ID.')
    require(not a.remove_original or a.verify, 'Wymagana kopia.')
    guild = api(base)
    require(all(not (int(r['permissions']) & (8 | 1024)) or (r['managed'] and r.get('tags', {}).get('bot_id') == api('/users/@me')['id']) for r in guild['roles']), 'Niesprawdzone role z dostępem.')
    by_id = {c['id']: c for c in channels}
    source = by_id[a.source]
    parent = by_id[source['parent_id']]
    forums = [c for c in channels if c['name'] == 'stash']
    require(source['type'] == 0 and parent['type'] == 4 and len(forums) <= 1, 'Nieprawidłowa struktura.')
    forum = forums[0] if forums else None
    require(not forum or (forum['type'] == 15 and forum['parent_id'] == parent['id']), 'Konflikt stash.')
    require(not any(c['permission_overwrites'] for c in [source, parent, *forums]), 'Sprawdź prywatność.')
    origin = f'/channels/{a.source}/messages/{a.message_id}'
    msg = api(origin)
    def attachment(m):
        require(len(m['attachments']) == 1 and not m.get('content') and not m.get('embeds') and not m.get('sticker_items'), 'Wymagany sam plik.')
        return m['attachments'][0]
    f = attachment(msg)
    name = f['filename']
    require(msg['author']['id'] == guild['owner_id'] and not msg.get('pinned') and not msg.get('reactions') and not msg.get('thread') and msg['type'] == 0, 'Nie przenoszę wpisu z dodatkami ani od innego autora.')
    require(name.lower().endswith('.epub') and not re.search(r'[\x00-\x1f"/\\]', name) and not f.get('description'), 'Obsługiwany tylko prosty EPUB.')
    data = download(f)
    plan = dict(source=a.source, message=a.message_id, parent=parent['id'], forum='stash', thread='Books',
                file_id=f['id'], size=len(data), sha256=hashlib.sha256(data).hexdigest())
    if not a.verify:
        require(not forum, 'Forum już istnieje. Nie tworzę duplikatu.')
        preview = confirmation(a, 'archive', plan)
        if preview:
            return preview
        forum = api(base + '/channels', 'POST', dict(name='stash', type=15, parent_id=parent['id']))
        require(forum['type'] == 15 and not forum['permission_overwrites'], 'Sprawdź forum.')
        payload = dict(name='Books', message=dict(attachments=[{'id': 0, 'filename': name}], allowed_mentions={'parse': []}))
        created = api('/channels/' + forum['id'] + '/threads', 'POST', upload(payload, name, data))
        thread, copy = created['id'], created['message']['id']
        print('ID wątku i kopii:', thread, copy, file=sys.stderr, flush=True)
    else:
        thread, copy = a.verify
    require(forum, 'Brak forum.')
    dest = api('/channels/' + thread)
    require(dest.get('parent_id') == forum['id'] and dest.get('guild_id') == guild['id'] and dest['name'] == 'Books', 'Nieprawidłowy wątek.')
    copied = api(f'/channels/{thread}/messages/{copy}')
    other = attachment(copied)
    require(copied['author']['id'] == api('/users/@me')['id'] and other['filename'] == name and other['id'] != f['id'] and download(other) == data, 'Kopia niezgodna.')
    plan.update(thread_id=thread, copy_id=copy, verified=True)
    if not a.remove_original:
        return plan
    preview = confirmation(a, 'delete_original', plan)
    if preview:
        return preview
    latest = api(origin)
    require(attachment(latest)['id'] == f['id'] and not latest.get('pinned') and not latest.get('thread') and not latest.get('reactions') and latest.get('edited_timestamp') == msg.get('edited_timestamp'), 'Oryginał zmieniony.')
    api(origin, 'DELETE')
    return {'deleted': a.message_id, 'verified_copy': copy}
