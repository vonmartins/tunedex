"""``library.dupes`` and ``library.locations`` (specs/rpc-server)."""

from pathlib import Path

import pytest

from support.audio import tagged_copy
from support.mixxx import MixxxDatabase
from support.rpc import Client
from tunedex.model.paths import normalize_path
from tunedex.query import locations


def scanned(client: Client, folder: Path) -> None:
    planned = client.call("plan.scan", {"folder": str(folder)})
    client.call("plan.apply", {"plan_id": planned["plan_id"], "confirm": True})


def test_groups_listed(client: Client, tmp_path: Path) -> None:
    folder = tmp_path / "music"
    tagged_copy(folder / "new", "mp3", "one.mp3", artist="Alpha", title="Rise")
    tagged_copy(folder / "old", "flac", "two.flac", artist="Alpha", title="Rise")
    tagged_copy(folder / "old", "mp3", "other.mp3", artist="Beta", title="Fall")
    scanned(client, folder)

    found = client.call("library.dupes")
    under = client.call("library.dupes", {"under": str(folder / "new")})
    elsewhere = client.call("library.dupes", {"under": str(tmp_path)})

    assert found["format"] == "tunedex-dupes"
    assert len(found["groups"]) == client.call("library.status")["duplicate_groups"] == 1
    paths = sorted(Path(t["path"]).name for t in found["groups"][0]["tracks"])
    assert paths == ["one.mp3", "two.flac"]
    assert [t["suggested"] for t in found["groups"][0]["tracks"]] == [True, False]
    assert under == found == elsewhere


def test_no_duplicates(client: Client, tmp_path: Path) -> None:
    assert client.call("library.dupes")["groups"] == []
    folder = tmp_path / "music"
    tagged_copy(folder, "mp3", "a.mp3", artist="Alpha", title="Rise")
    scanned(client, folder)

    assert client.call("library.dupes")["groups"] == []


def test_default_locations(client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mixxx = tmp_path / "mixxx"
    MixxxDatabase(mixxx / "mixxxdb.sqlite").close()
    beets = tmp_path / "beets" / "library.db"
    monkeypatch.setattr(locations, "default_mixxx_location", lambda: mixxx)
    monkeypatch.setattr(locations, "default_beets_library", lambda: beets)

    found = {entry["name"]: entry for entry in client.call("library.locations")["locations"]}

    database = normalize_path(str(mixxx / "mixxxdb.sqlite"))
    assert list(found) == ["mixxx", "rekordbox", "beets", "m3u"]
    assert found["mixxx"] == {
        "name": "mixxx", "import": database, "export": database, "found": True
    }  # fmt: skip
    assert found["beets"] == {
        "name": "beets", "import": normalize_path(str(beets)), "export": None, "found": False
    }  # fmt: skip
    for name in ("rekordbox", "m3u"):
        assert found[name] == {"name": name, "import": None, "export": None, "found": False}
