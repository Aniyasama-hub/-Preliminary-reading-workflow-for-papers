"""Publish the verified v5.4.3 package with the workflow's temporary token."""
from pathlib import Path
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
VERSION = '5.4.3'
REPO = 'Aniyasama-hub/-Preliminary-reading-workflow-for-papers'
TITLE = 'v5.4.3 · 写作语言细调优化与 MinerU 调用检测'

def request(method, path, *, payload=None, data=None, content_type='application/json'):
    url = path if path.startswith('https://uploads.github.com/') else 'https://api.github.com/repos/' + REPO + path
    token = os.environ['GITHUB_TOKEN']
    raw = data if data is not None else json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, method=method, data=raw, headers={
        'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28', 'Content-Type': content_type,
        'User-Agent': 'paper-workflow-release'})
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, {}

def main():
    if os.environ.get('GITHUB_REPOSITORY') != REPO:
        raise ValueError('Unexpected repository')
    stamp = os.environ['GITHUB_SHA']
    package = ROOT / 'dist' / f'paper-workflow-v{VERSION}.zip'
    checksum = ROOT / 'dist/SHA256SUMS'
    expected = checksum.read_text(encoding='utf-8').strip().split()
    if expected != [hashlib.sha256(package.read_bytes()).hexdigest(), package.name]:
        raise ValueError('Package checksum mismatch')
    if f'version: "{VERSION}"' not in (ROOT / 'SKILL.md').read_text(encoding='utf-8'):
        raise ValueError('Skill version mismatch')
    status, release = request('GET', f'/releases/tags/v{VERSION}')
    if status == 404:
        status, release = request('POST', '/releases', payload={
            'tag_name': f'v{VERSION}', 'target_commitish': stamp, 'name': TITLE,
            'body': (ROOT / f'RELEASE_NOTES_v{VERSION}.md').read_text(encoding='utf-8'),
            'draft': False, 'prerelease': False, 'make_latest': 'true'})
    if status not in (200, 201):
        raise ValueError(f'Release creation failed: HTTP {status}')
    if release.get('target_commitish') != stamp:
        raise ValueError('Existing release targets a different commit; preserve it')
    names = {row['name'] for row in release.get('assets', [])}
    for path in [package, checksum]:
        if path.name in names:
            continue
        url = release['upload_url'].split('{', 1)[0] + '?name=' + path.name
        status, _ = request('POST', url, data=path.read_bytes(),
            content_type='application/zip' if path.suffix == '.zip' else 'text/plain')
        if status != 201:
            raise ValueError(f'Asset upload failed: HTTP {status}')
    print(release['html_url'])

if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError) as exc:
        # Only application-defined errors carry text; request exceptions stay private.
        print(str(exc) if type(exc) is ValueError else 'GitHub release operation failed', file=sys.stderr)
        raise SystemExit(1)
