"""Format the fifth Markdown deliverable as a reference-derived reading guide."""
from __future__ import annotations
import argparse
import copy
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import re
import zipfile
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from presentation_guard import require_clean_markdown, docx_issues

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
XML = '{http://www.w3.org/XML/1998/namespace}'
MC = '{http://schemas.openxmlformats.org/markup-compatibility/2006}'
ET.register_namespace('w', W[1:-1])
SKILL = Path(__file__).resolve().parents[1]
FIXED = SKILL / 'references/fixed'
SECTION_KEYS = ['scientific_question', 'design', 'innovation', 'evidence', 'reflection', 'authors']
PRIVATE = re.compile(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|\b(?:ORCID|ResearcherID|PMID)\b|\b10\.\d{4,9}/\S+|\b\d{4}-\d{4}-\d{4}-[\dXx]{4}\b|作者\s*ID|项目编号|基金编号', re.I)

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def plain(value: str) -> str:
    value = re.sub(r'<!--.*?-->', '', value, flags=re.S)
    value = re.sub(r'\[E\d{3,}\]', '', value)
    value = re.sub(r'\[([^\]]+)\]\([^\n)]+\)', r'\1', value)
    value = re.sub(r'\[\[([^\]|]+)\|([^\]]+)\]\]', r'\2', value)
    value = re.sub(r'\[\[([^\]]+)\]\]', r'\1', value)
    value = value.replace('**', '').replace('`', '')
    return re.sub(r'[ \t]+', ' ', value).strip()

def paragraphs(markdown: str, paper_title: str = '') -> list[dict]:
    body = re.sub(r'\A\ufeff?---\s*\n.*?\n---\s*(?:\n|$)', '', markdown, count=1, flags=re.S)
    body = re.sub(r'^#{1,6}\s+.*$', '', body, flags=re.M)
    result = []
    for block in re.split(r'\n\s*\n', body):
        text = plain(block)
        if not text or text == paper_title:
            continue
        if re.search(r'^\s*(?:\||[-*+]\s|\d+[.)、]\s*)', block, re.M):
            raise ValueError('第五份 Markdown 含表格或列表；先改成完整自然段')
        result.append({'id': f'P{len(result)+1:04d}', 'text': text})
    return result

def today(zone: str) -> str:
    try:
        tz = ZoneInfo(zone)
    except ZoneInfoNotFoundError:
        if zone != 'Asia/Shanghai':
            raise ValueError('时区数据不可用；安装 tzdata 或使用 Asia/Shanghai')
        tz = timezone(timedelta(hours=8))
    return datetime.now(tz).strftime('%Y%m%d')

def source_file(archive: Path) -> Path:
    named = archive / '05.文献轮讲归档.md'
    if named.is_file():
        return named
    raise ValueError('未找到 05.文献轮讲归档.md')

def inspect_source(source: Path, title_en: str = '') -> dict:
    raw = source.read_bytes()
    require_clean_markdown(raw.decode('utf-8-sig'))
    return {'source_sha256': sha(raw), 'source_file': source.name,
            'paragraphs': paragraphs(raw.decode('utf-8-sig'), title_en)}

def validate_plan(plan: dict, snapshot: dict) -> dict[str, list[str]]:
    if plan.get('source_sha256') != snapshot['source_sha256']:
        raise ValueError('Word 分配方案与第五份 Markdown 哈希不符；请重新分配段落')
    sections = plan.get('sections')
    if not isinstance(sections, dict) or set(sections) != set(SECTION_KEYS):
        raise ValueError('Word 分配方案必须包含模板的六个栏目')
    seen = []
    for key in SECTION_KEYS:
        ids = sections[key]
        if not isinstance(ids, list) or not ids or any(not isinstance(p, str) for p in ids):
            raise ValueError('每个栏目必须分配已存在的完整段落：' + key)
        seen.extend(ids)
    expected = [p['id'] for p in snapshot['paragraphs']]
    if len(seen) != len(set(seen)) or set(seen) != set(expected):
        raise ValueError('Word 段落必须覆盖全部归档正文，不遗漏、不重复、不新增')
    for ids in sections.values():
        if ids != sorted(ids, key=expected.index):
            raise ValueError('同一栏目内必须保留源段落顺序')
    return sections

def replace_paragraph(prototype, value: str):
    p = copy.deepcopy(prototype)
    pp = p.find(W+'pPr')
    old_run = p.find(W+'r')
    rp = old_run.find(W+'rPr') if old_run is not None else None
    for node in list(p):
        if node is not pp:
            p.remove(node)
    r = ET.SubElement(p, W+'r')
    if rp is not None:
        r.append(copy.deepcopy(rp))
    t = ET.SubElement(r, W+'t'); t.set(XML+'space', 'preserve'); t.text = value
    return p

def build(source: Path, plan: dict, metadata: dict, settings: dict, output_dir: Path,
          *, date: str | None = None, overwrite: bool = False) -> dict:
    title_zh = str(metadata.get('title') or '').strip()
    title_en = str(metadata.get('paperTitle') or '').strip()
    presenter = str(settings.get('presenter') or '').strip()
    if not title_zh or not title_en or not presenter:
        raise ValueError('生成前补全论文中英文标题及汇报人 word_export.presenter')
    if any(c in presenter for c in '<>:"/\\|?*') or presenter in ['.', '..']:
        raise ValueError('汇报人姓名含文件名非法字符')
    snapshot = inspect_source(source, title_en)
    assignments = validate_plan(plan, snapshot)
    by_id = {p['id']: p['text'] for p in snapshot['paragraphs']}
    if PRIVATE.search('\n'.join(by_id[pid] for pid in assignments['authors'])):
        raise ValueError('通讯作者段落含邮箱或身份编号；先修订 Markdown')
    stamp = date or today(str(settings.get('timezone') or 'Asia/Shanghai'))
    if not re.fullmatch(r'\d{8}', stamp):
        raise ValueError('日期必须为 YYYYMMDD')
    datetime.strptime(stamp, '%Y%m%d')
    output_dir = output_dir.resolve()
    destination = output_dir / f'{stamp}-文献导读-{presenter}.docx'
    if destination.exists() and not overwrite:
        raise ValueError('Word 文件已存在；核对后使用 --overwrite，不覆盖人工修订')
    template = FIXED / 'reading-template.docx'
    profile = json.loads((FIXED/'reading-style.json').read_text(encoding='utf-8'))
    with zipfile.ZipFile(template) as z:
        parts = {name: z.read(name) for name in z.namelist()}
    doc = ET.fromstring(parts['word/document.xml']); body = doc.find(W+'body')
    for par in list(body):
        text = ''.join(n.text or '' for n in par.iter(W+'t'))
        if text in ['{{title_zh}}', '{{title_en}}']:
            body.insert(list(body).index(par), replace_paragraph(par, title_zh if text == '{{title_zh}}' else title_en)); body.remove(par)
        elif text.startswith('{{') and text.endswith('}}'):
            key = text[2:-2]
            if key not in assignments: raise ValueError('未知模板占位符：' + key)
            pos = list(body).index(par)
            for pid in assignments[key]:
                body.insert(pos, replace_paragraph(par, by_id[pid])); pos += 1
            body.remove(par)
    doc.attrib.pop(MC+'Ignorable', None)
    parts['word/document.xml'] = ET.tostring(doc, encoding='utf-8', xml_declaration=True)
    # Check template content and fields before writing the destination.
    import io
    staged = io.BytesIO()
    with zipfile.ZipFile(staged, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items(): z.writestr(name, data)
    staged.seek(0)
    problems = docx_issues(staged)
    if problems:
        raise ValueError('Word 模板：' + '；'.join(problems))
    output_dir.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(staged.getvalue())
    return {'path': str(destination), 'source_file': source.name, 'source_sha256': snapshot['source_sha256'],
            'template_sha256': sha(template.read_bytes()), 'output_sha256': sha(destination.read_bytes()),
            'paragraph_count': len(by_id), 'section_count': len(profile['sections']),
            'date': stamp, 'timezone': settings.get('timezone', 'Asia/Shanghai'),
            'checks': {'paragraph_coverage': 'pass', 'template_style': 'pass', 'visual_audit': 'pending'}}

def main():
    from workflow_config import load_config
    import yaml
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive',type=Path)
    parser.add_argument('--config',type=Path)
    parser.add_argument('--plan',type=Path)
    parser.add_argument('--inspect',action='store_true')
    parser.add_argument('--overwrite',action='store_true')
    args=parser.parse_args()
    try:
        cfg=load_config(args.config,args.archive); settings=cfg.get('word_export',{})
        source=source_file(args.archive)
        raw=source.read_text(encoding='utf-8-sig'); front=re.match(r'\A---\s*\n(.*?)\n---\s*(?:\n|$)',raw,re.S)
        metadata=yaml.safe_load(front[1]) if front else None
        if not isinstance(metadata,dict): raise ValueError('第五份归档缺少有效元数据')
        if args.inspect:
            print(json.dumps(inspect_source(source,metadata.get('paperTitle','')),ensure_ascii=False,indent=2));return 0
        plan=args.plan or args.archive/'.paper-workflow/word-plan.json'
        result=build(source,json.loads(plan.read_text(encoding='utf-8-sig')),metadata,settings,args.archive,overwrite=args.overwrite)
        receipt=args.archive/'.paper-workflow/word-export.json';receipt.parent.mkdir(parents=True,exist_ok=True)
        receipt.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(result,ensure_ascii=False,indent=2));return 0
    except (OSError,ValueError,KeyError,TypeError,yaml.YAMLError,zipfile.BadZipFile) as exc:
        print(str(exc));return 1

if __name__=='__main__':
    raise SystemExit(main())
