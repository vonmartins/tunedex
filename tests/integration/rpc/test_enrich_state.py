"""The enrich state in track documents and filters (specs/library-query)."""

import datetime
from pathlib import Path

from support.rpc import Client
from tunedex.model.enrich import EnrichOutcome, EnrichState
from tunedex.model.track import Track
from tunedex.store import Store

WHEN = datetime.datetime(2026, 12, 9, 10, 15, tzinfo=datetime.UTC)
RECOGNIZED = EnrichState(
    outcome=EnrichOutcome.RECOGNIZED,
    tried_at=WHEN,
    acoustid_id="9e0f2c6b-0d5a-4c1e-8a4b-3f2d1e0c9b8a",
    acoustid_score=0.97,
    recording_id="5b11f4ce-a62d-471e-81fc-a69a8278c7da",
    release_id="f4b0c5d2-1a3e-4b6f-9c8d-7e6f5a4b3c2d",
)


def test_state_in_track_documents(client: Client, home: Path) -> None:
    home.mkdir(parents=True, exist_ok=True)
    tried = Track(path_origin="/music/a.mp3", title="A", enrich=RECOGNIZED)
    never = Track(path_origin="/music/b.mp3", title="B")
    with Store.open(home / "library.db") as store:
        store.add_track(tried)
        store.add_track(never)

    listed = client.call("library.tracks")["tracks"]
    recognized = client.call("library.tracks", {"where": ["enrich=recognized"]})["tracks"]
    view = client.call("library.track", {"track": str(tried.id)})
    unknown = client.error("library.tracks", {"where": ["enrich=maybe"]})

    assert [t["enrich"] for t in listed] == [
        {
            "outcome": "recognized",
            "tried_at": "2026-12-09T10:15:00+00:00",
            "fingerprint": True,
            "acoustid_id": RECOGNIZED.acoustid_id,
            "acoustid_score": 0.97,
            "recording_id": RECOGNIZED.recording_id,
            "release_id": RECOGNIZED.release_id,
        },
        None,
    ]
    assert [t["title"] for t in recognized] == ["A"]
    assert view["track"]["enrich"]["outcome"] == "recognized"
    assert "unknown outcome 'maybe'" in unknown["data"]["message"]
