"""Rebuild the Azure AI Search index from the stored episode JSON files.

Run:  python -m indexer.reindex
"""
from . import azsearch
from .store import list_episodes

if __name__ == "__main__":
    if not azsearch.is_configured():
        raise SystemExit("Set AZURE_SEARCH_ENDPOINT and AZURE_SEARCH_KEY in .env first.")
    episodes = list_episodes()
    print(f"Uploading {len(episodes)} episode(s)...")
    print(f"Indexed {azsearch.reindex_all(episodes)} segment document(s).")
