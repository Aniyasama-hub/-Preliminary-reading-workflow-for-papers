"""Collect the five Markdown files, Word guide and named source PDFs."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
from rename_inputs import build_name
from validate_archive import REQUIRED, validate
from workflow_config import load_config
from presentation_guard import require_clean_markdown, docx_issues

def io_path(path: Path) -> Path:
    value = str(path.resolve())
    if os.name == 'nt' and not value.startswith('\\\\?\\'):
        value = '\\\\?\\UNC\\' + value[2:] if value.startswith('\\\\') else '\\\\?\\' + value
    return Path(value)

def digest(path: Path) -> str:
    with io_path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def read_json(path):
    return json.loads(io_path(path).read_text(encoding='utf-8-sig'))

def delivery_files(archive: Path) -> list[Path]:
    archive = archive.resolve()
    preparation = read_json(archive / '.paper-workflow/input-preparation.json')
    metadata = preparation['metadata']
    rows = preparation['files']
    if not isinstance(rows, list) or sum(row.get('role') == 'main' for row in rows) != 1:
        raise ValueError('输入清单必须包含一份主文')
    if preparation.get('mode') != 'completed':
        raise ValueError('输入文件尚未准备完成')
    supplements = [row for row in rows if row.get('role') == 'supplement']
    selected = [archive / name for name in REQUIRED]
    for row in rows:
        role = row.get('role')
        if role not in ['main', 'supplement']:
            raise ValueError('输入清单含未知文件角色')
        path = (archive / row['path']).resolve()
        if path.parent != archive or path.suffix.lower() not in (['.pdf', '.md'] if role == 'main' else ['.pdf']):
            raise ValueError('主文或附录未放在交付根目录，或文件类型错误')
        name = build_name(str(metadata['journal']), str(metadata['year']), str(metadata['author']),
                          str(metadata['keywords']), str(metadata['title']), path.suffix, role == 'supplement')
        if role == 'supplement' and len(supplements) > 1:
            name = name[:-4] + f'-{supplements.index(row)+1:02d}.pdf'
        if path.name != name:
            raise ValueError('主文或附录不符合命名规范：' + path.name)
        if not io_path(path).is_file() or digest(path) != row.get('sha256'):
            raise ValueError('交付缺少原文文件或内容哈希不符：' + path.name)
        if path.suffix.lower() == '.pdf' and not row.get('converted') and row.get('original_sha256') != row.get('sha256'):
            raise ValueError('改名后的 PDF 内容与原始 PDF 不一致：' + path.name)
        if row.get('converted') and row.get('conversion_review') != 'pass':
            raise ValueError('转换附录尚未核对')
        selected.append(path)
    word = read_json(archive / '.paper-workflow/word-export.json')
    word_path = Path(word['path'])
    if not word_path.is_absolute():
        word_path = archive / word_path
    word_path = word_path.resolve()
    if word_path.parent != archive or word_path.suffix.lower() != '.docx':
        raise ValueError('Word 文件未放在交付根目录')
    if not io_path(word_path).is_file() or digest(word_path) != word.get('output_sha256'):
        raise ValueError('交付缺少 Word 或内容哈希不符')
    selected.append(word_path)
    if any(not io_path(p).is_file() for p in selected):
        raise ValueError('交付文件不完整')
    require_clean_markdown(io_path(archive / REQUIRED[-1]).read_text(encoding='utf-8-sig'))
    problems = docx_issues(io_path(word_path))
    if problems:
        raise ValueError('Word 组会正文：' + '；'.join(problems))
    return selected

def collect(archive: Path, destination: Path) -> dict:
    archive, destination = archive.resolve(), destination.resolve()
    files = delivery_files(archive)
    conflicts = [p.name for p in files if io_path(destination / p.name).exists()
                 and digest(destination / p.name) != digest(p)]
    if conflicts:
        raise ValueError('交付目录存在内容不同的同名文件：' + ', '.join(conflicts))
    io_path(destination).mkdir(parents=True, exist_ok=True)
    records = []
    for source in files:
        target = destination / source.name
        if source != target and not io_path(target).exists():
            shutil.copy2(io_path(source), io_path(target))
        actual = digest(target)
        if actual != digest(source):
            raise ValueError('交付副本校验失败：' + source.name)
        records.append({'name': source.name, 'sha256': actual})
    result = {'directory': str(destination), 'files': records, 'status': 'pass'}
    io_path(archive / '.paper-workflow/delivery.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--config', type=Path)
    args = parser.parse_args()
    try:
        result = validate(args.archive, load_config(args.config, args.archive))
        if result['errors']:
            raise ValueError('档案未通过校验：' + '; '.join(result['errors']))
        print(json.dumps(collect(args.archive, args.output), ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(str(exc))
        return 1

if __name__ == '__main__':
    raise SystemExit(main())
