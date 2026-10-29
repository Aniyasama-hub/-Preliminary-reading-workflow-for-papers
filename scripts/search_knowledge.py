#!/usr/bin/env python3
"""Search compact cards and compressed source chunks without loading a corpus wholesale."""

from __future__ import annotations

import argparse
import gzip
import json
import re
from pathlib import Path
from workflow_config import load_config


STATUS_WEIGHT = {"verified": 1.25, "reviewed": 1.1, "candidate": 1.0, "superseded": 0.2}


def terms(text: str) -> set[str]:
    lowered = text.lower()
    latin = set(re.findall(r"[a-z0-9][a-z0-9+._-]{1,}", lowered))
    chinese_runs = re.findall(r"[\u4e00-\u9fff]+", lowered)
    chinese = {run for run in chinese_runs if len(run) <= 8}
    for run in chinese_runs:
        chinese.update(run[index : index + 2] for index in range(max(0, len(run) - 1)))
    return latin | chinese


def overlap_score(query: set[str], text: str) -> float:
    if not query:
        return 0.0
    found = terms(text)
    return sum(2.0 if len(term) > 2 else 1.0 for term in query & found) / len(query)


def read_catalog(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        raise FileNotFoundError(path)
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def read_chunks(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--query", required=True)
    parser.add_argument("--top", type=int, default=6)
    parser.add_argument("--chunks", type=int, default=2)
    args = parser.parse_args()
    config = load_config(args.config)
    args.library = args.library or config.get('knowledge_root')
    if not args.library:
        parser.error('请指定 --library 或配置 knowledge_root')
    args.library = Path(args.library)
    if args.top < 1 or args.chunks < 0:
        parser.error('--top 必须大于 0，--chunks 不得小于 0')
    library = args.library.resolve()
    query = terms(args.query)
    results = []
    for record in read_catalog(library / "catalog.jsonl"):
        if record.get('status') == 'superseded':
            continue
        card_path = library / str(record.get("card") or "")
        card = card_path.read_text(encoding="utf-8", errors="replace") if card_path.is_file() else ""
        metadata = " ".join(
            [
                str(record.get("title") or ""),
                " ".join(str(item) for item in record.get("topics") or []),
                str(record.get("doi") or ""),
            ]
        )
        card_score = overlap_score(query, metadata) * 2.0 + overlap_score(query, card)
        chunk_hits = []
        chunks_value = record.get("chunks")
        if chunks_value:
            for chunk in read_chunks(library / str(chunks_value)):
                score = overlap_score(query, str(chunk.get("text") or ""))
                if score:
                    chunk_hits.append(
                        {
                            "score": round(score, 3),
                            "chunk_id": chunk.get("chunk_id"),
                            "anchor": chunk.get("anchor"),
                            "text": re.sub(r"\s+", " ", str(chunk.get("text") or ""))[:360],
                        }
                    )
        chunk_hits.sort(key=lambda item: float(item["score"]), reverse=True)
        score = (card_score + sum(float(item["score"]) for item in chunk_hits[: args.chunks])) * STATUS_WEIGHT.get(
            str(record.get("status")), 1.0
        )
        if score:
            results.append(
                {
                    "id": record.get("id"),
                    "title": record.get("title"),
                    "status": record.get("status"),
                    "score": round(score, 3),
                    "card": record.get("card"),
                    "source_file": record.get("source_file"),
                    "matches": chunk_hits[: args.chunks],
                }
            )
    results.sort(key=lambda item: float(item["score"]), reverse=True)
    print(json.dumps({"query": args.query, "results": results[: args.top]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
