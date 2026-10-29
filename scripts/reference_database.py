"""Store completed paper archives and retrieve writing examples."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from workflow_config import load_config
from validate_archive import REQUIRED, validate

SUPPORT = ['facts.json', 'evidence.json', 'page-map.json', 'sources.json', 'status.json']


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_json(path: Path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def catalog_rows(database: Path) -> list[dict]:
    path = database / 'catalog.jsonl'
    if not path.is_file():
        return []
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
    if any(not isinstance(row, dict) or not row.get('paper_id') or not row.get('revision_id') for row in rows):
        raise ValueError('参考索引存在无效记录')
    return rows


def tokens(value: str) -> set[str]:
    value = value.lower()
    terms = set(re.findall(r'[a-z0-9][a-z0-9._+-]+', value))
    for run in re.findall(r'[\u4e00-\u9fff]+', value):
        terms.add(run)
        terms.update(run[i:i + 2] for i in range(len(run) - 1))
    return terms


def style_profile(body: str) -> dict:
    body = re.sub(r'\A---\s*\n.*?\n---\s*\n', '', body, count=1, flags=re.S)
    headings = re.findall(r'^#{1,6}\s+(.+)$', body, re.M)
    paragraphs = [p.strip() for p in re.split(r'\n\s*\n', body) if p.strip() and not re.match(r'^#{1,6}\s', p.strip())]
    return {'headings': headings, 'paragraph_count': len(paragraphs),
            'paragraph_lengths': [len(p) for p in paragraphs[:32]], 'characters': len(body)}


def prepare_record(archive: Path, config: dict) -> tuple[dict, dict[str, bytes]]:
    result = validate(archive, config)
    if result['errors']:
        raise ValueError('档案未通过校验：' + '; '.join(result['errors']))
    status = read_json(archive / '.paper-workflow/status.json')
    checks = status.get('checks') if isinstance(status, dict) else None
    if not isinstance(status, dict) or not isinstance(checks, dict) or status.get('state') != 'completed' or checks.get('model_audit') != 'pass' or status.get('open_items'):
        raise ValueError('入库前需完成审计：state=completed、checks.model_audit=pass、open_items 为空')
    facts = read_json(archive / '.paper-workflow/facts.json')
    paper = facts['paper']
    raw_doi = str(paper.get('doi') or '').strip().lower()
    doi = re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', raw_doi)
    title = str(paper.get('paperTitle') or paper.get('title') or '').strip()
    if not title and not doi:
        raise ValueError('论文需有 DOI 或题目')
    identity = 'doi:' + doi if doi else 'title:' + re.sub(r'\s+', ' ', title.lower())
    paper_id = digest(identity.encode('utf-8'))[:20]
    documents = {name: (archive / name).read_bytes() for name in REQUIRED}
    documents.update({'.paper-workflow/' + name: (archive / '.paper-workflow' / name).read_bytes() for name in SUPPORT})
    hashes = {name: digest(data) for name, data in documents.items()}
    revision_id = digest(json.dumps(hashes, sort_keys=True, ensure_ascii=False).encode('utf-8'))[:20]
    directory = f'papers/{paper_id}/{revision_id}'
    record = {
        'schema_version': 1, 'paper_id': paper_id, 'revision_id': revision_id,
        'title': title, 'title_zh': paper.get('title'), 'doi': doi or None,
        'paper_type': paper.get('paperType'), 'topics': paper.get('domains', []),
        'source_archive': str(archive), 'captured_at': datetime.now(timezone.utc).isoformat(),
        'directory': directory, 'files': {name: f'{directory}/{name}' for name in REQUIRED},
        'sha256': hashes, 'status': 'audited',
        'style': {name: style_profile(data.decode('utf-8-sig')) for name, data in documents.items() if name in REQUIRED[1:]},
    }
    return record, documents


@contextmanager
def write_lock(database: Path):
    database.mkdir(parents=True, exist_ok=True)
    lock = database / '.write.lock'
    try:
        stream = lock.open('x', encoding='utf-8')
    except FileExistsError as exc:
        raise ValueError('参考数据库正在写入；确认占用任务完成后再重试') from exc
    try:
        with stream:
            stream.write(str(os.getpid()))
        yield
    finally:
        lock.unlink()


def verify_snapshot(database: Path, record: dict) -> None:
    folder = (database / record['directory']).resolve()
    if not folder.is_relative_to(database.resolve()):
        raise ValueError('参考快照路径超出数据库')
    for name, expected in record['sha256'].items():
        path = (folder / name).resolve()
        if not path.is_relative_to(folder) or not path.is_file() or digest(path.read_bytes()) != expected:
            raise ValueError(f'已有参考快照不完整或已修改：{name}')


def ingest(archive: Path, database: Path, config: dict, apply: bool = False) -> dict:
    archive, database = archive.resolve(), database.resolve()
    record, documents = prepare_record(archive, config)
    existing = catalog_rows(database)
    match = next((row for row in existing if row['paper_id'] == record['paper_id'] and row['revision_id'] == record['revision_id']), None)
    if match:
        verify_snapshot(database, match)
        return {'mode': 'unchanged', 'database': str(database), 'record': match}
    if not apply:
        return {'mode': 'dry-run', 'database': str(database), 'record': record}
    with write_lock(database):
        rows = catalog_rows(database)
        match = next((row for row in rows if row['paper_id'] == record['paper_id'] and row['revision_id'] == record['revision_id']), None)
        if match:
            verify_snapshot(database, match)
            return {'mode': 'unchanged', 'database': str(database), 'record': match}
        destination = database / record['directory']
        if destination.exists():
            manifest = read_json(destination / 'manifest.json')
            if manifest.get('sha256') != record['sha256']:
                raise ValueError('已有快照冲突，保留原文件')
            verify_snapshot(database, manifest)
            record = manifest
        else:
            staging = database / ('.tmp-' + uuid.uuid4().hex[:12])
            if not staging.resolve().is_relative_to(database) or not destination.resolve().is_relative_to(database):
                raise ValueError('快照路径超出数据库')
            staging.mkdir(parents=True)
            for name, data in documents.items():
                path = staging / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            (staging / 'manifest.json').write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
            destination.parent.mkdir(parents=True, exist_ok=True)
            staging.rename(destination)
        rows.append(record)
        temporary = database / ('catalog.' + uuid.uuid4().hex + '.tmp')
        temporary.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows), encoding='utf-8')
        temporary.replace(database / 'catalog.jsonl')
    return {'mode': 'saved', 'database': str(database), 'record': record}


def search(database: Path, query: str, paper_type: str | None = None, top: int = 3) -> dict:
    if not 1 <= top <= 8:
        raise ValueError('样本数量必须为 1–8')
    latest = {}
    for row in catalog_rows(database):
        latest[row['paper_id']] = row
    wanted = tokens(query)
    results = []
    for row in latest.values():
        if row.get('status') != 'audited':
            continue
        metadata = ' '.join([str(row.get('title') or ''), str(row.get('title_zh') or ''), ' '.join(str(t) for t in row.get('topics') or [])])
        score = len(wanted & tokens(metadata))
        type_match = bool(paper_type and str(row.get('paper_type') or '').lower() == paper_type.lower())
        files = {name: str((database / rel).resolve()) for name, rel in row['files'].items()}
        if any(not Path(path).is_relative_to(database.resolve()) or not Path(path).is_file() for path in files.values()):
            continue
        results.append({'paper_id': row['paper_id'], 'revision_id': row['revision_id'], 'title': row['title'],
                        'paper_type': row.get('paper_type'), 'score': score, 'type_match': type_match,
                        'captured_at': row['captured_at'], 'files': files, 'style': row['style']})
    results.sort(key=lambda row: (row['type_match'], row['score'], row['captured_at']), reverse=True)
    selected, warnings = [], []
    for result in results:
        record = latest[result['paper_id']]
        try:
            verify_snapshot(database, record)
        except ValueError as exc:
            warnings.append(str(exc))
            continue
        selected.append(result)
        if len(selected) == top:
            break
    return {'query': query, 'database': str(database), 'results': selected, 'warnings': warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    add = commands.add_parser('ingest')
    add.add_argument('archive', type=Path)
    add.add_argument('--apply', action='store_true')
    find = commands.add_parser('search')
    find.add_argument('--query', required=True)
    find.add_argument('--paper-type')
    find.add_argument('--top', type=int)
    find.add_argument('--archive', type=Path)
    for command in (add, find):
        command.add_argument('--config', type=Path)
        command.add_argument('--database', type=Path)
    args = parser.parse_args()
    try:
        config = load_config(args.config, args.archive)
        database = (args.database or Path(config['reference_root'])).resolve()
        result = ingest(args.archive, database, config, args.apply) if args.command == 'ingest' else search(database, args.query, args.paper_type, args.top if args.top is not None else config['reference_examples'])
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
