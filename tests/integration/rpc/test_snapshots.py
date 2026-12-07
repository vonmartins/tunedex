"""``library.snapshots`` and ``plan.restore`` (specs/rpc-server)."""

import threading
from pathlib import Path

from support.audio import tagged_copy
from support.rpc import Client
from tunedex.home import Home
from tunedex.rpc import methods


def music(tmp_path: Path) -> Path:
    folder = tmp_path / "music"
    tagged_copy(folder, "mp3", "a.mp3", artist="Alpha", title="Rise")
    tagged_copy(folder, "flac", "b.flac", artist="Beta", title="Fall")
    return folder


def applied(client: Client, method: str, params: dict[str, object]) -> dict[str, object]:
    planned = client.call(method, params)
    return client.call("plan.apply", {"plan_id": planned["plan_id"], "confirm": True})


def test_list_snapshots(client: Client, tmp_path: Path) -> None:
    assert client.call("library.snapshots")["snapshots"] == []

    result = applied(client, "plan.scan", {"folder": str(music(tmp_path))})
    listed = client.call("library.snapshots")
    only = client.call("library.snapshots", {"target": "library"})
    other = client.call("library.snapshots", {"target": "mixxx-000000000000"})

    assert listed["format"] == "tunedex-snapshots"
    assert listed["snapshots"][0]["id"] == result["snapshot"]
    assert listed["snapshots"][0]["target"] == "library"
    assert only == listed
    assert other["snapshots"] == []


def test_undo_an_apply_and_the_undo(client: Client, tmp_path: Path) -> None:
    scan = applied(client, "plan.scan", {"folder": str(music(tmp_path))})
    assert client.call("library.tracks")["total"] == 2

    planned = client.call("plan.restore", {"target": "library", "snapshot": scan["snapshot"]})
    assert client.call("library.tracks")["total"] == 2  # planning changes nothing
    undo = client.call("plan.apply", {"plan_id": planned["plan_id"], "confirm": True})

    assert planned["restore"]["format"] == "tunedex-restore"
    assert "result" not in planned["restore"]
    assert undo["status"] == "applied"
    assert undo["files_written"] == len(planned["restore"]["files"])
    assert client.call("library.tracks")["total"] == 0
    newest = client.call("library.snapshots", {"target": "library"})["snapshots"][0]
    assert (newest["id"], newest["reason"]) == (undo["snapshot"], "pre-restore")

    redo = applied(client, "plan.restore", {"target": "library", "snapshot": undo["snapshot"]})

    assert redo["status"] == "applied"
    assert client.call("library.tracks")["total"] == 2


def test_unknown_snapshot(client: Client, tmp_path: Path) -> None:
    applied(client, "plan.scan", {"folder": str(music(tmp_path))})

    error = client.error("plan.restore", {"target": "library", "snapshot": "999999-nope"})
    no_target = client.error("plan.restore", {"target": "mixxx-000000000000", "snapshot": "x"})

    assert error["data"]["code"] == "snapshot_error"
    assert "999999-nope" in error["message"]
    assert no_target["data"]["code"] == "snapshot_error"


def test_restore_plan_lists_the_renames_to_undo(client: Client, tmp_path: Path) -> None:
    folder = music(tmp_path)
    applied(client, "plan.scan", {"folder": str(folder)})
    planned_rename = client.call("plan.rename", {"pattern": "{title}"})
    target = planned_rename["plan"]["target"]
    renamed = client.call("plan.apply", {"plan_id": planned_rename["plan_id"], "confirm": True})

    planned = client.call("plan.restore", {"target": target, "snapshot": renamed["snapshot"]})
    undo = client.call("plan.apply", {"plan_id": planned["plan_id"], "confirm": True})

    renames = planned["restore"]["renames"]
    assert sorted(Path(r["to"]).name for r in renames) == ["a.mp3", "b.flac"]
    assert undo["files_renamed"] == 2
    assert sorted(p.name for p in folder.iterdir()) == ["a.mp3", "b.flac"]
    paths = [Path(t["path"]).name for t in client.call("library.tracks")["tracks"]]
    assert sorted(paths) == ["a.mp3", "b.flac"]


def test_a_read_waits_while_the_reader_is_paused(tmp_path: Path) -> None:
    reader = methods.Reader(Home(tmp_path / "home"))
    paused, release, read = threading.Event(), threading.Event(), threading.Event()

    def worker() -> None:
        with reader.paused():
            paused.set()
            release.wait(10)

    def main() -> None:
        with reader.locked():
            read.set()

    try:
        threading.Thread(target=worker).start()
        assert paused.wait(10)
        reading = threading.Thread(target=main)
        reading.start()
        assert not read.wait(0.2)
        release.set()
        reading.join(10)
        assert read.is_set()
    finally:
        release.set()
        reader.close()
