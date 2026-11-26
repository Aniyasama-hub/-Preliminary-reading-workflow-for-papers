"""Validate paper-workflow 5.1 archives without modifying them."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
from datetime import date
from pathlib import Path
import yaml
from workflow_config import load_config
from presentation_guard import markdown_issues, docx_issues

REQUIRED = ['01.英文原文.md', '02.论文图片简析.md', '03.摘要.md', '04.术语表.md', '05.文献轮讲归档.md']
ANCHOR = re.compile(r'<!--\s*id:([\w.-]+)\s+page:([^\s>]+)(?:\s+figs:([^>]+))?\s*-->')
EID = re.compile(r'\[(E\d{3,})\]')
KINDS = {'reported_fact', 'author_interpretation', 'external_context', 'workflow_analysis', 'unverified_lead'}
EKEYS = {'id', 'claim_ids', 'paragraph_ids', 'pages', 'source_file', 'figures', 'tables', 'quote', 'numbers', 'source_kind', 'confidence'}
PKEYS = {'title', 'paperTitle', 'authors', 'correspondingAuthors', 'year', 'journal', 'doi', 'paperType', 'domains', 'type', 'tags'}
PUBLIC_AUTHOR_ID = re.compile(
    r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'
    r'|\b(?:ORCID|ResearcherID|Scopus\s*(?:Author\s*)?ID)\b'
    r'|作者\s*ID|项目编号|基金编号|\bPMID\s*[:：]?\s*\d+'
    r'|\b10\.\d{4,9}/\S+|\b\d{4}-\d{4}-\d{4}-[\dXx]{4}\b', re.I)

def author_sections(body):
    headings = list(re.finditer(r'^(#{1,6})\s+(.+?)\s*$', body, re.M))
    for index, heading in enumerate(headings):
        if not re.search(r'通讯作者|作者简介|学者简介|团队简介', heading[2]):
            continue
        end = next((later.start() for later in headings[index + 1:] if len(later[1]) <= len(heading[1])), len(body))
        yield body[heading.end():end]

def read(path):
    return path.read_text(encoding='utf-8-sig')

def validate(root: Path, config: dict, overview: Path | None = None) -> dict:
    root = root.resolve()
    errors, warnings, contents = [], [], {}
    def error(message):
        errors.append(message)
    def load(name, kind):
        try:
            result = json.loads(read(root / '.paper-workflow' / name))
            if not isinstance(result, kind):
                raise ValueError(f'顶层必须为 {kind.__name__}')
            return result
        except (OSError, UnicodeError, ValueError) as exc:
            error(f'{name}: {exc}')
            return kind()
    def indexed(rows, label):
        result = {}
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get('id'), str) or not row['id']:
                error(f'{label} 记录缺少字符串 id'); continue
            if row['id'] in result:
                error(f'{label} 重复 ID：{row["id"]}')
            result[row['id']] = row
        return result
    def strings(row, key, label):
        value = row.get(key)
        if not isinstance(value, list) or any(not isinstance(x, str) for x in value):
            error(f'{label}.{key} 必须是字符串数组'); return []
        return value
    def pages(value, label):
        if not isinstance(value, list) or any(type(p) is not int or p < 1 for p in value):
            error(f'{label} 页码无效'); return []
        return value
    if not root.is_dir():
        error('论文目录不存在')
    for name in REQUIRED:
        try:
            contents[name] = read(root / name)
            if not contents[name].strip(): error(f'文件为空：{name}')
        except (OSError, UnicodeError) as exc:
            error(f'{name}: {exc}')
    facts, evidence = load('facts.json', dict), load('evidence.json', list)
    mapping, sources = load('page-map.json', dict), load('sources.json', list)
    if facts.get('schema_version') != '5.1':
        error('facts.schema_version 必须为 5.1；其他版本先生成转换预览')
    for key in ('paper', 'files', 'study', 'claims', 'figures', 'limitations', 'external'):
        kind = list if key in ('files', 'claims', 'figures', 'external') else dict
        if not isinstance(facts.get(key), kind): error(f'facts.{key} 必须为 {kind.__name__}')
    anchors = {}
    for pid, page, _ in ANCHOR.findall(contents.get(REQUIRED[0], '')):
        if pid in anchors: error(f'重复段落锚点：{pid}')
        if page == 'null':
            anchors[pid] = None; warnings.append(f'{pid} 无可靠页码')
        elif page.isdigit() and int(page) > 0: anchors[pid] = int(page)
        else: error(f'{pid} 页码无效')
    if not anchors: error('01 缺少有效段落锚点')
    file_info = {}
    for row in facts.get('files', []) if isinstance(facts.get('files'), list) else []:
        if not isinstance(row, dict) or not isinstance(row.get('path'), str):
            error('files 记录缺少 path'); continue
        rel = row['path']; path = (root / rel).resolve()
        if not path.is_relative_to(root): error(f'源文件超出论文目录：{rel}'); continue
        file_info[rel] = row
        if not path.is_file(): error(f'源文件不存在：{rel}')
        elif not re.fullmatch('[a-fA-F0-9]{64}', str(row.get('sha256', ''))): error(f'源文件缺少有效哈希：{rel}')
        else:
            with path.open('rb') as stream: actual = hashlib.file_digest(stream, 'sha256').hexdigest()
            if actual != row['sha256'].lower(): error(f'源文件哈希不一致：{rel}')
    if not file_info: error('files 未登记源文件')
    if any(row.get('role') in ('main', 'supplement') and str(row.get('path', '')).lower().endswith('.pdf') for row in file_info.values()):
        prepared = load('input-preparation.json', dict)
        prepared_files = prepared.get('files', [])
        if prepared.get('mode') != 'completed' or not isinstance(prepared_files, list):
            error('输入转换与命名尚未完成')
        else:
            by_path = {r.get('path'): r for r in prepared_files if isinstance(r, dict)}
            for rel, info in file_info.items():
                if info.get('role') not in ('main', 'supplement'): continue
                row = by_path.get(rel)
                if not row or row.get('sha256') != info.get('sha256'):
                    error('下游源文件未对应统一命名后的输入：' + rel)
                elif row.get('converted') and row.get('conversion_review') != 'pass':
                    error('转换附录尚未逐页核对：' + rel)
    mapped = {}
    for pid, page in anchors.items():
        row = mapping.get(pid)
        if not isinstance(row, dict): error(f'page-map 缺少段落：{pid}'); continue
        ps = pages(row.get('pages'), pid); mapped[pid] = ps
        if page is not None and page not in ps: error(f'{pid} 锚点与映射页码不一致')
        rel = row.get('source_file')
        if not isinstance(rel, str) or rel not in file_info: error(f'{pid} 源文件未登记')
        else:
            maximum = file_info[rel].get('pages')
            if type(maximum) is int and any(p > maximum for p in ps): error(f'{pid} 页码超出源文件范围')
    src = indexed(sources, 'sources'); ev = indexed(evidence, 'evidence')
    cs = indexed(facts.get('claims', []) if isinstance(facts.get('claims'), list) else [], 'claims')
    for sid, row in src.items():
        for key in ('title', 'url', 'source_type', 'retrieved', 'full_text_viewed', 'used_for'):
            if key not in row: error(f'{sid} 缺少 {key}')
        if not re.match(r'^https?://\S+$', str(row.get('url', ''))): error(f'{sid} URL 无效')
        try: date.fromisoformat(str(row.get('retrieved')))
        except ValueError: error(f'{sid} 检索日期无效')
    for eid, row in ev.items():
        if EKEYS - row.keys(): error(f'{eid} 缺少字段：{", ".join(sorted(EKEYS - row.keys()))}')
        if not re.fullmatch(r'E\d{3,}', eid): error(f'证据 ID 无效：{eid}')
        kind = row.get('source_kind')
        if not isinstance(kind, str) or kind not in KINDS: error(f'{eid} source_kind 无效')
        pids = strings(row, 'paragraph_ids', eid)
        for cid in strings(row, 'claim_ids', eid):
            if cid not in cs: error(f'{eid} 引用不存在的主张：{cid}')
        for key in ('figures', 'tables'): strings(row, key, eid)
        ps = pages(row.get('pages'), eid)
        sid = row.get('external_source_id')
        if sid and (not isinstance(sid, str) or sid not in src): error(f'{eid} 外部来源不存在')
        if not pids and not sid: error(f'{eid} 缺少原文或外部来源定位')
        if kind == 'external_context' and not sid: error(f'{eid} 外部语境缺少来源 ID')
        for pid in pids:
            if pid not in anchors: error(f'{eid} 引用不存在的段落：{pid}')
            location = mapping.get(pid)
            if isinstance(location, dict) and row.get('source_file') != location.get('source_file'): error(f'{eid} 源文件与 {pid} 不一致')
        available = {p for pid in pids for p in mapped.get(pid, [])}
        if pids and any(p not in available for p in ps): error(f'{eid} 页码未对应引用段落')
    for cid, row in cs.items():
        for key in ('text', 'strength', 'boundary'):
            if not isinstance(row.get(key), str) or not row[key].strip(): error(f'{cid}.{key} 缺少非空文本')
        if row.get('source_kind') not in ('reported_fact', 'author_interpretation', 'workflow_analysis'):
            error(f'{cid} 主张类型无效')
        refs = strings(row, 'evidence_ids', cid)
        if not refs or any(e not in ev for e in refs): error(f'{cid} 缺少可解析证据')
        if not any(ev[e].get('source_kind') in ('reported_fact', 'author_interpretation') and ev[e].get('paragraph_ids') for e in refs if e in ev): error(f'{cid} 缺少本文证据')
    if not cs: error('未登记核心主张')
    for name, body in contents.items():
        if name == REQUIRED[0]: continue
        refs = EID.findall(body)
        if not refs: error(f'{name} 未引用证据')
        for eid in set(refs):
            if eid not in ev: error(f'{name} 引用不存在的证据：{eid}')
            elif ev[eid].get('source_kind') == 'unverified_lead': error(f'{name} 引用了待核验线索：{eid}')
    front = re.match(r'\A---\s*\n(.*?)\n---\s*(?:\n|$)', contents.get(REQUIRED[-1], ''), re.S)
    for issue in markdown_issues(contents.get(REQUIRED[-1], '')):
        error('05 组会正文：' + issue)
    for section in author_sections(contents.get(REQUIRED[-1], '')):
        if PUBLIC_AUTHOR_ID.search(section):
            error('05 通讯作者介绍含邮箱或身份编号；请将核验信息移入隐藏记录')
    metadata = None
    try:
        metadata = yaml.safe_load(front[1]) if front else None
        if not isinstance(metadata, dict): raise ValueError('缺少有效 YAML 对象')
        if PKEYS - metadata.keys(): error('05 缺少 YAML 字段：' + ', '.join(sorted(PKEYS - metadata.keys())))
        for key in ('authors', 'correspondingAuthors', 'domains', 'tags'):
            if not isinstance(metadata.get(key), list): error(f'05 {key} 必须是数组')
        if metadata.get('type') != 'paper-archive': error('05 type 必须为 paper-archive')
    except (ValueError, yaml.YAMLError) as exc: error(f'05 YAML 无效：{exc}')
    if config.get('word_export', {}).get('enabled'):
        receipt = load('word-export.json', dict)
        checks = receipt.get('checks', {})
        target = Path(str(receipt.get('path') or ''))
        target = target if target.is_absolute() else root / target
        target = target.resolve()
        if not target.is_relative_to(root) or target.suffix.lower() != '.docx' or not target.is_file():
            error('Word 导出文件不存在或超出论文目录')
        else:
            for issue in docx_issues(target):
                error('Word 组会正文：' + issue)
            if hashlib.sha256(target.read_bytes()).hexdigest() != receipt.get('output_sha256'):
                error('Word 文件已变化，需要重新审计')
            if not re.fullmatch(r'\d{8}-文献导读-.+\.docx', target.name):
                error('Word 文件名未采用日期与汇报人格式')
        source = (root / str(receipt.get('source_file') or '')).resolve()
        if not source.is_relative_to(root) or not source.is_file():
            error('Word 源 Markdown 不存在或超出论文目录')
        elif hashlib.sha256(source.read_bytes()).hexdigest() != receipt.get('source_sha256'):
            error('Word 与源 Markdown 不同步')
        if not isinstance(checks, dict) or any(checks.get(k) != 'pass' for k in ['paragraph_coverage', 'template_style', 'visual_audit']):
            error('Word 内容、样式或逐页视觉检查未通过')
        if not receipt.get('renderer') or type(receipt.get('reviewed_pages')) is not int or receipt.get('reviewed_pages', 0) < 1:
            error('Word 缺少渲染方式或逐页审阅记录')
    if isinstance(facts.get('paper'), dict) and isinstance(metadata, dict):
        a, b = facts['paper'].get('doi'), metadata.get('doi')
        if a and b and str(a).lower() != str(b).lower(): error('05 与 facts DOI 不一致')
    vault = Path(config.get('vault_root') or root).resolve(); index = None
    def links(body, label, here):
        nonlocal index
        for link in re.findall(r'\[\[([^\]]+)\]\]', body):
            target = link.replace('\\|', '|').split('|')[0].split('#')[0]
            if not target: continue
            if any(p.exists() or Path(str(p) + '.md').exists() for p in (here / target, vault / target)): continue
            if index is None:
                index = [p.relative_to(vault).as_posix().removesuffix('.md') for p in vault.rglob('*') if p.is_file() and '.trash' not in p.parts] if vault.is_dir() else []
            wanted = target.replace('\\', '/').removesuffix('.md')
            if sum(p == wanted or p.endswith('/' + wanted) for p in index) != 1: error(f'{label} 链接无法唯一定位：{target}')
    for name, body in contents.items(): links(body, name, root)
    if overview:
        try: links(read(overview), overview.name, overview.parent)
        except (OSError, UnicodeError) as exc: error(f'总览：{exc}')
    return {'archive': str(root), 'status': 'fail' if errors else 'pass', 'errors': errors, 'warnings': warnings}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--overview', type=Path)
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    try: result = validate(args.archive, load_config(args.config, args.archive), args.overview)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        result = {'archive': str(args.archive), 'status': 'fail', 'errors': [str(exc)], 'warnings': []}
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else '\n'.join([f'[{result["status"].upper()}] {result["archive"]}', *result['errors'], *result['warnings']]))
    return int(result['status'] == 'fail')

if __name__ == '__main__':
    raise SystemExit(main())
