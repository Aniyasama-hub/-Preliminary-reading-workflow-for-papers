#!/usr/bin/env python3
"""Fetch source-attributed candidate metadata without scraping web pages."""

from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any


def fetch_json(url: str, mailto: str | None, attempts: int = 3) -> dict[str, Any]:
    agent = "paper-workflow-metadata/1.0"
    if mailto:
        agent += f" (mailto:{mailto})"
    request = urllib.request.Request(
        url,
        headers={"User-Agent": agent, "Accept": "application/json"},
    )
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=25) as response:
                return json.load(response)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(2**attempt)
    raise RuntimeError(f"request failed: {url}: {last_error}")


def normalize_doi(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if value.lower().startswith(prefix):
            value = value[len(prefix) :]
            break
    return value.strip().lower() or None


def first_text(value: Any) -> str | None:
    if isinstance(value, list) and value:
        return str(value[0])
    return str(value) if value else None


def crossref_candidate(payload: dict[str, Any]) -> dict[str, Any]:
    item = payload.get("message", {})
    authors = []
    for author in item.get("author", []) or []:
        name = " ".join(part for part in (author.get("given"), author.get("family")) if part)
        authors.append(
            {
                "name": name or None,
                "orcid": author.get("ORCID"),
                "affiliation": [a.get("name") for a in author.get("affiliation", []) if a.get("name")],
            }
        )
    issued = item.get("published-print") or item.get("published-online") or item.get("issued") or {}
    parts = issued.get("date-parts", [[]])
    date_parts = parts[0] if parts else []
    return {
        "doi": normalize_doi(item.get("DOI")),
        "title": first_text(item.get("title")),
        "journal": first_text(item.get("container-title")),
        "year": date_parts[0] if date_parts else None,
        "date_parts": date_parts,
        "type": item.get("type"),
        "authors": authors,
        "publisher": item.get("publisher"),
        "volume": item.get("volume"),
        "issue": item.get("issue"),
        "pages": item.get("page"),
        "funders": item.get("funder", []),
        "url": item.get("URL"),
    }


def openalex_candidate(payload: dict[str, Any]) -> dict[str, Any]:
    authors = []
    for authorship in payload.get("authorships", []) or []:
        author = authorship.get("author") or {}
        institutions = authorship.get("institutions") or []
        authors.append(
            {
                "name": author.get("display_name"),
                "openalex_id": author.get("id"),
                "orcid": author.get("orcid"),
                "institutions": [i.get("display_name") for i in institutions if i.get("display_name")],
                "countries": authorship.get("countries", []),
                "is_corresponding": authorship.get("is_corresponding"),
            }
        )
    source = ((payload.get("primary_location") or {}).get("source") or {})
    return {
        "openalex_id": payload.get("id"),
        "doi": normalize_doi(payload.get("doi")),
        "title": payload.get("display_name") or payload.get("title"),
        "journal": source.get("display_name"),
        "year": payload.get("publication_year"),
        "publication_date": payload.get("publication_date"),
        "authors": authors,
        "topics": [t.get("display_name") for t in payload.get("topics", []) if t.get("display_name")],
        "cited_by_count": payload.get("cited_by_count"),
        "open_access": payload.get("open_access"),
        "retracted": payload.get("is_retracted"),
    }


def europe_pmc_candidate(payload: dict[str, Any]) -> dict[str, Any] | None:
    results = (payload.get("resultList") or {}).get("result") or []
    if not results:
        return None
    item = results[0]
    return {
        "id": item.get("id"),
        "pmid": item.get("pmid"),
        "pmcid": item.get("pmcid"),
        "doi": normalize_doi(item.get("doi")),
        "title": item.get("title"),
        "journal": item.get("journalTitle"),
        "year": item.get("pubYear"),
        "authors_text": item.get("authorString"),
        "is_open_access": item.get("isOpenAccess"),
        "publication_types": item.get("pubTypeList", {}).get("pubType", []),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--doi", help="DOI, URL form accepted")
    group.add_argument("--title", help="Title search when DOI is unknown; result remains a candidate")
    parser.add_argument("--out", type=Path, required=True, help="Output JSON path")
    parser.add_argument("--mailto", default=os.getenv("CROSSREF_MAILTO"))
    parser.add_argument("--openalex-key", default=os.getenv("OPENALEX_API_KEY"))
    args = parser.parse_args()

    doi = normalize_doi(args.doi)
    errors: list[dict[str, str]] = []
    sources: dict[str, Any] = {}

    try:
        if doi:
            url = "https://api.crossref.org/works/" + urllib.parse.quote(doi, safe="")
        else:
            query = urllib.parse.urlencode({"query.bibliographic": args.title, "rows": 1})
            url = "https://api.crossref.org/works?" + query
        crossref_raw = fetch_json(url, args.mailto)
        if not doi:
            items = crossref_raw.get("message", {}).get("items", [])
            if not items:
                raise RuntimeError("Crossref returned no title candidates")
            crossref_raw = {"message": items[0]}
        sources["crossref"] = crossref_candidate(crossref_raw)
        doi = doi or sources["crossref"].get("doi")
    except Exception as exc:  # preserve partial results from independent providers
        errors.append({"source": "crossref", "error": str(exc)})

    if doi:
        try:
            query = urllib.parse.urlencode({"query": f'DOI:"{doi}"', "format": "json", "pageSize": 1})
            epmc_raw = fetch_json("https://www.ebi.ac.uk/europepmc/webservices/rest/search?" + query, args.mailto)
            epmc = europe_pmc_candidate(epmc_raw)
            if epmc:
                sources["europe_pmc"] = epmc
        except Exception as exc:
            errors.append({"source": "europe_pmc", "error": str(exc)})

    if doi and args.openalex_key:
        try:
            identifier = urllib.parse.quote("https://doi.org/" + doi, safe="")
            query = urllib.parse.urlencode({"api_key": args.openalex_key})
            openalex_raw = fetch_json(f"https://api.openalex.org/works/{identifier}?{query}", args.mailto)
            sources["openalex"] = openalex_candidate(openalex_raw)
        except Exception as exc:
            errors.append({"source": "openalex", "error": str(exc)})
    elif doi:
        errors.append({"source": "openalex", "error": "skipped: OPENALEX_API_KEY not configured"})

    preferred = sources.get("crossref") or sources.get("openalex") or sources.get("europe_pmc") or {}
    result = {
        "status": "candidate",
        "retrieved": date.today().isoformat(),
        "query": {"doi": doi, "title": args.title},
        "normalized": preferred,
        "sources": sources,
        "errors": errors,
        "review_required": [
            "confirm DOI/title match",
            "identify corresponding authors from the paper or publisher page",
            "disambiguate authors using ORCID, institution, field, and coauthors",
            "record retrieval date for dynamic metrics",
        ],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(args.out), "sources": list(sources), "errors": errors}, ensure_ascii=False, indent=2))
    return 0 if sources else 2


if __name__ == "__main__":
    raise SystemExit(main())
