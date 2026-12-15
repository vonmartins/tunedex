"""plan.organize (specs/rpc-server)."""

from pathlib import Path

from support.audio import tagged_copy
from support.rpc import Client
from tunedex.model.paths import normalize_path


def apply(client: Client, planned: dict[str, object]) -> None:
    client.call("plan.apply", {"plan_id": planned["plan_id"], "confirm": True})


def test_organize_over_rpc(client: Client, tmp_path: Path) -> None:
    music = tmp_path / "music"
    tagged_copy(music / "dl", "mp3", "x.mp3", genre="Techno", artist="A", title="B")
    (music / "dl" / "cover.jpg").write_bytes(b"x")
    apply(client, client.call("plan.folders", {"add": [str(music)]}))
    apply(client, client.call("plan.scan", {}))

    planned = client.call("plan.organize", {"pattern": "{genre}/{artist} - {title}", "clean": True})

    plan = planned["plan"]
    assert [t["path"] for t in plan["tracks"]] == [  # type: ignore[index]
        normalize_path(str(music / "Techno" / "A - B.mp3"))
    ]
    assert [Path(f["path"]).name for f in plan["trash"]] == ["cover.jpg"]  # type: ignore[index]
    assert (music / "dl" / "x.mp3").is_file()


def test_bad_pattern(client: Client) -> None:
    error = client.error("plan.organize", {"pattern": "{nope}/{title}"})

    assert "unknown field" in error["data"]["message"] or "unknown field" in error["message"]


def test_unsorted(client: Client, tmp_path: Path) -> None:
    music = tmp_path / "music"
    tagged_copy(music / "dl", "mp3", "x.mp3", title="B")
    apply(client, client.call("plan.folders", {"add": [str(music)]}))
    apply(client, client.call("plan.scan", {}))

    planned = client.call("plan.organize", {"unsorted": "Inbox"})
    skipped = client.call("plan.organize", {"unsorted": ""})
    error = client.error("plan.organize", {"unsorted": "a/b"})

    plan = planned["plan"]
    assert [t["path"] for t in plan["tracks"]] == [  # type: ignore[index]
        normalize_path(str(music / "Inbox" / "x.mp3"))
    ]
    assert "1 track with no artist goes to Inbox" in plan["warnings"]  # type: ignore[operator]
    assert skipped["plan"]["tracks"] == []  # type: ignore[index]
    assert error["data"]["code"] == "plan_error"
