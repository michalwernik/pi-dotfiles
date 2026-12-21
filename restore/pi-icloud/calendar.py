#!/run/current-system/sw/bin/python3 -I
import getpass
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
BIN = '/run/current-system/sw/bin/'
CRED = ROOT / 'icloud.cred'
SERVER = [BIN+'node', str(ROOT/'node_modules/caldav-mcp/dist/index.js'), '--access', 'read-only']


def crypt(action, data):
    return sp.run([BIN+'systemd-creds', action, '--user', '--name=pi-icloud', '-', '-'],
                  input=data, stdout=sp.PIPE, check=True).stdout


def environment(data):
    env = dict(PATH=BIN, TZ='Europe/Warsaw', MCP_ACCESS='read-only')
    if data:
        user, password = json.loads(crypt('decrypt', data))
        env.update(CALDAV_BASE_URL='https://caldav.icloud.com', CALDAV_USERNAME=user,
                   CALDAV_PASSWORD=password)
    return env


def verify(data):
    # Never print the CalDAV response, even on authentication failure.
    with sp.Popen(SERVER, env=environment(data), cwd=ROOT, stdin=sp.PIPE,
                  stdout=sp.PIPE, stderr=sp.DEVNULL, text=True) as proc:
        def request(method, params, i=None):
            msg = dict(jsonrpc='2.0', method=method, params=params)
            if i is not None:
                msg['id'] = i
            print(json.dumps(msg), file=proc.stdin, flush=True)
            if i is not None:
                for line in proc.stdout:
                    response = json.loads(line)
                    if response.get('id') == i:
                        return response['result']
                raise RuntimeError('MCP disconnected')
        try:
            request('initialize', dict(protocolVersion='2025-11-25', capabilities={},
                                       clientInfo=dict(name='calendar-check', version='1')), 1)
            request('notifications/initialized', {})
            result = request('tools/call', dict(name='list_calendars', arguments={}), 2)
            return not result.get('isError') and bool(result.get('content'))
        finally:
            proc.terminate()


if __name__ == '__main__':
    os.umask(0o077)
    if sys.argv[1:] == ['setup']:
        if not sys.stdin.isatty():
            sys.exit('Uruchom w osobnym terminalu.')
        user = input('E-mail konta Apple: ').strip()
        password = getpass.getpass('Hasło aplikacji Apple (nie hasło główne): ').strip()
        if '@' not in user or not password:
            sys.exit('Brak e-maila lub hasła aplikacji.')
        data = crypt('encrypt', json.dumps([user, password]).encode())
        print('Sprawdzam dostęp do listy kalendarzy…')
        if not verify(data):
            sys.exit('Nie potwierdzono dostępu. Sprawdź sieć i dane Apple. Nie zapisano zmian.')
        with tempfile.NamedTemporaryFile(dir=ROOT, delete=False) as f:
            f.write(data)
        os.replace(f.name, CRED)
        print('Odczyt listy kalendarzy działa. W Pi wpisz /reload.')
    elif len(sys.argv) == 1:
        os.chdir(ROOT)
        os.execve(SERVER[0], SERVER, environment(CRED.read_bytes() if CRED.exists() else None))
    else:
        sys.exit('Użycie: calendar.py setup')
