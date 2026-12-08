"""Part H, Option 2: confidence-aware retry pipeline.

1. Words with a confidence below WORD_THRESHOLD are flagged so the page can highlight them.
2. If the whole transcript scores below OVERALL_THRESHOLD, the audio is sent to Azure Speech
   again with a different language model hint (en-US -> en-GB and back). The better result wins.
3. Every score and every retry decision goes into a local SQLite database.
4. GET /stats reads that database and returns aggregate numbers.
"""
import sqlite3
import statistics
from datetime import datetime, timezone
from pathlib import Path

from .config import DATA_DIR
from .transcribe import to_transcript, transcribe_file

WORD_THRESHOLD = 0.70
OVERALL_THRESHOLD = 0.85
RETRY_LANGUAGES = {"en-US": ["en-GB"], "en-GB": ["en-US"]}
DB_PATH = DATA_DIR / "confidence.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS transcriptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created TEXT NOT NULL,
    requested_language TEXT NOT NULL,
    final_language TEXT NOT NULL,
    first_confidence REAL,
    final_confidence REAL,
    retried INTEGER NOT NULL,
    retry_improved INTEGER NOT NULL,
    word_count INTEGER NOT NULL,
    low_word_count INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS attempts (
    transcription_id INTEGER NOT NULL REFERENCES transcriptions(id),
    language TEXT NOT NULL,
    confidence REAL,
    chosen INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS words (
    transcription_id INTEGER NOT NULL REFERENCES transcriptions(id),
    word TEXT,
    confidence REAL,
    flagged INTEGER NOT NULL
);
"""


def phrase_confidence(phrases: list[dict]) -> float | None:
    """Overall confidence of a set of phrases (weighted by phrase length, like /transcribe)."""
    return to_transcript(phrases, "x", 0)["confidence"]


def flag_low_words(words: list[dict], threshold: float = WORD_THRESHOLD) -> list[dict]:
    """Return copies of the words with a `low` flag. Words without a score are not flagged."""
    out = []
    for w in words:
        c = w.get("confidence")
        out.append({**w, "low": c is not None and c < threshold})
    return out


def transcribe_with_retry(wav_path: Path, language: str = "en-US", transcribe=transcribe_file):
    """Transcribe, and retry with another language hint when the overall score is low.

    Returns (phrases, info). `info` describes every attempt, for the response and the database.
    """
    phrases = transcribe(wav_path, language)
    first = phrase_confidence(phrases)
    attempts = [{"language": language, "confidence": first, "chosen": True}]
    best_phrases, best_conf, best_lang = phrases, first, language
    retried = False

    if first is not None and first < OVERALL_THRESHOLD:
        for alt in RETRY_LANGUAGES.get(language, []):
            retried = True
            alt_phrases = transcribe(wav_path, alt)
            alt_conf = phrase_confidence(alt_phrases)
            attempts.append({"language": alt, "confidence": alt_conf, "chosen": False})
            if alt_conf is not None and (best_conf is None or alt_conf > best_conf):
                best_phrases, best_conf, best_lang = alt_phrases, alt_conf, alt

    for a in attempts:
        a["chosen"] = a["language"] == best_lang
    info = {
        "requested_language": language,
        "final_language": best_lang,
        "first_confidence": first,
        "final_confidence": best_conf,
        "retried": retried,
        "retry_improved": retried and best_lang != language,
        "attempts": attempts,
    }
    return best_phrases, info


def annotate(transcript: dict, info: dict) -> dict:
    """Add the flagged words and the retry decision to the /transcribe or /process JSON."""
    words = flag_low_words(transcript.get("words", []))
    transcript["words"] = words
    transcript["low_confidence_words"] = [w["word"] for w in words if w["low"]]
    transcript["retry"] = info
    return transcript


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA)
    return conn


def log_transcription(transcript: dict, info: dict, db_path: Path | None = None) -> int:
    """Write one transcription, its attempts and every word score. Returns the row id."""
    words = transcript.get("words", [])
    conn = _connect(db_path or DB_PATH)
    try:
        with conn:
            cur = conn.execute(
                "INSERT INTO transcriptions (created, requested_language, final_language, first_confidence,"
                " final_confidence, retried, retry_improved, word_count, low_word_count)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (datetime.now(timezone.utc).isoformat(timespec="seconds"), info["requested_language"],
                 info["final_language"], info["first_confidence"], info["final_confidence"],
                 int(info["retried"]), int(info["retry_improved"]), len(words),
                 sum(1 for w in words if w.get("low"))),
            )
            tid = cur.lastrowid
            conn.executemany(
                "INSERT INTO attempts VALUES (?,?,?,?)",
                [(tid, a["language"], a["confidence"], int(a["chosen"])) for a in info["attempts"]],
            )
            conn.executemany(
                "INSERT INTO words VALUES (?,?,?,?)",
                [(tid, w.get("word"), w.get("confidence"), int(bool(w.get("low")))) for w in words],
            )
        return tid
    finally:
        conn.close()


def stats(db_path: Path | None = None) -> dict:
    """Aggregate confidence numbers across every logged transcription (GET /stats)."""
    conn = _connect(db_path or DB_PATH)
    try:
        rows = conn.execute(
            "SELECT final_language, first_confidence, final_confidence, retried, retry_improved,"
            " word_count, low_word_count FROM transcriptions"
        ).fetchall()
    finally:
        conn.close()
    if not rows:
        return {"transcriptions": 0, "word_threshold": WORD_THRESHOLD, "overall_threshold": OVERALL_THRESHOLD}
    finals = [r[2] for r in rows if r[2] is not None]
    gains = [r[2] - r[1] for r in rows if r[4] and r[1] is not None and r[2] is not None]
    words = sum(r[5] for r in rows)
    low = sum(r[6] for r in rows)
    by_lang: dict[str, list[float]] = {}
    for r in rows:
        if r[2] is not None:
            by_lang.setdefault(r[0], []).append(r[2])
    return {
        "transcriptions": len(rows),
        "word_threshold": WORD_THRESHOLD,
        "overall_threshold": OVERALL_THRESHOLD,
        "avg_confidence": round(statistics.mean(finals), 3) if finals else None,
        "min_confidence": round(min(finals), 3) if finals else None,
        "max_confidence": round(max(finals), 3) if finals else None,
        "below_overall_threshold": sum(1 for r in rows if r[1] is not None and r[1] < OVERALL_THRESHOLD),
        "retries_triggered": sum(r[3] for r in rows),
        "retries_that_improved": sum(r[4] for r in rows),
        "avg_gain_when_improved": round(statistics.mean(gains), 3) if gains else None,
        "total_words": words,
        "low_confidence_words": low,
        "low_confidence_pct": round(100 * low / words, 1) if words else 0.0,
        "by_language": {k: {"count": len(v), "avg_confidence": round(statistics.mean(v), 3)}
                        for k, v in by_lang.items()},
    }
