"""Export an audited archive to an external knowledge library."""
from __future__ import annotations
import argparse
import hashlib
import json
from datetime import date
from pathlib import Path
from workflow_config import load_config
from validate_archive import validate

def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def replace_record(path, row):
    rows = [json.loads(s) for s in path.read_text(encoding='utf-8').splitlines() if s.strip()] if path.is_file() else []
    rows = [r for r in rows if r.get('id') != row['id']] + [row]
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')
    temporary.replace(path)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--library', type=Path)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    archive = args.archive.resolve()
    config = load_config(args.config, archive)
    library_value = args.library or config.get('knowledge_root')
    if not library_value: parser.error('请指定 --library 或配置 knowledge_root')
    library = Path(library_value).resolve()
    if library.is_relative_to(Path(__file__).resolve().parents[1]): parser.error('知识库必须位于技能目录之外')
    result = validate(archive, config)
    if result['errors']: parser.error('档案未通过校验：' + '; '.join(result['errors']))
    facts = load(archive / '.paper-workflow/facts.json')
    paper = facts['paper']
    identity = str(paper.get('doi') or paper.get('paperTitle') or paper.get('title') or archive)
    rid = 'paper-' + hashlib.sha256(identity.strip().lower().encode()).hexdigest()[:16]
    destination = library / 'knowledge-candidates.jsonl'
    catalog = library / 'catalog.jsonl'
    existing = [json.loads(s) for s in catalog.read_text(encoding='utf-8').splitlines() if s.strip()] if catalog.is_file() else []
    old = next((r for r in existing if r.get('id') == rid), {})
    if old.get('status') in ('reviewed', 'verified', 'superseded'): parser.error('已有非 candidate 记录，需单独更正')
    if old and args.apply:
        print(json.dumps({'mode': 'unchanged', 'id': rid, 'status': old.get('status')}, ensure_ascii=False))
        return 0
    title = str(paper.get('paperTitle') or paper.get('title') or archive.name)
    row = {'id': rid, 'status': 'candidate', 'title': title, 'doi': paper.get('doi'),
           'topics': paper.get('domains', []), 'source_archive': str(archive),
           'source_file': str(archive / '01.英文原文.md'), 'card': f'cards/{rid}.md', 'chunks': None,
           'claims': facts['claims'], 'created_at': old.get('created_at') or date.today().isoformat()}
    if args.apply:
        state_path = archive / '.paper-workflow/status.json'
        state = load(state_path) if state_path.is_file() else {}
        checks = state.get('checks', {})
        if not isinstance(checks, dict) or checks.get('model_audit') != 'pass' or state.get('open_items'):
            parser.error('status.json 需记录 checks.model_audit: pass 且无 open_items')
        paragraphs = [title, f'来源：{archive}；状态：candidate。']
        paragraphs.extend(str(c['text']) + ' ' + ' '.join(f'[{e}]' for e in c['evidence_ids']) for c in facts['claims'])
        card = library / row['card']; card.parent.mkdir(parents=True, exist_ok=True)
        card.write_text('\n\n'.join(paragraphs) + '\n', encoding='utf-8')
        replace_record(destination, row)
        replace_record(catalog, row)
        replace_record(library / 'review-queue.jsonl', {'id': rid, 'reason': 'archive_candidate', 'created_at': row['created_at']})
    print(json.dumps({'mode': 'apply' if args.apply else 'dry-run', 'destination': str(destination), 'candidate': row}, ensure_ascii=False, indent=2))
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
