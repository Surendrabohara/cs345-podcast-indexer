"""Track 1: Azure AI Search. One search document per timed segment.

Gives what the local keyword search cannot: ranked full-text search, filters by person and topic,
and facet counts. The JSON files in data/episodes/ stay the source of truth, so the index can be rebuilt.
"""
import time

from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    SearchableField, SearchFieldDataType, SimpleField, SearchField, SearchIndex,
)

from .config import settings
from .telemetry import record_search_latency, tracer

INDEX_NAME = "podcast-segments"


def is_configured() -> bool:
    return bool(settings.search_endpoint and settings.search_key)


def _cred():
    return AzureKeyCredential(settings.search_key)


def _index_client() -> SearchIndexClient:
    return SearchIndexClient(settings.search_endpoint, _cred())


def _search_client() -> SearchClient:
    return SearchClient(settings.search_endpoint, INDEX_NAME, _cred())


def build_index() -> SearchIndex:
    string_list = SearchFieldDataType.Collection(SearchFieldDataType.String)
    fields = [
        SimpleField(name="id", type=SearchFieldDataType.String, key=True),
        SimpleField(name="episodeId", type=SearchFieldDataType.String, filterable=True),
        SearchableField(name="episodeTitle", type=SearchFieldDataType.String, filterable=True),
        SimpleField(name="startSec", type=SearchFieldDataType.Double, filterable=True, sortable=True),
        SimpleField(name="endSec", type=SearchFieldDataType.Double, filterable=True, sortable=True),
        SearchableField(name="text", type=SearchFieldDataType.String),
        SearchField(name="people", type=string_list, searchable=True, filterable=True, facetable=True),
        SearchField(name="topics", type=string_list, searchable=True, filterable=True, facetable=True),
        SimpleField(name="sentiment", type=SearchFieldDataType.String, filterable=True, facetable=True),
    ]
    return SearchIndex(name=INDEX_NAME, fields=fields)


def ensure_index() -> None:
    _index_client().create_or_update_index(build_index())


def segment_docs(episode: dict) -> list[dict]:
    docs = []
    for n, seg in enumerate(episode["segments"]):
        docs.append({
            "id": f"{episode['id']}-{n}",
            "episodeId": episode["id"],
            "episodeTitle": episode["title"],
            "startSec": float(seg["start"]),
            "endSec": float(seg["end"]),
            "text": seg["text"],
            "people": list(seg.get("people", [])),
            "topics": list(seg.get("topics", [])),
            "sentiment": seg.get("sentiment", {}).get("label", "neutral"),
        })
    return docs


def index_episode(episode: dict) -> int:
    """Upload one episode's segments. Returns how many documents were uploaded."""
    with tracer.start_as_current_span("stage.search_index") as span:
        ensure_index()
        docs = segment_docs(episode)
        _search_client().merge_or_upload_documents(docs)
        span.set_attribute("doc_count", len(docs))
        return len(docs)


def _quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def build_filter(person=None, topic=None, episode=None) -> str | None:
    parts = []
    if person:
        parts.append(f"people/any(p: p eq {_quote(person)})")
    if topic:
        parts.append(f"topics/any(t: t eq {_quote(topic)})")
    if episode:
        parts.append(f"episodeId eq {_quote(episode)}")
    return " and ".join(parts) or None


def search_segments(q="", person=None, topic=None, episode=None, top=20) -> dict:
    query_type = "filtered" if (person or topic or episode) else "text"
    with tracer.start_as_current_span("search.azure_ai_search") as span:
        started = time.perf_counter()
        response = _search_client().search(
            search_text=q or "*",
            filter=build_filter(person, topic, episode),
            facets=["people,count:10", "topics,count:10", "sentiment"],
            top=top,
            include_total_count=True,
        )
        results = list(response)
        facets = response.get_facets() or {}
        latency_ms = round((time.perf_counter() - started) * 1000, 3)
        span.set_attribute("search.latency_ms", latency_ms)
        span.set_attribute("search.query_type", query_type)
        span.set_attribute("search.result_count", len(results))
    record_search_latency(latency_ms, query_type)
    hits = [{
        "episode_id": r["episodeId"],
        "episode_title": r["episodeTitle"],
        "start_sec": r["startSec"],
        "end_sec": r["endSec"],
        "text": r["text"],
        "people": r.get("people") or [],
        "topics": r.get("topics") or [],
        "score": r["@search.score"],
    } for r in results]
    return {
        "backend": "azure-ai-search",
        "results": hits,
        "total": response.get_count(),
        "facets": {name: [{"value": f["value"], "count": f["count"]} for f in vals] for name, vals in facets.items()},
        "latency_ms": latency_ms,
    }


def reindex_all(episodes: list[dict]) -> int:
    total = 0
    for ep in episodes:
        total += index_episode(ep)
    return total
