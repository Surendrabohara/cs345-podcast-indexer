"""Part H checks. Speech is replaced by fakes, so no keys are needed."""
import pytest

from indexer import confidence, main


def phrases(conf, words=None):
    return [{"start": 0.0, "end": 4.0, "text": "hello world", "confidence": conf,
             "words": words or [{"word": "hello", "offset": 0, "duration": 1, "confidence": conf}]}]


def make_fake(scores):
    calls = []

    def fake(wav, language):
        calls.append(language)
        return phrases(scores[language])
    fake.calls = calls
    return fake


def test_flag_low_words_uses_the_070_threshold():
    words = [{"word": "a", "confidence": 0.69}, {"word": "b", "confidence": 0.70}, {"word": "c", "confidence": None}]
    flagged = confidence.flag_low_words(words)
    assert [w["low"] for w in flagged] == [True, False, False]


def test_no_retry_when_confidence_is_high():
    fake = make_fake({"en-US": 0.95})
    _, info = confidence.transcribe_with_retry("x.wav", "en-US", transcribe=fake)
    assert fake.calls == ["en-US"]
    assert info["retried"] is False and info["final_language"] == "en-US"


def test_retry_keeps_the_better_result():
    fake = make_fake({"en-US": 0.70, "en-GB": 0.91})
    best, info = confidence.transcribe_with_retry("x.wav", "en-US", transcribe=fake)
    assert fake.calls == ["en-US", "en-GB"]
    assert info["retried"] and info["retry_improved"]
    assert info["final_language"] == "en-GB" and info["final_confidence"] == 0.91
    assert best[0]["confidence"] == 0.91
    assert [a["chosen"] for a in info["attempts"]] == [False, True]


def test_retry_keeps_the_first_result_when_the_retry_is_worse():
    fake = make_fake({"en-US": 0.80, "en-GB": 0.60})
    _, info = confidence.transcribe_with_retry("x.wav", "en-US", transcribe=fake)
    assert info["retried"] and not info["retry_improved"]
    assert info["final_language"] == "en-US" and info["final_confidence"] == 0.80


def test_no_retry_for_a_language_without_a_hint():
    fake = make_fake({"es-ES": 0.5})
    _, info = confidence.transcribe_with_retry("x.wav", "es-ES", transcribe=fake)
    assert fake.calls == ["es-ES"] and info["retried"] is False


def test_sqlite_log_and_stats(tmp_path):
    db = tmp_path / "c.db"
    assert confidence.stats(db)["transcriptions"] == 0
    for first, final, lang in [(0.70, 0.91, "en-GB"), (0.95, 0.95, "en-US")]:
        info = {"requested_language": "en-US", "final_language": lang, "first_confidence": first,
                "final_confidence": final, "retried": first < 0.85, "retry_improved": lang != "en-US",
                "attempts": [{"language": "en-US", "confidence": first, "chosen": lang == "en-US"}]}
        words = [{"word": "a", "confidence": 0.5, "low": True}, {"word": "b", "confidence": 0.9, "low": False}]
        confidence.log_transcription({"words": words}, info, db)
    s = confidence.stats(db)
    assert s["transcriptions"] == 2
    assert s["retries_triggered"] == 1 and s["retries_that_improved"] == 1
    assert s["avg_gain_when_improved"] == 0.21
    assert s["total_words"] == 4 and s["low_confidence_words"] == 2 and s["low_confidence_pct"] == 50.0
    assert s["by_language"]["en-GB"]["count"] == 1


def test_stats_endpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(confidence, "DB_PATH", tmp_path / "c.db")
    client = main.app.test_client()
    assert client.get("/stats").get_json()["transcriptions"] == 0
