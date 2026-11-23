from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timezone
from typing import Any

import requests
from bs4 import BeautifulSoup

from .net import HttpClient
from .store import dump_json

LOG = logging.getLogger(__name__)


def site_urls(client: HttpClient) -> dict[str, str]:
    data = client.json("https://meta.wikimedia.org/w/api.php", params={
        "action": "sitematrix", "format": "json", "maxlag": 5,
    })
    result: dict[str, str] = {}
    for group in data.get("sitematrix", {}).values():
        if not isinstance(group, dict):
            continue
        for site in group.get("site", []):
            if site.get("code") == "wiki" and site.get("url"):
                key = group.get("code", "").replace("-", "_") + "wiki"
                result[key] = site["url"].replace("http://", "https://")
    # sitematrix ne couvre pas toujours les identifiants historiques de site.
    result.update({"enwiki": "https://en.wikipedia.org", "frwiki": "https://fr.wikipedia.org",
                   "simplewiki": "https://simple.wikipedia.org"})
    return result


def extract_lead(html: str) -> str | None:
    soup = BeautifulSoup(html, "lxml")
    for element in soup.select("table, .infobox, .hatnote, .metadata, .mw-empty-elt, sup.reference, style"):
        element.decompose()
    paragraphs: list[str] = []
    for paragraph in soup.select(".mw-parser-output > p, .mw-parser-output > div > p, body > p"):
        value = paragraph.get_text(" ", strip=True)
        if len(value) >= 40:
            paragraphs.append(" ".join(value.split()))
        if len(paragraphs) == 2:
            break
    return "\n\n".join(paragraphs) if paragraphs else None


def wiki_rights(client: HttpClient, base: str, cache: dict[str, dict[str, str]]) -> dict[str, str]:
    if base not in cache:
        data = client.json(base + "/w/api.php", params={
            "action": "query", "meta": "siteinfo", "siprop": "rightsinfo",
            "format": "json", "maxlag": 5,
        })
        rights = data.get("query", {}).get("rightsinfo", {})
        cache[base] = {"nom": rights.get("text", ""), "url": rights.get("url", "")}
        if not cache[base]["url"]:
            raise ValueError(f"Licence non indiquée par {base}")
    return cache[base]


def enrich_synopses(db: sqlite3.Connection, client: HttpClient,
                    *, limit: int = 10_000, max_pages: int | None = None) -> dict[str, int]:
    sites = site_urls(client)
    rights: dict[str, dict[str, str]] = {}
    query = """SELECT t.id,t.wikidata_json,t.wiki_json FROM title t
               LEFT JOIN rating r ON r.imdb_id=t.imdb_id
               WHERE t.poster_file IS NOT NULL
               ORDER BY COALESCE(r.votes,0) DESC,t.sitelinks_count DESC,t.id LIMIT ?"""
    selected = db.execute(query, (limit,)).fetchall()
    counts = {"titles": 0, "pages": 0, "synopses": 0}
    for qid, wikidata_json, previous_json in selected:
        wikidata = json.loads(wikidata_json)
        previous = json.loads(previous_json) if previous_json else {}
        for site, page_title in wikidata["pages_wikipedia"].items():
            if site in previous:
                continue
            base = sites.get(site)
            if not base:
                continue
            try:
                data = client.json(base + "/w/api.php", params={
                    "action": "parse", "page": page_title, "section": "0",
                    "prop": "text|revid", "format": "json", "formatversion": 2,
                    "redirects": 1, "maxlag": 5,
                })
                if "error" in data:
                    continue
                parsed = data["parse"]
                revision = parsed.get("revid")
                if not isinstance(revision, int) or revision <= 0:
                    continue
                text = extract_lead(parsed.get("text", ""))
                if text:
                    previous[site] = {
                        "texte": text,
                        "source": base + "/wiki/" + requests.utils.quote(page_title.replace(" ", "_"), safe="()"),
                        "revision": revision,
                        "source_revision": base + "/w/index.php?oldid=" + str(revision),
                        "licence": wiki_rights(client, base, rights),
                    }
                    counts["synopses"] += 1
                counts["pages"] += 1
            except (requests.RequestException, KeyError, ValueError) as error:
                LOG.warning("Page Wikipédia %s/%s ignorée : %s", site, page_title, error)
                continue
            db.execute("UPDATE title SET wiki_json=?,wiki_at=? WHERE id=?",
                       (dump_json(previous), datetime.now(timezone.utc).isoformat(), qid))
            db.commit()
            if max_pages and counts["pages"] >= max_pages:
                counts["titles"] += 1
                return counts
        counts["titles"] += 1
        if counts["titles"] % 100 == 0:
            LOG.info("Wikipédia : %s fiches, %s résumés", counts["titles"], counts["synopses"])
    return counts
