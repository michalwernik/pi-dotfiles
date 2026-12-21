"""Resolve selected research sources; use Pi's existing tools for web access."""
import argparse
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

SITES = {'web': None, 'reddit': 'reddit.com', 'discord': 'answeroverflow.com'}


def github(query, limit, issues):
    kind = 'issues' if issues else 'repositories'
    params = urlencode({'q': query, 'per_page': limit})
    req = Request(f'https://api.github.com/search/{kind}?{params}',
                  headers={'User-Agent': 'pi-research-hub/0.1'})
    try:
        with urlopen(req, timeout=12) as response:
            data = json.load(response)
        results = []
        for item in data['items']:
            if issues:
                info = {'title': item['title'], 'state': item['state'],
                        'type': 'pr' if 'pull_request' in item else 'issue'}
            else:
                info = {'title': item['full_name'], 'archived': item['archived'],
                        'description': (item.get('description') or '')[:360]}
            results.append({**info, 'url': item['html_url'], 'updated': item['updated_at']})
        return {'evidence': 'metadata', 'incomplete': data.get('incomplete_results'),
                'results': results}
    except HTTPError as exc:
        return {'error': f'GitHub HTTP {exc.code}'}
    except (URLError, OSError, ValueError, KeyError, TypeError) as exc:
        return {'error': f'GitHub unavailable: {type(exc).__name__}'}


def research(sources, query, limit=5, issues=False):
    selected = list(dict.fromkeys(x.strip().lower() for x in sources.split(',')))
    if set(selected) - {'github', *SITES} or not query.strip():
        raise ValueError('Provide a topic and select from github,reddit,discord,web')
    if issues and 'github' not in selected:
        raise ValueError('--issues requires github')
    report = {}
    for name in selected:
        if name == 'github':
            report[name] = github(query, limit, issues)
            continue
        args = {'query': query, 'count': limit}
        if SITES[name]:
            args['site'] = SITES[name]
        if name == 'discord':
            args['query'] = 'site:answeroverflow.com/m/ ' + query
        report[name] = {'tool': 'web_search', 'args': args}
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sources', required=True, help='comma-separated: github,reddit,discord,web')
    parser.add_argument('--query', required=True)
    parser.add_argument('--limit', type=int, choices=range(1, 11), default=5)
    parser.add_argument('--issues', action='store_true')
    args = parser.parse_args()
    try:
        print(json.dumps(research(args.sources, args.query, args.limit, args.issues), ensure_ascii=False))
    except ValueError as error:
        parser.error(str(error))
