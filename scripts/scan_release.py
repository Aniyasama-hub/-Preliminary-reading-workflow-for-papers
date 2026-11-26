"""Scan release trees and ZIP/DOCX contents without printing matched secrets."""
from __future__ import annotations
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile

JWT = re.compile(rb'eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}')
ASSIGN = re.compile(rb'''(?i)(?:api[_-]?(?:key|token)|access[_-]?token|mineru[_-]?(?:token|key)|authorization|token)["'\s]*[:=][\s"']*(?:Bearer\s+)?([A-Za-z0-9_./+\-=]{32,})''')
CREDENTIALS = {'.env', 'mineru.json', 'mineru.dpapi', 'vault-config.local.yaml'}

def scan_bytes(data: bytes, label: str, findings: list, depth: int = 0) -> None:
    name = Path(label.split('!')[-1]).name
    if name in CREDENTIALS or name.startswith('.env.'):
        findings.append({'path': label, 'issue': 'credential_file'})
    values = set(JWT.findall(data)) | set(ASSIGN.findall(data))
    for value in values:
        if not re.fullmatch(rb'[a-f0-9]{40,64}', value):
            findings.append({'path': label, 'issue': 'possible_secret', 'fingerprint': hashlib.sha256(value).hexdigest()[:12]})
    if name.endswith(('.zip', '.docx')):
        if depth >= 3:
            findings.append({'path': label, 'issue': 'nested_archive_limit'})
            return
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                for item in archive.infolist():
                    if not item.is_dir(): scan_bytes(archive.read(item), label + '!' + item.filename, findings, depth + 1)
        except (zipfile.BadZipFile, RuntimeError):
            findings.append({'path': label, 'issue': 'unreadable_archive'})

def scan(root: Path) -> list:
    findings = []
    paths = [root] if root.is_file() else root.rglob('*')
    for path in paths:
        if path.is_file() and not {'.git', '__pycache__', 'test-runs', '.venv'} & set(path.parts):
            scan_bytes(path.read_bytes(), path.name if root.is_file() else path.relative_to(root).as_posix(), findings)
    return findings

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path)
    args = parser.parse_args()
    if not args.path.exists():
        print(json.dumps({'status': 'fail', 'issue': 'path_missing'})); return 1
    findings = scan(args.path)
    print(json.dumps({'status': 'fail' if findings else 'pass', 'findings': findings}, ensure_ascii=False, indent=2))
    return int(bool(findings))

if __name__ == '__main__':
    raise SystemExit(main())
