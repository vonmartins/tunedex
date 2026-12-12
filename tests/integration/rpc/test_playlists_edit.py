"""plan.playlists and library.playlist (specs/rpc-server)."""

from pathlib import Path

from support.audio import tagged_copy
from support.rpc import Client


def library(client: Client, tmp_path: Path) -> dict[str, str]:
    """Two scanned tracks and their ids by file name."""
    folder = tmp_path / "music"
    tagged_copy(folder, "mp3", "a.mp3", artist="Alpha", title="Rise")
    tagged_copy(folder, "flac", "b.flac", artist="Beta", title="Fall")
    planned = client.call("plan.scan", {"folder": str(folder)})
    client.call("plan.apply", {"plan_id": planned["plan_id"], "confirm": True})
    return {Path(t["path"]).name: t["id"] for t in client.call("library.tracks")["tracks"]}


def apply(client: Client, operations: list[dict[str, object]]) -> dict[str, object]:
    planned = client.call("plan.playlists", {"operations": operations})
    client.call("plan.apply", {"plan_id": planned["plan_id"], "confirm": True})
    return planned


def test_plan_and_apply(client: Client, tmp_path: Path) -> None:
    ids = library(client, tmp_path)

    planned = apply(
        client,
        [
            {"op": "create", "kind": "folder", "name": "Sets"},
            {"op": "create", "kind": "playlist", "name": "Sunday", "parent": "Sets"},
            {"op": "add", "playlist": "Sets/Sunday", "tracks": [ids["a.mp3"], ids["b.flac"]]},
        ],
    )

    nodes = planned["plan"]["playlists"]  # type: ignore[index]
    assert [(n["change"], n["path"]) for n in nodes] == [
        ("added", ["Sets"]),
        ("added", ["Sets", "Sunday"]),
    ]
    tree = client.call("library.playlists")["nodes"]
    assert [(n["path"], n["tracks"]) for n in tree] == [("Sets", None), ("Sets/Sunday", 2)]
    assert all(n["id"] for n in tree)


def test_ids_kept_and_smartlist_read(client: Client, tmp_path: Path) -> None:
    library(client, tmp_path)
    apply(
        client,
        [
            {
                "op": "create",
                "kind": "smartlist",
                "name": "Peak time",
                "rules": ["bpm>=128", {"field": "genre", "op": "starts_with", "values": ["Tech"]}],
            }
        ],
    )
    (before,) = client.call("library.playlists")["nodes"]
    apply(client, [{"op": "rename", "node": before["id"], "name": "Peak"}])

    view = client.call("library.playlist", {"playlist": "Peak"})

    assert view["format"] == "tunedex-playlist"
    node = view["node"]
    assert node["id"] == before["id"] and node["match"] == "all"
    assert [r["where"] for r in node["rules"]] == ["bpm>=128", None]


def test_errors_name_the_operation(client: Client, tmp_path: Path) -> None:
    ids = library(client, tmp_path)
    create = {"op": "create", "kind": "folder", "name": "Sets"}

    unknown = client.error(
        "plan.playlists", {"operations": [create, {"op": "delete", "node": "Sets/Nope"}]}
    )
    into_folder = client.error(
        "plan.playlists",
        {"operations": [create, {"op": "add", "playlist": "Sets", "tracks": [ids["a.mp3"]]}]},
    )
    track = client.error(
        "plan.playlists",
        {"operations": [{"op": "add", "playlist": "X", "tracks": ["/nowhere.mp3"]}]},
    )
    extra = client.error("plan.playlists", {"operations": [{"op": "delete", "node": "X", "to": 1}]})
    node = client.error("library.playlist", {"playlist": "Nope"})

    assert unknown["data"]["code"] == "unknown_playlist"
    assert "operation 1" in unknown["data"]["message"]
    assert into_folder["data"]["code"] == "invalid_argument"
    assert "operation 1" in into_folder["data"]["message"]
    assert track["data"]["code"] == "not_found" and "operation 0" in track["data"]["message"]
    assert extra["data"]["code"] == "invalid_argument"
    assert node["data"]["code"] == "unknown_playlist"


def test_schema(client: Client) -> None:
    params = client.call("rpc.schema", {"method": "plan.playlists"})["params"]

    assert params["required"] == ["operations"] and params["additionalProperties"] is False
    item = params["properties"]["operations"]["items"]
    assert set(item["properties"]["op"]["enum"]) == {
        "create", "add", "remove", "reorder", "rename", "move", "delete", "rules"
    }  # fmt: skip


def test_one_copy_of_a_repeated_track_removed(client: Client, tmp_path: Path) -> None:
    ids = library(client, tmp_path)
    a, b = ids["a.mp3"], ids["b.flac"]
    apply(client, [{"op": "create", "kind": "playlist", "name": "AC/DC"}])
    (created,) = client.call("library.playlists")["nodes"]
    apply(client, [{"op": "add", "playlist": created["id"], "tracks": [a, b, a]}])
    (node,) = client.call("library.playlists")["nodes"]
    assert (node["tracks"], node["entries"]) == (2, 3)

    listed = client.call(
        "library.tracks", {"playlists": [node["id"]], "sort": {"field": "position"}}
    )
    assert [(t["id"], t["position"]) for t in listed["tracks"]] == [(a, 0), (b, 1), (a, 2)]
    assert listed["total"] == 3

    last = listed["tracks"][-1]["position"]
    apply(client, [{"op": "remove", "playlist": node["id"], "positions": [last]}])

    after = client.call(
        "library.tracks", {"playlists": [node["id"]], "sort": {"field": "position"}}
    )
    assert [(t["id"], t["position"]) for t in after["tracks"]] == [(a, 0), (b, 1)]
    plain = client.call("library.tracks", {"playlists": [node["id"]]})
    assert {t["position"] for t in plain["tracks"]} == {None}


def test_crate_created_filled_and_emptied(client: Client, tmp_path: Path) -> None:
    ids = library(client, tmp_path)
    a, b = ids["a.mp3"], ids["b.flac"]

    apply(
        client,
        [
            {"op": "create", "kind": "crate", "name": "Techno"},
            {"op": "add", "playlist": "Techno", "tracks": [a, b, a]},
            {"op": "remove", "playlist": "Techno", "tracks": [b]},
        ],
    )

    (node,) = client.call("library.playlists")["nodes"]
    assert (node["kind"], node["tracks"], node["entries"]) == ("crate", 1, None)
    listed = client.call("library.tracks", {"playlists": [node["id"]], "sort": {"field": "title"}})
    assert [(t["id"], t["position"]) for t in listed["tracks"]] == [(a, None)]
    view = client.call("library.playlist", {"playlist": node["id"]})["node"]
    assert (view["kind"], view["entries"]) == ("crate", None)


def test_remove_needs_positions_or_tracks(client: Client, tmp_path: Path) -> None:
    ids = library(client, tmp_path)
    create = {"op": "create", "kind": "crate", "name": "Techno"}

    both = client.error(
        "plan.playlists",
        {
            "operations": [
                create,
                {"op": "remove", "playlist": "Techno", "positions": [0], "tracks": [ids["a.mp3"]]},
            ]
        },
    )
    neither = client.error(
        "plan.playlists", {"operations": [create, {"op": "remove", "playlist": "Techno"}]}
    )

    assert both["data"]["code"] == neither["data"]["code"] == "invalid_argument"
    assert "operation 1" in both["data"]["message"]
