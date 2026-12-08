"""One-off: remove fake test segments (episodes titled 'Glacier basics' or 'School clubs') from the live index."""
from . import azsearch


def main():
    if not azsearch.is_configured():
        raise SystemExit("Set AZURE_SEARCH_ENDPOINT and AZURE_SEARCH_KEY in .env first.")
    client = azsearch._search_client()
    bad = [d["id"] for d in client.search("*", select=["id", "episodeTitle"], top=1000)
           if d["episodeTitle"] in ("Glacier basics", "School clubs")]
    if bad:
        client.delete_documents([{"id": i} for i in bad])
    print(f"Removed {len(bad)} test document(s).")


if __name__ == "__main__":
    main()
