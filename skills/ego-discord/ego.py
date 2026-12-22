#!/usr/bin/env python3
import argparse
import hashlib
import http.client
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlencode

CONFIG = Path.home() / '.config/ego-discord'


def api(path, method='GET', data=None):
    secret = CONFIG / 'token'
    if secret.is_symlink() or secret.stat().st_mode & 0o077:
        sys.exit('Sprawdź prawa pliku tokenu (600).')
    token = secret.read_text().strip()
    if not token or not token.isascii() or not token.isprintable():
        sys.exit('Nieprawidłowy format tokenu.')
    headers = {'Authorization': 'Bot ' + token, 'Content-Type': 'application/json',
               'User-Agent': 'DiscordBot (https://discord.com/developers, 1.0)'}
    conn = http.client.HTTPSConnection('discord.com', timeout=100 if isinstance(data, tuple) else 15)
    try:
        if isinstance(data, tuple):
            headers['Content-Type'], body = data
        else:
            body = None if data is None else json.dumps(data)
        conn.request(method, '/api/v10' + path, body, headers)
        response = conn.getresponse()
        if response.status in (202, 429):
            sys.exit('Indeksowanie lub limit Discorda. Spróbuj później.')
        if not 200 <= response.status < 300:
            sys.exit(f'Discord HTTP {response.status}')
        if response.status == 204:
            return None
        return json.load(response)
    finally:
        conn.close()


def channel(channels, key, category=False):
    matches = [c for c in channels if c['id'] == key]
    if not matches and not re.fullmatch('[0-9]{17,20}', key):
        matches = [c for c in channels if c['name'] == key and (not category or c['type'] == 4)]
    if len(matches) != 1 or (category and matches[0]['type'] != 4):
        sys.exit('Brak jednoznacznego kanału/kategorii na ego. Sprawdź channels i użyj ID.')
    return matches[0]


def message(m):
    return {'id': m['id'], 'channel': m['channel_id'], 'date': m['timestamp'],
            'author': m['author']['username'], 'text': m.get('content', ''),
            'files': [a['filename'] for a in m.get('attachments', [])]}


def confirmation(a, action, plan):
    # Bind approval to the preview without repeating private content in argv.
    payload = json.dumps([action, plan], separators=(',', ':')).encode()
    code = hashlib.sha256(payload).hexdigest()[:24]
    if not a.apply:
        return {'preview': True, action: plan, 'confirm': code}
    if a.confirm != code:
        sys.exit('Brak potwierdzenia lub zmiana planu. Wykonaj nowy podgląd.')


def delete_category(channels, a, base):
    category = channel(channels, a.category_id, True)
    if category['id'] != a.category_id:
        sys.exit('Podaj ID kategorii.')
    remaining = sorted([c for c in channels if c.get('parent_id') == a.category_id], key=lambda c: c['id']) + [category]
    def snapshot(items):
        return [[c['id'], c['name'], c['type']] for c in items]
    plan = snapshot(remaining)
    preview = confirmation(a, 'delete', plan)
    if preview:
        return preview
    for i, target in enumerate(remaining):
        if i:
            current = api(base + '/channels')
            scoped = [c for c in current if c.get('parent_id') == a.category_id or c['id'] == a.category_id]
            if sorted(snapshot(scoped)) != sorted(plan[i:]):
                sys.exit('Zmiana struktury. Przerwano, sprawdź channels.')
        response = api('/channels/' + target['id'], 'DELETE')
        if response['id'] != target['id']:
            sys.exit('Nieoczekiwany wynik usunięcia. Sprawdź channels.')
    return {'deleted': plan}


def move_message(channels, a):
    src, dst = (channel(channels, key) for key in (a.source, a.destination))
    if src == dst or any(c['type'] != 0 for c in (src, dst)) or not re.fullmatch('[0-9]{17,20}', a.message_id):
        sys.exit('Wymagane dwa różne kanały tekstowe i ID wiadomości.')
    origin = f"/channels/{src['id']}/messages/{a.message_id}"
    dest = f"/channels/{dst['id']}/messages"
    m = api(origin)
    text = m.get('content', '')
    if (m['id'] != a.message_id or m['channel_id'] != src['id'] or not text.strip() or len(text) > 2000
            or m.get('type', 0) != 0 or m.get('pinned') or m.get('author', {}).get('bot')
            or any(m.get(k) for k in ('attachments', 'embeds', 'sticker_items', 'poll', 'components', 'thread', 'message_snapshots', 'reactions'))):
        sys.exit('Przenoszę tylko zwykłe, nieprzypięte wiadomości tekstowe bez dodatków.')
    plan = {'from': [src['id'], src['name']], 'to': [dst['id'], dst['name']],
            'message': m['id'], 'author': m['author']['username'], 'text': text}
    preview = confirmation(a, 'move', plan)
    if preview:
        return preview
    bot_id = api('/users/@me')['id']
    copy = api(dest, 'POST', {'content': text, 'allowed_mentions': {'parse': []},
                              'nonce': m['id'], 'enforce_nonce': True})
    print('ID kopii:', copy['id'], file=sys.stderr, flush=True)
    check = api(dest + '/' + copy['id'])
    if (check['id'] != copy['id'] or check['channel_id'] != dst['id'] or check['author']['id'] != bot_id
            or check['content'] != text or api(origin) != m):
        sys.exit('Nie potwierdzono kopii lub oryginał się zmienił. Nie usuwam.')
    api(origin, 'DELETE')
    return {'copied': copy['id'], 'deleted': m['id']}


def split_events(channels, a):
    target = channel(channels, a.channel)
    if target['id'] != a.channel or target['name'] != 'events' or target['type'] != 0 or not re.fullmatch('[0-9]{17,20}', a.message_id):
        sys.exit('Sprawdź ID kanału events i wpisu.')
    path = '/channels/' + target['id'] + '/messages'
    origin = path + '/' + a.message_id
    bot = api('/users/@me')['id']
    msg = api(origin)
    if msg['author']['id'] != bot or msg['type'] != 0 or any(msg.get(k) for k in ('attachments', 'embeds', 'reactions', 'pinned', 'thread', 'components', 'poll', 'message_snapshots')):
        sys.exit('Wymagany sam tekst bota.')
    parts = []
    no_date = False
    for block in msg['content'].split('\n\n'):
        if block.startswith('## Otwarte zapisy • '):
            block = block.partition('\n')[2]
        if block.startswith('### Zapisy otwarte • bez podanej daty zamknięcia\n'):
            no_date = True
            block = block.partition('\n')[2]
        if not block.startswith(('**[research] ', '**[konwersacja] ')) or block.count('<https://') != 1:
            sys.exit('Nieznany format zestawienia.')
        block = block.replace('**[research] ', '**', 1)
        if no_date:
            block = block.replace('\n', '\nZapisy otwarte • brak daty zamknięcia.\n', 1)
        parts.append(block)
    if not 2 <= len(parts) <= 10 or len(set(parts)) != len(parts):
        sys.exit('Sprawdź liczbę wydarzeń.')
    plan = dict(channel=a.channel, original=a.message_id, content=msg['content'], posts=parts)
    recent = api(path + '?limit=100')
    if a.remove_original:
        copies = [[m['id'] for m in recent if m['author']['id'] == bot and m['content'] == part and int(m['id']) > int(a.message_id)] for part in parts]
        if not all(len(ids) == 1 for ids in copies):
            sys.exit('Nie potwierdzono wszystkich kopii.')
        plan['verified'] = [ids[0] for ids in copies]
        preview = confirmation(a, 'delete_summary', plan)
        if preview:
            return preview
        if api(origin) != msg:
            sys.exit('Zmieniony oryginał.')
        api(origin, 'DELETE')
        return {'deleted': a.message_id}
    if any(m['content'] in parts for m in recent):
        sys.exit('Wykryto istniejące kopie.')
    preview = confirmation(a, 'split', plan)
    if preview:
        return preview
    sent = []
    for i, part in enumerate(parts):
        result = api(path, 'POST', dict(content=part, allowed_mentions={'parse': []}, nonce=f'{a.message_id}-{i}', enforce_nonce=True))
        if result['content'] != part:
            sys.exit('Niezgodna kopia.')
        sent.append(result['id'])
    return {'sent': sent}


def run(a):
    guild = (CONFIG / 'guild').read_text().strip()
    if not re.fullmatch('[0-9]{17,20}', guild):
        sys.exit('Nieprawidłowe ID ego.')
    base = '/guilds/' + guild
    if a.cmd == 'search':
        result = api(base + '/messages/search?' + urlencode({'content': a.text, 'offset': a.offset}))
        return {'total': result['total_results'], 'page': [[message(m) for m in group] for group in result['messages']]}
    channels = api(base + '/channels')
    if a.cmd == 'split-events':
        return split_events(channels, a)
    if a.cmd in ('pdfs', 'photos'):
        from archive_files import archive
        return archive(api, base, channels, a, confirmation)
    if a.cmd == 'stash':
        from stash import stash
        return stash(api, base, channels, a, confirmation)
    if a.cmd == 'guest':
        from guest import guest
        return guest(api, base, channels, a, confirmation)
    if a.cmd == 'move-message':
        return move_message(channels, a)
    if a.cmd == 'delete-category':
        return delete_category(channels, a, base)
    if a.cmd == 'channels':
        return [{k: c.get(k) for k in ('id', 'name', 'type', 'parent_id', 'position')} for c in channels]
    if a.cmd == 'create':
        data = {'name': a.name, 'type': 4 if a.category else 0}
        if a.parent:
            data['parent_id'] = channel(channels, a.parent, True)['id']
        if any(c['name'] == a.name and c['type'] == data['type'] and c.get('parent_id') == data.get('parent_id') for c in channels):
            sys.exit('Taki kanał już istnieje.')
        path, method = base + '/channels', 'POST'
    else:
        target = channel(channels, a.channel)
        path = '/channels/' + target['id']
        if a.cmd == 'read':
            query = {'limit': a.limit}
            if a.before:
                query['before'] = a.before
            return [message(m) for m in api(path + '/messages?' + urlencode(query))]
        if a.cmd == 'send':
            if target['type'] not in (0, 5) or not a.text.strip() or len(a.text) > 2000:
                sys.exit('Wymagany kanał tekstowy i 1–2000 znaków.')
            path, method = path + '/messages', 'POST'
            data = {'content': a.text, 'allowed_mentions': {'parse': []}}
        elif a.cmd == 'rename':
            method, data = 'PATCH', {'name': a.name}
        elif a.cmd == 'move':
            if target['type'] == 4:
                sys.exit('Nie można zagnieżdżać kategorii.')
            method, data = 'PATCH', {'parent_id': channel(channels, a.parent, True)['id']}
    if not a.apply:
        return {'preview': True, 'method': method, 'path': path, 'data': data}
    result = api(path, method, data)
    return {'ok': True, 'id': result['id'], 'name': result.get('name')}


def main():
    parser = argparse.ArgumentParser(description='Discord ego: zapis tylko z --apply')
    sub = parser.add_subparsers(dest='cmd', required=True)
    # Never accept abbreviated flags such as --a for --apply.
    sub.add_parser('channels')
    split = sub.add_parser('split-events', allow_abbrev=False)
    split.add_argument('channel')
    split.add_argument('message_id')
    split.add_argument('--remove-original', action='store_true')
    split.add_argument('--apply', action='store_true')
    split.add_argument('--confirm')
    photos = sub.add_parser('photos', allow_abbrev=False)
    photos.add_argument('source')
    photos.add_argument('ids', nargs=1)
    photos.add_argument('--title', required=True)
    photos.add_argument('--caption', required=True)
    photos.add_argument('--verify', nargs=2)
    photos.add_argument('--apply', action='store_true')
    photos.add_argument('--confirm')
    photos.add_argument('--remove-original', action='store_true')
    photos.set_defaults(inspect=None)
    docs = sub.add_parser('pdfs', allow_abbrev=False)
    docs.add_argument('source')
    docs.add_argument('ids', nargs='+')
    docs.add_argument('--inspect', type=Path)
    docs.add_argument('--names', nargs='+')
    docs.add_argument('--title')
    docs.add_argument('--verify', nargs=2)
    docs.add_argument('--remove-original', action='store_true')
    docs.add_argument('--apply', action='store_true')
    docs.add_argument('--confirm')
    archive = sub.add_parser('stash', allow_abbrev=False)
    archive.add_argument('source')
    archive.add_argument('message_id')
    archive.add_argument('--verify', nargs=2, metavar=('THREAD', 'COPY'))
    archive.add_argument('--remove-original', action='store_true')
    archive.add_argument('--apply', action='store_true')
    archive.add_argument('--confirm')
    guest = sub.add_parser('guest', allow_abbrev=False)
    guest.add_argument('user_id')
    guest.add_argument('--username', required=True)
    guest.add_argument('--role', required=True)
    guest.add_argument('--action', choices=['setup', 'invite', 'assign', 'forum', 'voice', 'check'], default='check')
    guest.add_argument('--apply', action='store_true')
    guest.add_argument('--confirm')
    move = sub.add_parser('move-message')
    for key in ('source', 'message_id', 'destination'):
        move.add_argument(key)
    delete = sub.add_parser('delete-category')
    delete.add_argument('category_id')
    for p in (move, delete):
        p.allow_abbrev = False
        p.add_argument('--apply', action='store_true')
        p.add_argument('--confirm', help='Kod confirm z zatwierdzonego podglądu')
    search = sub.add_parser('search')
    search.add_argument('text')
    search.add_argument('--offset', type=int, default=0)
    for cmd in ('read', 'send', 'create', 'rename', 'move'):
        p = sub.add_parser(cmd, allow_abbrev=False)
        if cmd != 'create':
            p.add_argument('channel')
        if cmd == 'read':
            p.add_argument('--limit', type=int, default=20, choices=range(1, 101), metavar='1..100')
            p.add_argument('--before')
            continue
        p.add_argument('--apply', action='store_true')
        if cmd in ('rename', 'create'):
            p.add_argument('name')
        if cmd == 'create':
            g = p.add_mutually_exclusive_group()
            g.add_argument('--category', action='store_true')
            g.add_argument('--parent')
        elif cmd == 'send':
            p.add_argument('text')
        elif cmd == 'move':
            p.add_argument('parent')
    print(json.dumps(run(parser.parse_args()), ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, http.client.HTTPException, KeyError) as err:
        sys.exit(f'Błąd konfiguracji lub API ({type(err).__name__}). Przed ponowieniem zapisu sprawdź stan.')
