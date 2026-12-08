"""``track.waveform`` (specs/rpc-server, specs/track-waveform)."""

import math
import struct
import wave
from pathlib import Path

import pytest

from support.rpc import ThreadServer
from tunedex.model.library import Library
from tunedex.model.track import Track
from tunedex.rpc import methods
from tunedex.rpc.protocol import INVALID_PARAMS, METHOD_NOT_FOUND
from tunedex.store import Store
from tunedex.waveform import available

needs_waveforms = pytest.mark.skipif(not available(), reason="needs tunedex[waveforms]")


def sine_wav(path: Path, seconds: float, rate: int = 44100) -> Path:
    """A mono 16-bit WAV file of a 440 Hz sine, written without the waveform group."""
    count = round(seconds * rate)
    samples = (round(16000 * math.sin(2 * math.pi * 440 * n / rate)) for n in range(count))
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(struct.pack(f"<{count}h", *samples))
    return path


def make_library(home: Path, tracks: list[Track]) -> None:
    home.mkdir(parents=True, exist_ok=True)
    with Store.open(home / "library.db") as store:
        store.replace_library(Library.build(tracks))


@needs_waveforms
def test_overview_and_detail(home: Path, tmp_path: Path) -> None:
    audio = sine_wav(tmp_path / "music" / "a.wav", 2.0)
    track = Track(path_origin=str(audio), title="a")
    make_library(home, [track])
    seen: list[str] = []
    server = ThreadServer(home, before_work=seen.append)
    try:
        server.client.hello()
        overview = server.client.call("track.waveform", {"track": str(audio), "kind": "overview"})
        detail = server.client.call("track.waveform", {"track": str(track.id), "kind": "detail"})
    finally:
        server.close()

    path = Path(overview["path"])
    assert path.parent == home / "cache" / "waveforms"
    assert path.stat().st_size == 5120
    assert overview == {
        "path": str(path), "bins": 1024, "bins_per_second": None, "duration_us": 2_000_000
    }  # fmt: skip
    assert Path(detail["path"]).stat().st_size == 300 * 5
    assert (detail["bins"], detail["bins_per_second"], detail["duration_us"]) == (
        300,
        150,
        2_000_000,
    )
    assert seen == ["track.waveform", "track.waveform"]


@needs_waveforms
def test_track_without_a_waveform(home: Path, tmp_path: Path) -> None:
    broken = tmp_path / "music" / "broken.mp3"
    broken.parent.mkdir(parents=True)
    broken.write_bytes(b"\0" * 2000)
    tracks = [
        Track(path_origin=str(tmp_path / "gone.flac"), title="gone"),
        Track(path_origin=str(broken), title="broken"),
    ]
    make_library(home, tracks)
    server = ThreadServer(home)
    try:
        server.client.hello()
        answers = [
            server.client.call("track.waveform", {"track": str(t.id), "kind": "overview"})
            for t in tracks
        ]
        unknown = server.client.error("track.waveform", {"track": "nope", "kind": "detail"})
    finally:
        server.close()

    empty = {"path": None, "bins": 0, "bins_per_second": None, "duration_us": None}
    assert answers == [empty, empty]
    assert unknown["data"]["code"] == "not_found"
    assert not (home / "cache" / "waveforms").exists()


def test_offered_only_with_the_dependencies(home: Path) -> None:
    server = ThreadServer(home)
    try:
        offered = server.client.hello()["methods"]
    finally:
        server.close()

    assert ("track.waveform" in offered) == available()


def test_without_the_dependencies(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(methods.OPTIONAL, "track.waveform", lambda: False)
    server = ThreadServer(home)
    try:
        offered = server.client.hello()["methods"]
        error = server.client.error("track.waveform", {"track": "x", "kind": "overview"})
        described = server.client.call("rpc.schema", {"method": "track.waveform"})
    finally:
        server.close()

    assert "track.waveform" not in offered
    assert error["code"] == METHOD_NOT_FOUND
    assert described["params"]["required"] == ["track", "kind"]


def test_kind_is_checked(home: Path) -> None:
    server = ThreadServer(home)
    try:
        server.client.hello()
        error = server.client.error("track.waveform", {"track": "x", "kind": "spectrum"})
    finally:
        server.close()

    assert error["code"] == (INVALID_PARAMS if available() else METHOD_NOT_FOUND)
