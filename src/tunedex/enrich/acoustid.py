"""AcoustID: which MusicBrainz recordings a fingerprint belongs to."""

import os
from dataclasses import dataclass

from tunedex.enrich.errors import EnrichError
from tunedex.enrich.http import Client
from tunedex.enrich.jsonish import obj, objects, text

LOOKUP = "https://api.acoustid.org/v2/lookup"
HOST = "api.acoustid.org"
INTERVAL = 0.34  # AcoustID allows 3 requests per second
# tunedex's application key: it names the application, not a user (as beets and Picard
# ship theirs). TUNEDEX_ACOUSTID_KEY replaces it.
ACOUSTID_KEY = "CqO5K5QDz9"


def key() -> str:
    return os.environ.get("TUNEDEX_ACOUSTID_KEY") or ACOUSTID_KEY


@dataclass(frozen=True, slots=True)
class Candidate:
    recording_id: str
    score: float
    title: str | None
    artist: str | None
    duration: float | None
    """Seconds, as MusicBrainz knows the recording."""
    acoustid_id: str | None = None
    """The AcoustID track this recording was found through."""


@dataclass(frozen=True, slots=True)
class Lookup:
    best_score: float
    """The best match score, whether or not it links to recordings."""
    candidates: tuple[Candidate, ...]
    best_id: str | None = None
    """The AcoustID track of the best match; None in answers cached without ids."""


def lookup(client: Client, duration: float, fingerprint: str) -> Lookup:
    answer = client.post(
        LOOKUP,
        {
            "client": key(),
            "duration": str(round(duration)),
            "fingerprint": fingerprint,
            "meta": "recordings",
            "format": "json",
        },
        secret=frozenset({"client"}),
    )
    return parse(answer)


def parse(value: object) -> Lookup:
    answer = obj(value)
    if answer.get("status") != "ok":
        message = text(obj(answer.get("error")).get("message"))
        raise EnrichError(f"AcoustID refused the lookup: {message or 'unknown error'}")
    best = 0.0
    best_id: str | None = None
    seen: dict[str, Candidate] = {}
    for result in objects(answer.get("results")):
        score = float(result.get("score") or 0.0)
        result_id = text(result.get("id"))
        if score > best or (best_id is None and score == best and result_id is not None):
            best, best_id = score, result_id
        for recording in objects(result.get("recordings")):
            recording_id = text(recording.get("id"))
            if recording_id is None:
                continue
            names = [n for a in objects(recording.get("artists")) if (n := text(a.get("name")))]
            duration = recording.get("duration")
            candidate = Candidate(
                recording_id=recording_id,
                score=score,
                title=text(recording.get("title")),
                artist=", ".join(names) or None,
                # AcoustID gives 0 for a recording whose length MusicBrainz lacks.
                duration=float(duration)
                if isinstance(duration, int | float) and duration > 0
                else None,
                acoustid_id=result_id,
            )
            previous = seen.get(recording_id)
            if previous is None or previous.score < score:
                seen[recording_id] = candidate
    ordered = sorted(seen.values(), key=lambda c: (-c.score, c.recording_id))
    return Lookup(best_score=best, candidates=tuple(ordered), best_id=best_id)
