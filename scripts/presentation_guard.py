"""Reject page locators and quick navigation in the group-meeting deliverables."""
from __future__ import annotations
from pathlib import Path
import re
import zipfile
from xml.etree import ElementTree as ET

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
PAGE = re.compile(
    r'第\s*[零〇一二三四五六七八九十百\d]+(?:\s*[-–—至、,，]\s*[零〇一二三四五六七八九十百\d]+)*\s*页'
    r'|\b(?:pages?\b|pp?\.|pp?\s+)\s*[:：]?\s*\d+(?:\s*[-–—,]\s*\d+)*(?!\d)(?!\.\d)'
    r'|(?:PDF\s*)?页码\s*[:：]?\s*\d+'
    r'|(?:原文|正文|附录|PDF)\s*\d+(?:\s*[-–—至]\s*\d+)?\s*页'
    r'|\d+(?:\s*[-–—至]\s*\d+)?\s*页'
    r'|\b(?:page|pages)\s*[:=]\s*(?:\d+|null)|[#?&]page=\d+', re.I)
NAV = re.compile(r'快速导航|快捷导航|阅读导航|返回(?:顶部|目录)|跳转(?:至|到)|\b(?:table\s+of\s+contents|quick\s+navigation|back\s+to\s+top)\b|^\s*(?:#{1,6}\s*)?目录\s*$', re.I | re.M)
LOCATOR = re.compile(r'<!--\s*id:|\b(?:S-)?P-(?:[A-Za-z0-9]+-)+\d+\b|\[[^\]\n]+\]\(#[^)]+\)|\[\[[^\]\n]*#[^\]\n]+\]\]', re.I)
FIELDS = re.compile(r'\b(?:PAGE|NUMPAGES|SECTIONPAGES|PAGEREF|TOC|GOTOBUTTON)\b', re.I)

def text_issues(text: str) -> list[str]:
    problems = []
    if PAGE.search(text): problems.append('含页码或页码定位')
    if NAV.search(text): problems.append('含目录或快速导航')
    if LOCATOR.search(text): problems.append('含段落定位或内部跳转')
    return problems

def markdown_issues(text: str) -> list[str]:
    issues = text_issues(text)
    front = re.match(r'\A\ufeff?---\s*\n(.*?)\n---\s*(?:\n|$)', text, re.S)
    if front and re.search(r'^\s*(?:pages?|page_map|navigation|toc)\s*:', front[1], re.I | re.M):
        issues.append('元数据含页码或导航字段')
    return issues

def docx_issues(path: Path) -> list[str]:
    issues = []
    try:
        with zipfile.ZipFile(path) as package:
            if 'word/document.xml' not in package.namelist():
                issues.append('Word 缺少正文部件')
            for name in package.namelist():
                if not name.startswith('word/') or not name.endswith('.xml') or not re.search(r'(?:document|header\d*|footer\d*|footnotes|endnotes)\.xml$', name):
                    continue
                tree = ET.fromstring(package.read(name))
                text = '\n'.join(''.join(n.text or '' for n in p.iter(W+'t')) for p in tree.iter(W+'p'))
                issues.extend(text_issues(text))
                if re.search(r'(?:header|footer)\d*\.xml$', name) and re.search(r'^\s*[-–—]?\s*\d+\s*[-–—]?\s*$', text):
                    issues.append('页眉页脚含静态页码')
                # Complex field instructions may be split across multiple runs.
                instructions = ''.join(n.text or '' for n in tree.iter(W+'instrText'))
                instructions += ' ' + ' '.join(n.get(W+'instr', '') for n in tree.iter(W+'fldSimple'))
                if FIELDS.search(instructions): issues.append('含页码或目录域')
                if any(n.get(W+'anchor') for n in tree.iter(W+'hyperlink')): issues.append('含内部导航链接')
                if any(re.search(r'\bTOC\d*\b', n.get(W+'val', ''), re.I) for n in tree.iter(W+'pStyle')): issues.append('含目录样式')
                if any((n.get(W+'val', '') or '').lower() == 'table of contents' for n in tree.iter(W+'docPartGallery')): issues.append('含目录内容控件')
    except (OSError, zipfile.BadZipFile, ET.ParseError):
        issues.append('Word 文件无法检查')
    return list(dict.fromkeys(issues))

def require_clean_markdown(text: str) -> None:
    issues = markdown_issues(text)
    if issues:
        raise ValueError('05 组会正文：' + '；'.join(issues) + '；将定位留在隐藏证据层后重新生成')
