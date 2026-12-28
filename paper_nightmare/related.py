"""Search for related work in OpenAlex, Semantic Scholar and arXiv."""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

import httpx
from rapidfuzz import fuzz

AGENT = {"User-Agent": "paper-nightmare/0.1 (open-source research tool)"}


def _openalex(client: httpx.Client, query: str, until: str) -> list[dict]:
    data = client.get("https://api.openalex.org/works", params={
        "search": query, "per-page": 8, "filter": f"to_publication_date:{until}",
        "select": "title,publication_date,doi,abstract_inverted_index,cited_by_count"}).raise_for_status().json()
    found = []
    for work in data.get("results", []):
        words = sorted((i, w) for w, places in (work.get("abstract_inverted_index") or {}).items() for i in places)
        found.append({"title": work.get("title") or "", "date": work.get("publication_date") or "",
                      "url": work.get("doi") or "", "abstract": " ".join(w for _, w in words)})
    return found


def _semantic_scholar(client: httpx.Client, query: str, until: str) -> list[dict]:
    key = os.environ.get("SEMANTIC_SCHOLAR_API_KEY")
    data = client.get("https://api.semanticscholar.org/graph/v1/paper/search", headers={"x-api-key": key} if key else {}, params={
        "query": query, "limit": 8, "publicationDateOrYear": f":{until}",
        "fields": "title,abstract,publicationDate,year,url"}).raise_for_status().json()
    return [{"title": p.get("title") or "", "date": p.get("publicationDate") or str(p.get("year") or ""),
             "url": p.get("url") or "", "abstract": p.get("abstract") or ""} for p in data.get("data", [])]


def _arxiv(client: httpx.Client, query: str, until: str) -> list[dict]:
    words = " AND ".join(f"all:{w}" for w in re.findall(r"[\w-]{3,}", query)[:6])
    text = client.get("https://export.arxiv.org/api/query",
                      params={"search_query": words, "max_results": 8}).raise_for_status().text
    space = {"a": "http://www.w3.org/2005/Atom"}
    found = []
    for entry in ET.fromstring(text).findall("a:entry", space):
        def get(tag, entry=entry):
            return re.sub(r"\s+", " ", entry.findtext(f"a:{tag}", "", space)).strip()
        if get("published")[:10] <= until:
            found.append({"title": get("title"), "date": get("published")[:10], "url": get("id"),
                          "abstract": get("summary")})
    return found


def discreet(queries: list[str], title: str) -> list[str]:
    """Keep only short queries that do not repeat five words in a row from the title: a draft may be secret."""
    words = re.findall(r"\w+", title.lower())
    runs = {" ".join(words[i : i + 5]) for i in range(len(words) - 4)}
    return [q for q in queries if len(q.split()) <= 10 and not any(run in " ".join(re.findall(r"\w+", q.lower())) for run in runs)]


SOURCES = {"OpenAlex": _openalex, "Semantic Scholar": _semantic_scholar, "arXiv": _arxiv}


def search(queries: list[str], own_title: str, until: str, limit: int = 30) -> tuple[list[dict], dict[str, int]]:
    """Return the papers found (without the paper itself) and how many answers each source gave."""
    answers = {name: 0 for name in SOURCES}
    with httpx.Client(timeout=20, headers=AGENT, follow_redirects=True) as client:
        def one(job):
            name, query = job
            try:
                return name, SOURCES[name](client, query, until)
            except (httpx.HTTPError, ValueError, ET.ParseError):
                return name, None

        def one_source(name):  # one request at a time for each source
            return [one((name, q)) for q in queries]

        with ThreadPoolExecutor(len(SOURCES)) as pool:
            results = [r for group in pool.map(one_source, SOURCES) for r in group]
    ranked: dict[str, dict] = {}
    for name, papers in results:
        if papers is None:
            continue
        answers[name] += 1
        for rank, paper in enumerate(papers):
            title = re.sub(r"\W+", " ", paper["title"].lower()).strip()
            if len(title) < 8 or "openreview.net" in paper["url"]:
                continue
            if fuzz.ratio(title, re.sub(r"\W+", " ", own_title.lower()).strip()) > 88:
                continue  # the paper itself, for example its arXiv version
            entry = ranked.setdefault(title, {**paper, "score": 0.0})
            entry["score"] += 1 / (rank + 3)
            if len(paper["abstract"]) > len(entry["abstract"]):
                entry["abstract"] = paper["abstract"]
    best = sorted(ranked.values(), key=lambda p: -p["score"])[:limit]
    for paper in best:
        paper.pop("score")
        paper["abstract"] = paper["abstract"][:900]
    return best, answers
