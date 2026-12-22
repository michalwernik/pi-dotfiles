"""Private news channel for a small, owner-only server. No message reads."""
import re
import sys

VIEW = 1 << 10
NEWS = VIEW | (1 << 11) | (1 << 14) | (1 << 15) | (1 << 16) | (1 << 6)
COLOR = 0x313338
CATEGORY, CHANNEL, FORUM = 'side', 'events', 'hub'
VOICE = VIEW | (1 << 20) | (1 << 21) | (1 << 25)  # connect, speak, voice activity
POSTS = NEWS | (1 << 38)  # SEND_MESSAGES starts forum posts; SEND_MESSAGES_IN_THREADS allows replies.


def require(ok, reason):
    if not ok:
        sys.exit(reason)


def guest(api, base, channels, a, confirmation):
    require(re.fullmatch('[0-9]{17,20}', a.user_id), 'Nieprawidłowe ID konta.')
    user = api('/users/' + a.user_id)
    require(user['username'] == a.username and not user.get('bot'), 'Niezgodne konto.')
    guild = api(base)
    roles = guild['roles']
    everyone = next(r for r in roles if r['id'] == guild['id'])
    bot = api('/users/@me')['id']
    members = api(base + '/members?limit=100')
    people = {m['user']['id']: m['roles'] for m in members}
    require(set(people) <= {guild['owner_id'], bot, a.user_id} and a.user_id != guild['owner_id'],
            'Nieoczekiwany skład serwera.')
    require(any(r['id'] in people[bot] and int(r['permissions']) & 8 for r in roles), 'Bot bez Administratora.')
    matches = [r for r in roles if r['name'] == a.role]
    require(len(matches) <= 1 and a.role != '@everyone', 'Niejednoznaczna rola.')
    role = matches[0] if matches else None
    if role:
        require(not role['managed'] and not int(role['permissions']) and role['color'] == COLOR,
                'Istniejąca rola nie pasuje do planu.')
    categories = [c for c in channels if c['name'] == CATEGORY]
    targets = [c for c in channels if c['name'] == CHANNEL]
    forums = [c for c in channels if c['name'] == FORUM]
    require(max(map(len, (categories, targets, forums))) <= 1, 'Powtarzające się nazwy.')
    forum = forums[0] if forums else None
    category = categories[0] if categories else None
    target = targets[0] if targets else None
    voices = [c for c in channels if category and c['name'] == 'voice' and c.get('parent_id') == category['id']]
    require(len(voices) <= 1, 'Powtarzające się voice.')
    voice = voices[0] if voices else None
    voice_access = None
    for c in channels:
        if c in (category, target, forum, voice):
            kind, allow = (15, POSTS) if c == forum else (0, NEWS)
            if c == voice:
                kind = 2
                rules = c['permission_overwrites']
                require(len(rules) == 1 and int(rules[0]['allow']) in (VIEW, VOICE), 'Sprawdź voice.')
                allow = int(rules[0]['allow'])
                voice_access = allow == VOICE
            require(role and category and category['type'] == 4 and
                    (c == category or (c['type'] == kind and c.get('parent_id') == category['id'])), 'Konflikt kanału.')
            rules = c['permission_overwrites']
            require(len(rules) == 1 and rules[0]['id'] == role['id'] and rules[0]['type'] == 0
                    and int(rules[0]['allow']) == (VIEW if c == category else allow)
                    and not int(rules[0]['deny']), f'Niezgodne uprawnienia {CATEGORY}.')
        else:
            require(not c['permission_overwrites'] and (not category or c.get('parent_id') != category['id']),
                    'Dodatkowe uprawnienia lub kanały wymagają osobnego sprawdzenia.')
    member = a.user_id in people
    assigned = bool(role and role['id'] in people.get(a.user_id, []))
    require(not people.get(a.user_id) or (assigned and len(people[a.user_id]) == 1), 'Inne role użytkownika.')
    ready = bool(target and not int(everyone['permissions']))
    state = dict(guild=guild['id'], user=a.user_id, username=a.username, role=a.role,
                 role_id=role and role['id'], everyone=everyone['permissions'], member=member,
                 assigned=assigned, ready=ready, channels=sorted(c['id'] for c in channels))
    state['forum_id'] = forum and forum['id']
    state['voice_access'] = voice_access
    if a.action == 'check':
        return state
    if a.action == 'voice':
        require(ready and assigned and voice and not voice_access, 'Sprawdź rolę i kanał voice.')
        state.update(voice_id=voice['id'], allow=VOICE)
    elif a.action == 'forum':
        require(ready and assigned and not forum, 'Brak dostępu gościa lub forum już istnieje.')
        state.update(parent=category['id'], name=FORUM, type=15, allow=POSTS)
    elif a.action == 'setup':
        require(not member and not ready, 'Nieoczekiwany stan konfiguracji.')
        state.update(everyone_after='0', category=CATEGORY, channel=CHANNEL, color=COLOR, allow=NEWS)
    else:
        require(ready, 'Najpierw skonfiguruj prywatność.')
        if a.action == 'invite':
            require(not member, 'Użytkownik jest już na serwerze.')
            state.update(max_uses=1, max_age=86400)
        else:
            require(member and not assigned, 'Brak użytkownika albo rola już nadana.')
    preview = confirmation(a, a.action, state)
    if preview:
        return preview
    if a.action == 'voice':
        api('/channels/' + voice['id'] + '/permissions/' + role['id'], 'PUT',
            dict(type=0, allow=str(VOICE), deny='0'))
        return {'voice_id': voice['id'], 'allow': VOICE}
    if a.action == 'invite':
        invite = api('/channels/' + target['id'] + '/invites', 'POST',
                     dict(max_uses=1, max_age=86400, unique=True, temporary=False))
        require(invite['max_uses'] == 1 and invite['max_age'] == 86400, 'Sprawdź zaproszenie.')
        return {'invite': 'https://discord.gg/' + invite['code']}
    if a.action == 'assign':
        api(base + '/members/' + a.user_id + '/roles/' + role['id'], 'PUT')
        return {'assigned': api(base + '/members/' + a.user_id)['roles'] == [role['id']]}
    if int(everyone['permissions']):
        updated = api(base + '/roles/' + guild['id'], 'PATCH', {'permissions': '0'})
        require(not int(updated['permissions']), 'Nie zmieniono @everyone.')
    if not role:
        role = api(base + '/roles', 'POST', dict(name=a.role, permissions='0', color=COLOR,
                                                hoist=False, mentionable=False))
    def create(name, kind, allow, **extra):
        rule = dict(id=role['id'], type=0, allow=str(allow), deny='0')
        return api(base + '/channels', 'POST', dict(name=name, type=kind, permission_overwrites=[rule], **extra))
    if a.action == 'forum':
        created = create(FORUM, 15, POSTS, parent_id=category['id'])
        return {'forum_id': created['id'], 'name': created['name']}
    if not category:
        category = create(CATEGORY, 4, VIEW)
    if not target:
        target = create(CHANNEL, 0, NEWS, parent_id=category['id'])
    return {'channel': target['id'], 'role': role['id']}
