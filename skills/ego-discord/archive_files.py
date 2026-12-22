import hashlib
import json
import re
import secrets
from stash import download, require


def multipart(title, names, files, caption=None):
    boundary = secrets.token_hex(24)
    payload = dict(name=title, message=dict(allowed_mentions={'parse': []},
                   attachments=[dict(id=i, filename=n) for i, n in enumerate(names)]))
    if caption:
        payload['message']['content'] = caption
    body = [(f'--{boundary}\r\nContent-Disposition: form-data; name="payload_json"\r\n'
             f'Content-Type: application/json\r\n\r\n{json.dumps(payload)}\r\n').encode()]
    for i, (name, data) in enumerate(zip(names, files)):
        mime = {'.png': 'image/png', '.jpg': 'image/jpeg', '.pdf': 'application/pdf'}[name[-4:]]
        body.extend([(f'--{boundary}\r\nContent-Disposition: form-data; name="files[{i}]"; filename="{name}"\r\n'
                      f'Content-Type: {mime}\r\n\r\n').encode(), data, b'\r\n'])
    body.append(f'--{boundary}--\r\n'.encode())
    return 'multipart/form-data; boundary=' + boundary, b''.join(body)


def archive(api, base, channels, a, confirmation):
    photos = a.cmd == 'photos'
    caption = getattr(a, 'caption', None)
    require(1 <= len(a.ids) <= 10 and len(set(a.ids)) == len(a.ids) and
            all(re.fullmatch('[0-9]{17,20}', i) for i in [a.source, *a.ids, *(a.verify or [])]), 'Sprawdź ID.')
    guild = api(base)
    bot = api('/users/@me')['id']
    require(all(not int(r['permissions']) & (8 | 1024) or (r['managed'] and r.get('tags', {}).get('bot_id') == bot)
                for r in guild['roles']), 'Niesprawdzone role.')
    by_id = {c['id']: c for c in channels}
    source = by_id[a.source]
    parent = by_id[source['parent_id']]
    forums = [c for c in channels if c['name'] == 'stash' and c['type'] == 15 and c.get('parent_id') == parent['id']]
    require(source['type'] == 0 and parent['name'] == 'origin' and len(forums) == 1 and
            not any(c['permission_overwrites'] for c in [source, parent, *forums]), 'Sprawdź prywatność.')
    forum = forums[0]['id']
    paths = [f'/channels/{a.source}/messages/{mid}' for mid in a.ids]

    def original(path):
        m = api(path)
        require(m['author']['id'] == guild['owner_id'] and len(m['attachments']) == 1 and m['type'] == 0 and
                not any(m.get(k) for k in ('content','embeds','sticker_items','reactions','pinned','thread','components','poll','message_snapshots')), 'Nie jest to sam załącznik właściciela.')
        f = m['attachments'][0]
        require(f['filename'].lower().endswith('.pdf') and not f.get('description'), 'Wymagany sam PDF.')
        return f

    def images():
        msg = api(paths[0])
        files = msg['attachments']
        require(msg['author']['id'] == guild['owner_id'] and 1 <= len(files) <= 10 and
                all(f['filename'].lower().endswith(('.jpg', '.jpeg', '.png')) and not f['filename'].startswith('SPOILER_') for f in files), 'Wymagane JPG lub PNG właściciela.')
        if a.remove_original:
            require(msg['type'] == 0 and not any(f.get('description') for f in files) and not any(msg.get(k) for k in ('content','embeds','sticker_items','reactions','pinned','thread','components','poll','message_snapshots')), 'Dodatkowa zawartość oryginału.')
        return files

    if photos:
        files = images()
        require(caption and len(caption) <= 2000, 'Sprawdź podpis.')
        a.names = [f'image-{i+1}' + ('.png' if f['filename'].lower().endswith('.png') else '.jpg') for i, f in enumerate(files)]
    else:
        files = [original(path) for path in paths]
    require(sum(f['size'] for f in files) <= 25 * 1024**2, 'Za duże pliki.')
    data = [download(f, 25) for f in files]
    headers = {'.jpg': b'\xff\xd8\xff', '.png': b'\x89PNG\r\n\x1a\n'}
    require(all(d.startswith(headers[a.names[i][-4:]] if photos else b'%PDF-') for i, d in enumerate(data)), 'Niezgodny nagłówek pliku.')
    if a.inspect:
        require(not a.apply and not a.remove_original and not a.inspect.is_symlink() and
                a.inspect.parent.as_posix() == '/dev/shm' and not a.inspect.stat().st_mode & 0o077, 'Użyj prywatnego katalogu w pamięci.')
        for i, content in enumerate(data):
            with (a.inspect / f'{i}.pdf').open('xb') as out:
                out.write(content)
        return {'files': len(data)}
    if not photos:
        require(a.names and len(set(a.names)) == len(a.names) == len(files) and all(re.fullmatch(r'[A-Za-z0-9_-]{1,100}\.pdf', n) for n in a.names), 'Sprawdź nazwy.')
    require(a.title and len(a.title) <= 100 and (not a.remove_original or a.verify), 'Sprawdź tytuł lub ID kopii.')
    plan = dict(source=a.source, originals=a.ids, forum=forum, title=a.title, names=a.names,
                attachments=[f['id'] for f in files], hashes=[hashlib.sha256(d).hexdigest() for d in data])
    if photos:
        plan['caption'] = caption
    if not a.verify:
        active = api(base + '/threads/active')['threads']
        for t in active:
            if t.get('parent_id') == forum and t['name'] == a.title:
                return {'existing_thread': t['id'], 'check_before_retry': True}
        preview = confirmation(a, 'copy_' + a.cmd, plan)
        if preview:
            return preview
        created = api('/channels/' + forum + '/threads', 'POST', multipart(a.title, a.names, data, caption))
        thread, copy = created['id'], created['message']['id']
        print('ID wątku i kopii:', thread, copy, flush=True)
    else:
        thread, copy = a.verify
    dest = api('/channels/' + thread)
    require(dest.get('parent_id') == forum and dest.get('guild_id') == guild['id'] and dest['name'] == a.title, 'Niezgodny wątek.')
    copied = api(f'/channels/{thread}/messages/{copy}')
    if photos:
        require(copied.get('content') == caption, 'Sprawdź podpis.')
    copies = copied['attachments']
    require(copied['author']['id'] == bot and len(copies) == len(data) and
            {f['filename']: download(f, 25) for f in copies} == dict(zip(a.names, data)), 'Kopie niezgodne.')
    plan.update(thread=thread, copy=copy, verified=True)
    if not a.remove_original:
        return plan
    preview = confirmation(a, 'delete_originals', plan)
    if preview:
        return preview
    for path, file in zip(paths, files):
        if photos:
            require([f['id'] for f in images()] == plan['attachments'], 'Zmiana zdjęć.')
        else:
            require(original(path)['id'] == file['id'], 'Zmiana oryginału.')
        api(path, 'DELETE')
    return {'deleted': a.ids, 'verified_copy': copy}
