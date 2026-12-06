import hashlib
from pathlib import Path

import pytest

from support.audio import tagged_copy
from support.beets import BeetsDatabase
from support.enrich import FakeClock, FakeFpcalc, catalogue, fixture
from support.mixxx import MixxxDatabase
from support.rekordbox import RekordboxXml
from support.rpc import Client, ThreadServer
from tunedex.enrich.cache import Cache
from tunedex.enrich.service import Services
from tunedex.model.cue import Cue, CueKind
from tunedex.model.paths import normalize_path
from tunedex.model.track import Track
from tunedex.store import Store


def music(tmp_path: Path) -> Path:
    folder = tmp_path / "music"
    tagged_copy(folder, "mp3", "a.mp3", artist="Alpha", title="Rise", genre="Techno")
    tagged_copy(folder, "flac", "b.flac", artist="Beta", title="Fall [www.example.com]")
    return folder


def scanned(client: Client, folder: Path) -> dict[str, object]:
    planned = client.call("plan.scan", {"folder": str(folder)})
    return client.call("plan.apply", {"plan_id": planned["plan_id"], "confirm": True})


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_plan_a_scan_changes_nothing(client: Client, tmp_path: Path, home: Path) -> None:
    planned = client.call("plan.scan", {"folder": str(music(tmp_path))})

    assert len(planned["plan_id"]) == 16
    assert planned["plan"]["format"] == "tunedex-plan"
    assert sorted(t["change"] for t in planned["plan"]["tracks"]) == ["added", "added"]
    assert not home.exists()
    assert client.call("library.tracks")["total"] == 0


def test_confirmed_apply_and_revision(client: Client, tmp_path: Path, home: Path) -> None:
    before = client.call("library.revision")["revision"]

    result = scanned(client, music(tmp_path))

    assert result["status"] == "applied"
    assert result["snapshot"]
    assert client.call("library.tracks")["total"] == 2
    assert client.call("library.revision")["revision"] > before
    assert client.call("library.status")["library_exists"] is True


def test_no_confirmation(client: Client, tmp_path: Path, home: Path) -> None:
    planned = client.call("plan.scan", {"folder": str(music(tmp_path))})

    refused = client.error("plan.apply", {"plan_id": planned["plan_id"], "confirm": False})
    missing = client.error("plan.apply", {"plan_id": planned["plan_id"]})
    applied = client.call("plan.apply", {"plan_id": planned["plan_id"], "confirm": True})

    assert refused["data"]["code"] == "needs_confirmation"
    assert missing["code"] == -32602
    assert applied["status"] == "applied"


def test_applied_plan_is_forgotten(client: Client, tmp_path: Path) -> None:
    planned = client.call("plan.scan", {"folder": str(music(tmp_path))})
    client.call("plan.apply", {"plan_id": planned["plan_id"], "confirm": True})

    again = client.error("plan.apply", {"plan_id": planned["plan_id"], "confirm": True})

    assert again["data"]["code"] == "unknown_plan"


def test_stale_plan(client: Client, tmp_path: Path) -> None:
    scanned(client, music(tmp_path))
    fix = client.call("plan.fix", {})
    tagged_copy(tmp_path / "music", "mp3", "c.mp3", title="New")
    scanned(client, tmp_path / "music")

    error = client.error("plan.apply", {"plan_id": fix["plan_id"], "confirm": True})

    assert error["data"]["code"] == "stale_target"
    titles = {t["title"] for t in client.call("library.tracks")["tracks"]}
    assert "Fall [www.example.com]" in titles
    assert "New" in titles


def test_oldest_plan_discarded(client: Client, tmp_path: Path) -> None:
    folder = music(tmp_path)
    ids = [client.call("plan.scan", {"folder": str(folder)})["plan_id"] for _ in range(17)]

    first = client.error("plan.apply", {"plan_id": ids[0], "confirm": True})
    second = client.call("plan.apply", {"plan_id": ids[1], "confirm": True})

    assert first["data"]["code"] == "unknown_plan"
    assert second["status"] == "applied"


def test_fix(client: Client, tmp_path: Path) -> None:
    scanned(client, music(tmp_path))

    planned = client.call("plan.fix", {"only": ["remove_urls"]})

    changes = [f for t in planned["plan"]["tracks"] for f in t["fields"]]
    assert [(c["field"], c["after"]) for c in changes] == [("title", "Fall")]


def test_unknown_fix_is_an_invalid_rule(client: Client) -> None:
    assert client.error("plan.fix", {"only": ["nope"]})["data"]["code"] == "invalid_rule"


def test_merge(client: Client, tmp_path: Path) -> None:
    folder = tmp_path / "music"
    tagged_copy(folder, "mp3", "one.mp3", artist="Alpha", title="Rise")
    tagged_copy(folder, "flac", "two.flac", artist="Alpha", title="Rise")
    scanned(client, folder)

    planned = client.call("plan.merge", {"keep": [str(folder / "two.flac")], "keep_files": True})
    unknown = client.error("plan.merge", {"keep": [str(folder / "nope.mp3")]})

    merged = [t for t in planned["plan"]["tracks"] if t["change"] == "merged"]
    assert [t["path"] for t in merged] == [normalize_path(str(folder / "one.mp3"))]
    assert planned["plan"]["trash"] == []
    assert unknown["data"]["code"] == "not_found"


def test_relocate(client: Client, tmp_path: Path) -> None:
    folder = music(tmp_path)
    scanned(client, folder)
    moved = tmp_path / "moved"
    folder.rename(moved)

    planned = client.call("plan.relocate", {"folder": str(moved)})

    assert sorted(t["change"] for t in planned["plan"]["tracks"]) == ["moved", "moved"]


def test_write_tags_and_rename(client: Client, tmp_path: Path) -> None:
    folder = music(tmp_path)
    scanned(client, folder)
    fix = client.call("plan.fix", {"only": ["remove_urls"]})
    client.call("plan.apply", {"plan_id": fix["plan_id"], "confirm": True})

    tags = client.call("plan.write_tags", {"under": str(folder)})
    renames = client.call("plan.rename", {"pattern": "{title}"})
    bad = client.error("plan.rename", {"pattern": "{nope"})

    assert [t["path"] for t in tags["plan"]["tags"]] == [normalize_path(str(folder / "b.flac"))]
    assert sorted(t["path"] for t in renames["plan"]["tracks"]) == [
        normalize_path(str(folder / "Fall.flac")),
        normalize_path(str(folder / "Rise.mp3")),
    ]
    assert bad["data"]["code"] == "plan_error"


def test_export_m3u(client: Client, tmp_path: Path) -> None:
    scanned(client, music(tmp_path))

    planned = client.call("plan.export", {"target": "m3u", "location": str(tmp_path / "lists")})
    both = client.error(
        "plan.export", {"target": "m3u", "location": "x", "playlists": ["A"], "modified_only": True}
    )
    nowhere = client.error("plan.export", {"target": "m3u"})

    assert planned["plan"]["target"].startswith("m3u")
    assert both["data"]["code"] == "invalid_argument"
    assert nowhere["data"]["code"] == "invalid_argument"


def test_import_from_mixxx(client: Client, tmp_path: Path) -> None:
    file = tagged_copy(tmp_path / "music", "mp3", "a.mp3", title="Rise")
    database = MixxxDatabase(tmp_path / "mixxx" / "mixxxdb.sqlite")
    database.add_track(str(file), title="Rise", artist="Alpha", bpm=128.0)
    database.close()

    planned = client.call("plan.import", {"source": "mixxx", "location": str(tmp_path / "mixxx")})
    missing = client.error("plan.import", {"source": "mixxx", "location": str(tmp_path / "nope")})

    assert [t["change"] for t in planned["plan"]["tracks"]] == ["added"]
    assert missing["data"]["code"] == "not_found"


def test_import_from_rekordbox(client: Client, tmp_path: Path) -> None:
    file = tagged_copy(tmp_path / "music", "mp3", "a.mp3", title="Rise")
    xml = RekordboxXml()
    xml.add_track(str(file), Name="Rise", Artist="Alpha")
    path = xml.write(tmp_path / "rekordbox.xml")

    planned = client.call("plan.import", {"source": "rekordbox", "location": str(path)})
    needs_location = client.error("plan.import", {"source": "rekordbox"})
    not_xml = client.error(
        "plan.import", {"source": "rekordbox", "location": str(tmp_path / "music" / "a.mp3")}
    )

    assert [t["change"] for t in planned["plan"]["tracks"]] == ["added"]
    assert needs_location["data"]["code"] == "invalid_argument"
    assert not_xml["data"]["code"] == "invalid_argument"


def test_import_from_beets(client: Client, tmp_path: Path) -> None:
    file = tagged_copy(tmp_path / "music", "mp3", "a.mp3", title="Rise")
    beets = BeetsDatabase(tmp_path / "beets" / "library.db")
    beets.add_item(str(file), title="Rise", artist="Alpha")

    planned = client.call("plan.import", {"source": "beets", "location": str(beets.path)})

    assert [t["change"] for t in planned["plan"]["tracks"]] == ["added"]


def test_enrich(home: Path, tmp_path: Path) -> None:
    file = tmp_path / "music" / "dfrnt.mp3"
    file.parent.mkdir()
    file.write_bytes(b"audio")
    home.mkdir()
    from tunedex.model.track import Track

    with Store.open(home / "library.db") as store:
        store.add_track(Track(path_origin=str(file), artist="dfrnt", title="headspace"))
    transport = catalogue({"fp-dfrnt": fixture("acoustid-dfrnt.json")})

    def services(cache: Cache) -> Services:
        clock = FakeClock()
        return Services.create(
            cache,
            transport=transport,
            clock=clock,
            sleep=clock.sleep,
            run=FakeFpcalc({"dfrnt.mp3": (370.9, "fp-dfrnt")}),
            which=lambda _name: "/usr/bin/fpcalc",
        )

    server = ThreadServer(home, services=services)
    try:
        server.client.hello()
        planned = server.client.call("plan.enrich", {})
        progress = [n["params"] for n in server.client.notifications]
    finally:
        server.close()

    fields = {f["field"]: f["after"] for t in planned["plan"]["tracks"] for f in t["fields"]}
    assert fields["title"] == "Headspace (Scuba remix)"
    assert progress and progress[-1]["stage"] == "tracks"
    assert (home / "cache.db").exists()


def test_planning_changes_nothing(client: Client, tmp_path: Path, home: Path) -> None:
    folder = music(tmp_path)
    scanned(client, folder)
    database = home / "library.db"
    before = (digest(database), digest(folder / "a.mp3"), digest(folder / "b.flac"))
    revision = client.call("library.revision")

    for method, params in [
        ("plan.scan", {"folder": str(folder)}),
        ("plan.fix", {}),
        ("plan.merge", {}),
        ("plan.relocate", {"folder": str(folder)}),
        ("plan.export", {"target": "m3u", "location": str(tmp_path / "lists")}),
        ("plan.write_tags", {}),
        ("plan.rename", {}),
        ("plan.shift", {"ms": 26}),
    ]:
        client.call(method, params)

    assert (digest(database), digest(folder / "a.mp3"), digest(folder / "b.flac")) == before
    assert client.call("library.revision") == revision
    assert not (tmp_path / "lists").exists()


@pytest.mark.parametrize("folder_param", ["plan.scan", "plan.relocate"])
def test_folder_that_is_a_file(client: Client, tmp_path: Path, folder_param: str) -> None:
    file = tmp_path / "file.txt"
    file.write_text("x", encoding="utf-8")

    error = client.error(folder_param, {"folder": str(file)})

    assert error["data"]["code"] == "invalid_argument"


def cued_library(home: Path) -> Track:
    track = Track(
        path_origin="/music/a.mp3",
        artist="Rødhåd",
        cues=(Cue(kind=CueKind.HOT, start_us=1_000_000, slot=0),),
    )
    home.mkdir(parents=True, exist_ok=True)
    with Store.open(home / "library.db") as store:
        store.add_track(track)
    return track


def test_plan_and_apply_a_shift(client: Client, home: Path) -> None:
    track = cued_library(home)

    planned = client.call("plan.shift", {"ms": -25.057, "where": ["artist=Rødhåd"]})
    applied = client.call("plan.apply", {"plan_id": planned["plan_id"], "confirm": True})

    assert planned["plan"]["title"] == "shift times by -25.057 ms"
    assert [t["path"] for t in planned["plan"]["tracks"]] == ["/music/a.mp3"]
    assert applied["status"] == "applied"
    with Store.open(home / "library.db") as store:
        assert store.get_track(track.id).cues[0].start_us == 974_943


@pytest.mark.parametrize("ms", [1000.5, -2500, "26"])
def test_shift_outside_the_schema(client: Client, home: Path, ms: object) -> None:
    cued_library(home)

    assert client.error("plan.shift", {"ms": ms})["code"] == -32602


@pytest.mark.parametrize(("ms", "message"), [(0, "zero"), (1.0005, "three decimals")])
def test_shift_refused(client: Client, home: Path, ms: float, message: str) -> None:
    cued_library(home)

    error = client.error("plan.shift", {"ms": ms})

    assert error["data"]["code"] == "invalid_argument"
    assert message in error["message"]
