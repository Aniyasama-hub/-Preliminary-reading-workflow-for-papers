#!/usr/bin/env python3
"""Plan safe corpus imports and rebuild a source-attributed local catalog."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from datetime import date
from pathlib import Path
from typing import Any


ARTICLE_EXTENSIONS = {".pdf", ".md", ".html", ".htm", ".txt", ".docx"}
FIGURE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".svg"}
MANAGED_EXTENSIONS = ARTICLE_EXTENSIONS | FIGURE_EXTENSIONS


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def kind_for(path: Path) -> str | None:
    suffix = path.suffix.lower()
    if suffix in ARTICLE_EXTENSIONS:
        return "article"
    if suffix in FIGURE_EXTENSIONS:
        return "figure"
    return None


def sidecar_for(path: Path) -> Path:
    return path.with_name(path.name + ".metadata.json")


def load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"sidecar must contain an object: {path}")
    return payload


def managed_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for folder in (root / "articles", root / "figures"):
        if folder.is_dir():
            files.extend(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in MANAGED_EXTENSIONS)
    return sorted(files, key=lambda p: str(p).lower())


def existing_by_hash(root: Path) -> dict[str, Path]:
    return {sha256(path): path for path in managed_files(root)}


def inbox_files(root: Path) -> list[Path]:
    inbox = root / "inbox"
    if not inbox.is_dir():
        return []
    return sorted(
        (p for p in inbox.rglob("*") if p.is_file() and p.suffix.lower() in MANAGED_EXTENSIONS),
        key=lambda p: str(p).lower(),
    )


def import_plan(root: Path) -> list[dict[str, Any]]:
    hashes = existing_by_hash(root)
    rows: list[dict[str, Any]] = []
    for source in inbox_files(root):
        digest = sha256(source)
        kind = kind_for(source)
        destination = root / ("articles" if kind == "article" else "figures") / source.name
        if digest in hashes:
            status = "duplicate"
            destination = hashes[digest]
        elif destination.exists():
            status = "name_conflict"
        else:
            status = "ready"
        rows.append(
            {
                "source": str(source),
                "target": str(destination),
                "kind": kind,
                "sha256": digest,
                "status": status,
                "sidecar": str(sidecar_for(source)) if sidecar_for(source).is_file() else None,
            }
        )
    return rows


def ingest(root: Path, apply: bool) -> int:
    rows = import_plan(root)
    if apply:
        (root / "articles").mkdir(parents=True, exist_ok=True)
        (root / "figures").mkdir(parents=True, exist_ok=True)
        for row in rows:
            if row["status"] != "ready":
                continue
            source = Path(row["source"])
            target = Path(row["target"])
            shutil.copy2(source, target)
            source_sidecar = sidecar_for(source)
            if source_sidecar.is_file():
                shutil.copy2(source_sidecar, sidecar_for(target))
            row["status"] = "copied"
    print(json.dumps({"mode": "apply" if apply else "dry-run", "operations": rows}, ensure_ascii=False, indent=2))
    return 2 if any(row["status"] == "name_conflict" for row in rows) else 0


def load_existing_catalog(path: Path) -> dict[str, dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    if not path.is_file():
        return records
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        item = json.loads(line)
        if not isinstance(item, dict) or not item.get("sha256"):
            raise ValueError(f"invalid catalog record at line {line_no}")
        records[str(item["sha256"])] = item
    return records


def build(root: Path) -> int:
    catalog = root / "catalog.jsonl"
    existing = load_existing_catalog(catalog)
    records: list[dict[str, Any]] = []
    for path in managed_files(root):
        digest = sha256(path)
        previous = existing.get(digest, {})
        record: dict[str, Any] = {
            "id": digest[:16],
            "kind": kind_for(path),
            "path": path.relative_to(root).as_posix(),
            "sha256": digest,
            "title": None,
            "doi": None,
            "authors": [],
            "year": None,
            "journal": None,
            "topics": [],
            "source_url": None,
            "rights": "unknown",
            "verification": "candidate",
            "verified_at": None,
            "cataloged_at": date.today().isoformat(),
        }
        for key, value in previous.items():
            if key not in {"id", "kind", "path", "sha256", "cataloged_at"}:
                record[key] = value
        record.update(load_json(sidecar_for(path)))
        record.update({"id": digest[:16], "kind": kind_for(path), "path": path.relative_to(root).as_posix(), "sha256": digest})
        records.append(record)

    catalog.parent.mkdir(parents=True, exist_ok=True)
    temporary = catalog.with_suffix(".jsonl.tmp")
    temporary.write_text("".join(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n" for item in records), encoding="utf-8")
    temporary.replace(catalog)
    print(json.dumps({"catalog": str(catalog), "records": len(records)}, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    default_root = Path(__file__).resolve().parents[1] / "references" / "domain-corpus"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan", "ingest", "build"))
    parser.add_argument("--corpus", type=Path, default=default_root)
    parser.add_argument("--apply", action="store_true", help="Copy ready inbox files; inbox originals are preserved")
    args = parser.parse_args()
    root = args.corpus.resolve()
    if args.command == "plan":
        print(json.dumps({"corpus": str(root), "operations": import_plan(root)}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "ingest":
        return ingest(root, args.apply)
    return build(root)


if __name__ == "__main__":
    raise SystemExit(main())
