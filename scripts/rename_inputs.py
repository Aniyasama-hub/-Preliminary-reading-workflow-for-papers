#!/usr/bin/env python3
"""Preview or apply paper/SI filenames required by paper-workflow."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


INVALID = re.compile(r'[<>:"/\\|?*]+')
SPACES = re.compile(r"\s+")


def clean(value: str) -> str:
    value = INVALID.sub(" ", value)
    value = SPACES.sub(" ", value).strip(" .")
    if not value:
        raise ValueError("文件名字段清理后为空")
    return value


def build_name(journal: str, year: str, author: str, keywords: str, title: str, suffix: str, si: bool) -> str:
    fields = [clean(journal), clean(year), clean(author), clean(keywords), clean(title)]
    stem = " ".join(fields) + ("-SI" if si else "")
    return stem + suffix.lower()


def planned(source: Path, target: Path) -> dict[str, str]:
    return {"source": str(source), "target": str(target), "status": "unchanged" if source == target else "rename"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("main", type=Path, help="主文 PDF/Markdown")
    parser.add_argument("--si", type=Path, help="补充材料")
    parser.add_argument("--journal", required=True)
    parser.add_argument("--year", required=True)
    parser.add_argument("--author", required=True, help="第一作者")
    parser.add_argument("--keywords", required=True, help="1–3 个中文短语")
    parser.add_argument("--title", required=True, help="正式文章题目")
    parser.add_argument("--apply", action="store_true", help="执行改名；默认只预览")
    args = parser.parse_args()

    sources = [args.main] + ([args.si] if args.si else [])
    for source in sources:
        if source is None or not source.is_file():
            parser.error(f"文件不存在：{source}")

    if args.si and args.si.suffix.lower() != ".pdf":
        parser.error("附录须先用 prepare_inputs.py 转成 PDF 并核对")

    main_target = args.main.with_name(build_name(args.journal, args.year, args.author, args.keywords, args.title, args.main.suffix, False))
    pairs = [(args.main, main_target)]
    if args.si:
        si_target = args.si.with_name(build_name(args.journal, args.year, args.author, args.keywords, args.title, args.si.suffix, True))
        pairs.append((args.si, si_target))

    source_set = {source.resolve() for source, _ in pairs}
    conflicts = [str(target) for source, target in pairs if target.exists() and target.resolve() not in source_set and target.resolve() != source.resolve()]
    result = {"mode": "apply" if args.apply else "dry-run", "operations": [planned(source, target) for source, target in pairs], "conflicts": conflicts}
    print(json.dumps(result, ensure_ascii=False, indent=2))

    if conflicts:
        return 2
    if not args.apply:
        return 0

    for source, target in pairs:
        if source != target:
            source.rename(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
