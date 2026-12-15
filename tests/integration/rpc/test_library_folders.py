"""library.folders, plan.folders and plan.scan without a folder (specs/rpc-server)."""

from pathlib import Path

from support.audio import tagged_copy
from support.rpc import Client
from tunedex.model.paths import normalize_path


def apply(client: Client, planned: dict[str, object]) -> None:
    client.call("plan.apply", {"plan_id": planned["plan_id"], "confirm": True})


def test_folders_listed_and_scanned(client: Client, tmp_path: Path) -> None:
    music = tmp_path / "music"
    tagged_copy(music, "mp3", "a.mp3", title="A")

    planned = client.call("plan.folders", {"add": [str(music)]})
    apply(client, planned)
    listed = client.call("library.folders")
    scan = client.call("plan.scan", {})
    apply(client, scan)

    assert planned["plan"]["folders"] == [{"change": "added", "path": normalize_path(str(music))}]  # type: ignore[index]
    assert listed["folders"] == [{"path": normalize_path(str(music)), "found": True, "main": True}]
    assert scan["plan"]["title"] == "scan library folders"  # type: ignore[index]
    assert [t["title"] for t in client.call("library.tracks")["tracks"]] == ["A"]


def test_errors(client: Client, tmp_path: Path) -> None:
    nothing = client.error("plan.folders", {})
    no_folders = client.error("plan.scan", {})
    missing = client.error("plan.folders", {"add": [str(tmp_path / "nowhere")]})

    assert nothing["data"]["code"] == no_folders["data"]["code"] == "invalid_argument"
    assert missing["data"]["code"] == "not_found"


def test_main_folder_chosen_over_rpc(client: Client, tmp_path: Path) -> None:
    music, big = tmp_path / "music", tmp_path / "big"
    music.mkdir()
    big.mkdir()
    apply(client, client.call("plan.folders", {"add": [str(music), str(big)]}))

    apply(client, client.call("plan.folders", {"main": str(big)}))

    listed = client.call("library.folders")["folders"]
    assert [(f["path"], f["main"]) for f in listed] == [
        (normalize_path(str(music)), False),
        (normalize_path(str(big)), True),
    ]
