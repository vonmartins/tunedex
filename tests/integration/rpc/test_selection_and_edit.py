"""Track selections in the plan methods, and plan.edit (specs/rpc-server, track-editing)."""

import hashlib
import uuid
from pathlib import Path
from typing import Any

from support.audio import tagged_copy
from support.rpc import Client
from tunedex.model.paths import normalize_path
from tunedex.store import Store


def library(client: Client, tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """Two scanned tracks with a URL in their titles, and their ids by file name."""
    folder = tmp_path / "music"
    tagged_copy(folder, "mp3", "a.mp3", artist="Alpha", title="Rise [x.com]", genre="House")
    tagged_copy(folder, "flac", "b.flac", artist="Beta", title="Fall [x.com]")
    planned = client.call("plan.scan", {"folder": str(folder)})
    client.call("plan.apply", {"plan_id": planned["plan_id"], "confirm": True})
    tracks = client.call("library.tracks")["tracks"]
    return folder, {Path(t["path"]).name: t["id"] for t in tracks}


def paths(planned: dict[str, Any], key: str = "tracks") -> list[str]:
    return sorted(Path(t["path"]).name for t in planned["plan"][key])


def test_tracks_by_id(client: Client, tmp_path: Path) -> None:
    _folder, ids = library(client, tmp_path)

    page = client.call("library.tracks", {"tracks": [ids["a.mp3"], ids["b.flac"]]})
    unknown = str(uuid.uuid4())
    error = client.error("library.tracks", {"tracks": [unknown]})
    empty = client.error("library.tracks", {"tracks": []})

    assert page["total"] == 2
    assert error["data"]["code"] == "not_found" and unknown in error["data"]["message"]
    assert empty["code"] == -32602 and "tracks" in empty["message"]


def test_fix_of_chosen_tracks(client: Client, tmp_path: Path) -> None:
    folder, ids = library(client, tmp_path)

    by_id = client.call("plan.fix", {"only": ["remove_urls"], "tracks": [ids["a.mp3"]]})
    by_path = client.call("plan.fix", {"only": ["remove_urls"], "tracks": [str(folder / "b.flac")]})
    every = client.call("plan.fix", {"only": ["remove_urls"]})

    assert paths(by_id) == ["a.mp3"]
    assert paths(by_path) == ["b.flac"]
    assert paths(every) == ["a.mp3", "b.flac"]


def test_write_tags_of_a_view(client: Client, tmp_path: Path) -> None:
    _folder, _ids = library(client, tmp_path)
    fix = client.call("plan.fix", {"only": ["remove_urls"]})
    client.call("plan.apply", {"plan_id": fix["plan_id"], "confirm": True})

    planned = client.call("plan.write_tags", {"search": "beta", "where": ["title=Fall"]})

    assert paths(planned, "tags") == ["b.flac"]


def test_rename_and_enrich_take_a_selection(client: Client, tmp_path: Path) -> None:
    _folder, ids = library(client, tmp_path)

    renamed = client.call("plan.rename", {"pattern": "{artist}", "any": ["genre=House"]})
    shifted = client.call("plan.shift", {"ms": 5, "tracks": [ids["a.mp3"]]})

    assert [Path(t["path"]).name for t in renamed["plan"]["tracks"]] == ["Alpha.mp3"]
    assert shifted["plan"]["tracks"] == []


def test_plan_and_apply_an_edit(client: Client, tmp_path: Path, home: Path) -> None:
    folder, ids = library(client, tmp_path)
    before = hashlib.sha256((folder / "a.mp3").read_bytes()).hexdigest()

    planned = client.call("plan.edit", {"tracks": [ids["a.mp3"]], "set": {"genre": "Techno"}})
    applied = client.call("plan.apply", {"plan_id": planned["plan_id"], "confirm": True})

    assert planned["plan"]["tracks"][0]["fields"] == [
        {"field": "genre", "before": "House", "after": "Techno", "by": "edit"}
    ]
    assert applied["status"] == "applied"
    with Store.open(home / "library.db") as store:
        track = store.find_track_by_path(normalize_path(str(folder / "a.mp3")))
        assert track is not None and track.genre == "Techno"
    assert hashlib.sha256((folder / "a.mp3").read_bytes()).hexdigest() == before


def test_batch_edit_of_tags(client: Client, tmp_path: Path) -> None:
    _folder, ids = library(client, tmp_path)

    planned = client.call("plan.edit", {"tracks": list(ids.values()), "add_tags": ["peak"]})

    assert paths(planned) == ["a.mp3", "b.flac"]
    assert {f["field"] for t in planned["plan"]["tracks"] for f in t["fields"]} == {"tags"}


def test_edit_refusals(client: Client, tmp_path: Path) -> None:
    _folder, ids = library(client, tmp_path)
    one = [ids["a.mp3"]]

    key = client.error("plan.edit", {"tracks": one, "set": {"key": "H minor"}})
    path = client.error("plan.edit", {"tracks": one, "set": {"path": "/x.mp3"}})
    typed = client.error("plan.edit", {"tracks": one, "set": {"year": "2024"}})
    none = client.error("plan.edit", {"set": {"genre": "Techno"}})

    assert key["data"]["code"] == "invalid_argument" and "key" in key["data"]["message"]
    assert path["code"] == -32602 and "path" in path["message"]
    assert typed["code"] == -32602 and "year" in typed["message"]
    assert none["data"]["code"] == "invalid_argument"


def test_edit_schema(client: Client) -> None:
    params = client.call("rpc.schema", {"method": "plan.edit"})["params"]

    assert {"tracks", "where", "set", "add_tags", "remove_tags"} <= set(params["properties"])
    assert params["additionalProperties"] is False
