#!/usr/bin/env python3
"""Prepare user-provided sources as compact knowledge-base records."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import html
import json
import re
import shutil
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable
from workflow_config import load_config


TEXT_EXTENSIONS = {".md", ".txt", ".html", ".htm", ".pdf", ".docx"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".svg"}
SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | IMAGE_EXTENSIONS


class PlainTextHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        value = data.strip()
        if value:
            self.parts.append(value)


@dataclass
class Block:
    anchor: str
    text: str


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def collect_inputs(paths: Iterable[Path]) -> list[Path]:
    files: list[Path] = []
    for path in paths:
        path = path.resolve()
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
            files.append(path)
        elif path.is_dir():
            files.extend(p for p in path.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS)
        elif not path.exists():
            raise FileNotFoundError(path)
    return sorted(set(files), key=lambda item: str(item).lower())


def paragraph_blocks(text: str) -> list[Block]:
    parts = [re.sub(r"\s+", " ", part).strip() for part in re.split(r"\n\s*\n", text)]
    return [Block(f"p-{index:04d}", part) for index, part in enumerate(parts, 1) if part]


def extract_blocks(path: Path) -> tuple[list[Block], str]:
    suffix = path.suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return [], "image"
    if suffix in {".md", ".txt"}:
        return paragraph_blocks(path.read_text(encoding="utf-8", errors="replace")), "text"
    if suffix in {".html", ".htm"}:
        parser = PlainTextHTMLParser()
        parser.feed(path.read_text(encoding="utf-8", errors="replace"))
        return paragraph_blocks("\n\n".join(parser.parts)), "html"
    if suffix == ".docx":
        try:
            from docx import Document
        except ImportError as exc:
            raise RuntimeError("DOCX extraction requires python-docx") from exc
        document = Document(path)
        return [Block(f"p-{index:04d}", text) for index, paragraph in enumerate(document.paragraphs, 1) if (text := paragraph.text.strip())], "docx"
    if suffix == ".pdf":
        try:
            import fitz
        except ImportError as exc:
            raise RuntimeError("PDF extraction requires PyMuPDF; use MinerU and ingest its Markdown when unavailable") from exc
        blocks: list[Block] = []
        with fitz.open(path) as document:
            for page_number, page in enumerate(document, 1):
                text = page.get_text("text").strip()
                if text:
                    blocks.append(Block(f"page-{page_number:04d}", text))
        return blocks, "pdf"
    return [], "unknown"


def split_chunks(blocks: list[Block], limit: int, overlap: int) -> list[dict[str, object]]:
    chunks: list[dict[str, object]] = []
    for block in blocks:
        if len(block.text) <= limit:
            chunks.append({"anchor": block.anchor, "part": 1, "text": block.text})
            continue
        step = max(1, limit - overlap)
        for part, start in enumerate(range(0, len(block.text), step), 1):
            piece = block.text[start : start + limit].strip()
            if piece:
                chunks.append({"anchor": block.anchor, "part": part, "text": piece})
            if start + limit >= len(block.text):
                break
    return chunks


def read_catalog(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    rows = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            item = json.loads(line)
            if not isinstance(item, dict):
                raise ValueError(f"invalid catalog row {line_number}")
            rows.append(item)
    return rows


def write_catalog(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    rows.sort(key=lambda item: str(item.get("id", "")))
    temporary.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows), encoding="utf-8")
    temporary.replace(path)


def safe_yaml(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def card_text(record: dict[str, object], excerpt: str) -> str:
    topics = record.get("topics") or []
    topic_line = "[" + ", ".join(safe_yaml(str(topic)) for topic in topics) + "]"
    return f"""---
id: {record['id']}
status: candidate
title: {safe_yaml(str(record['title']))}
source_file: {safe_yaml(str(record['source_file']))}
sha256: {record['sha256']}
doi: {safe_yaml(str(record.get('doi') or ''))}
topics: {topic_line}
created_at: {record['created_at']}
---

# {record['title']}

## 资料身份与适用范围

待 agent 核验题目、作者、期刊、年份、DOI、资料类型和可用于比较的问题。本卡只保存紧凑知识，完整原文以 source_id `{record['id']}` 对应的原件与压缩文本块为准。

## 可复用结论

待 agent 从原文和原图中提炼。每项结论写明页码、段落锚点或 Figure，不复制摘要和全文。

## 证据边界与反例

当前状态为 candidate。待区分直接报告、作者解释、视觉观察、相似论文语境和工作流推断；无法核验的内容不得晋级。

## 检索词与关联资料

初始主题：{', '.join(str(topic) for topic in topics) or '待补充'}。原文预览：{excerpt or '该资料无可提取文本，需直接查看原图或原文件。'}
"""


def prepare_one(path: Path, library: Path, args: argparse.Namespace, apply: bool) -> dict[str, object]:
    digest = file_hash(path)
    record_id = digest[:16]
    existing = {str(row.get("sha256")): row for row in read_catalog(library / "catalog.jsonl")}
    if digest in existing:
        return {"input": str(path), "id": existing[digest].get("id"), "status": "duplicate"}
    blocks, extraction = extract_blocks(path)
    chunks = split_chunks(blocks, args.chunk_chars, args.chunk_overlap)
    raw_target = library / "raw" / record_id / path.name
    source_value = raw_target.relative_to(library).as_posix() if args.raw_mode == "copy" else str(path)
    card_target = library / "cards" / f"{record_id}.md"
    chunks_target = library / "chunks" / f"{record_id}.jsonl.gz"
    record: dict[str, object] = {
        "id": record_id,
        "sha256": digest,
        "status": "candidate",
        "kind": "image" if path.suffix.lower() in IMAGE_EXTENSIONS else "document",
        "title": args.title or path.stem,
        "doi": args.doi,
        "topics": args.topic,
        "source_url": args.source_url,
        "rights": args.rights,
        "source_file": source_value,
        "storage": args.raw_mode,
        "card": card_target.relative_to(library).as_posix(),
        "chunks": chunks_target.relative_to(library).as_posix() if chunks else None,
        "extraction": extraction,
        "chunk_count": len(chunks),
        "created_at": date.today().isoformat(),
    }
    result = {"input": str(path), "record": record, "status": "ready"}
    if not apply:
        return result
    card_target.parent.mkdir(parents=True, exist_ok=True)
    chunks_target.parent.mkdir(parents=True, exist_ok=True)
    if args.raw_mode == "copy":
        raw_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, raw_target)
    if chunks:
        with gzip.open(chunks_target, "wt", encoding="utf-8") as stream:
            for index, chunk in enumerate(chunks, 1):
                stream.write(json.dumps({"source_id": record_id, "chunk_id": f"{record_id}-{index:05d}", **chunk}, ensure_ascii=False) + "\n")
    excerpt = re.sub(r"\s+", " ", str(chunks[0]["text"]))[:320] if chunks else ""
    card_target.write_text(card_text(record, html.escape(excerpt)), encoding="utf-8")
    rows = read_catalog(library / "catalog.jsonl")
    rows.append(record)
    write_catalog(library / "catalog.jsonl", rows)
    queue = library / "review-queue.jsonl"
    with queue.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"id": record_id, "reason": "new_candidate", "created_at": record["created_at"]}, ensure_ascii=False) + "\n")
    result["status"] = "created"
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--input", type=Path, action="append", required=True)
    parser.add_argument("--title")
    parser.add_argument("--doi")
    parser.add_argument("--topic", action="append", default=[])
    parser.add_argument("--source-url")
    parser.add_argument("--rights", default="unknown")
    parser.add_argument("--raw-mode", choices=("copy", "reference"))
    parser.add_argument("--chunk-chars", type=int)
    parser.add_argument("--chunk-overlap", type=int)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    config = load_config(args.config, args.input[0].resolve().parent)
    args.library = args.library or config.get('knowledge_root')
    if not args.library:
        parser.error('请指定 --library 或配置 knowledge_root')
    args.library = Path(args.library)
    args.raw_mode = args.raw_mode or config['knowledge']['raw_mode']
    args.chunk_chars = args.chunk_chars if args.chunk_chars is not None else config['knowledge']['chunk_chars']
    args.chunk_overlap = args.chunk_overlap if args.chunk_overlap is not None else config['knowledge']['chunk_overlap_chars']
    if args.chunk_chars < 200 or not 0 <= args.chunk_overlap < args.chunk_chars:
        parser.error("chunk sizes are invalid")
    library = args.library.resolve()
    if library.is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error('知识库必须位于技能目录之外')
    files = collect_inputs(args.input)
    results = [prepare_one(path, library, args, args.apply) for path in files]
    print(json.dumps({"mode": "apply" if args.apply else "dry-run", "library": str(library), "results": results}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
