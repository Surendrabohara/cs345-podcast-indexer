from indexer import azsearch

EPISODE = {
    "id": "e1", "title": "Glacier basics",
    "segments": [
        {"start": 0, "end": 30, "text": "Maya explains glacier melt.", "people": ["Maya"],
         "topics": ["glacier melt"], "sentiment": {"label": "neutral"}},
        {"start": 30, "end": 55, "text": "Rivers run higher.", "people": [], "topics": [],
         "sentiment": {"label": "negative"}},
    ],
}


def test_one_document_per_segment():
    docs = azsearch.segment_docs(EPISODE)
    assert [d["id"] for d in docs] == ["e1-0", "e1-1"]
    assert docs[0]["people"] == ["Maya"] and docs[1]["sentiment"] == "negative"
    assert docs[0]["startSec"] == 0.0 and docs[0]["episodeTitle"] == "Glacier basics"


def test_filter_for_person_and_topic():
    f = azsearch.build_filter(person="Maya", topic="glacier melt")
    assert f == "people/any(p: p eq 'Maya') and topics/any(t: t eq 'glacier melt')"


def test_filter_escapes_quotes():
    assert "O''Neil" in azsearch.build_filter(person="O'Neil")


def test_no_filter_is_none():
    assert azsearch.build_filter() is None


def test_index_has_facetable_people_and_topics():
    fields = {f.name: f for f in azsearch.build_index().fields}
    assert fields["people"].facetable and fields["topics"].facetable and fields["id"].key
