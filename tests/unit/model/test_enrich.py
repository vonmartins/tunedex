"""The enrich state of a track (specs/metadata-enrich, library-model)."""

import datetime
from typing import Any

import pytest

from tunedex.model.encoding import to_json
from tunedex.model.enrich import EnrichOutcome, EnrichState
from tunedex.model.errors import ValidationError
from tunedex.model.track import Track

WHEN = datetime.datetime(2026, 12, 9, 10, 15, tzinfo=datetime.UTC)
ACOUSTID = "9e0f2c6b-0d5a-4c1e-8a4b-3f2d1e0c9b8a"
RECORDING = "5b11f4ce-a62d-471e-81fc-a69a8278c7da"
RELEASE = "f4b0c5d2-1a3e-4b6f-9c8d-7e6f5a4b3c2d"


def recognized(**changes: Any) -> EnrichState:
    values: dict[str, Any] = {
        "outcome": EnrichOutcome.RECOGNIZED,
        "tried_at": WHEN,
        "acoustid_id": ACOUSTID,
        "acoustid_score": 0.972,
        "recording_id": RECORDING,
        "release_id": RELEASE,
    }
    return EnrichState(**(values | changes))


def test_recognized_as_json() -> None:
    assert to_json(recognized()) == {
        "outcome": "recognized",
        "tried_at": "2026-12-09T10:15:00+00:00",
        "fingerprint": True,
        "acoustid_id": ACOUSTID,
        "acoustid_score": 0.972,
        "recording_id": RECORDING,
        "release_id": RELEASE,
    }


def test_outcome_from_text_and_time_in_utc() -> None:
    madrid = datetime.timezone(datetime.timedelta(hours=1))
    state = EnrichState(outcome="not_recognized", tried_at=WHEN.astimezone(madrid))  # pyright: ignore[reportArgumentType]
    assert state.outcome is EnrichOutcome.NOT_RECOGNIZED
    assert state.tried_at.tzinfo is datetime.UTC


def test_failed_has_no_fingerprint() -> None:
    state = EnrichState(outcome=EnrichOutcome.FAILED, tried_at=WHEN, fingerprint=False)
    assert not state.fingerprint


@pytest.mark.parametrize(
    ("values", "field"),
    [
        ({"outcome": "maybe"}, "outcome"),
        ({"tried_at": WHEN.replace(tzinfo=None)}, "tried_at"),
        ({"fingerprint": False}, "fingerprint"),
        ({"outcome": EnrichOutcome.FAILED}, "fingerprint"),
        ({"acoustid_id": "nope"}, "acoustid_id"),
        ({"acoustid_score": None}, "acoustid_score"),
        ({"acoustid_score": 1.5}, "acoustid_score"),
        ({"recording_id": None}, "recording_id"),
        ({"outcome": EnrichOutcome.REJECTED}, "recording_id"),
    ],
)
def test_invalid_states(values: dict[str, Any], field: str) -> None:
    with pytest.raises(ValidationError, match=rf"EnrichState\.{field}"):
        recognized(**values)


def test_same_as_ignores_when() -> None:
    later = recognized(tried_at=WHEN + datetime.timedelta(days=3))
    assert recognized().same_as(later)
    assert not recognized().same_as(None)
    assert not recognized().same_as(recognized(acoustid_score=0.9))


def test_track_without_and_with_a_state() -> None:
    assert Track(path_origin="/music/a.mp3").enrich is None
    track = Track(path_origin="/music/a.mp3", enrich=recognized())
    assert to_json(track)["enrich"]["outcome"] == "recognized"  # type: ignore[index]
    with pytest.raises(ValidationError, match=r"Track\.enrich"):
        Track(path_origin="/music/a.mp3", enrich="recognized")  # pyright: ignore[reportArgumentType]
