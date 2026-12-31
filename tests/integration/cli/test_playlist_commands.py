"""``tunedex playlist``, ``crate``, ``smartlist`` and ``folder`` (specs/playlist-commands)."""

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner, Result

from support.audio import tagged_copy
from tunedex.cli import app

runner = CliRunner()


@pytest.fixture
def home(tmp_path: Path) -> Path:
    """A library of four tracks, with the folder Sets holding the playlist Friday."""
    music = tmp_path / "music"
    for name, genre, bpm in (("a", "Techno", 130), ("b", "Techno", 110), ("c", "House", 124)):
        tagged_copy(music, "mp3", f"{name}.mp3", artist="X", title=name.upper(), genre=genre,
                    bpm=str(bpm))  # fmt: skip
    tagged_copy(music, "mp3", "d.mp3", artist="Y", title="D", genre="Drum And Bass", bpm="174")
    home = tmp_path / "home"
    ok(home, "library", "add", str(music), "--apply", "--yes")
    ok(home, "scan", "--apply", "--yes")
    ok(home, "folder", "create", "Sets", "--apply", "--yes")
    ok(home, "playlist", "create", "Friday", "--in", "Sets", "--apply", "--yes")
    return home


def invoke(home: Path, *arguments: str) -> Result:
    return runner.invoke(app, ["--home", str(home), *arguments])


def ok(home: Path, *arguments: str) -> Result:
    result = invoke(home, *arguments)
    assert result.exit_code == 0, result.output
    return result


def plan(home: Path, *arguments: str) -> dict[str, Any]:
    return json.loads(ok(home, *arguments, "--json").stdout)


def node(home: Path, kind: str, ref: str) -> dict[str, Any]:
    return plan(home, kind, "show", ref)["node"]


def titles(home: Path, ref: str) -> list[str]:
    listed = json.loads(ok(home, "list", "-p", ref, "--sort", "position", "--json").stdout)
    return [t["title"] for t in listed["tracks"]]


def fill(home: Path, *names: str) -> None:
    for name in names:
        ok(home, "playlist", "add", "Sets/Friday", "--search", name, "--apply", "--yes")


def test_dry_run_changes_nothing(home: Path) -> None:
    result = ok(home, "playlist", "create", "Sunday", "--in", "Sets")

    assert "Sunday" in result.stdout
    assert "Sunday" not in ok(home, "playlists").stdout


def test_applied_and_undone(home: Path) -> None:
    applied = plan(home, "crate", "create", "Techno", "--apply", "--yes")
    snapshot = applied["result"]["snapshot"]

    assert "Techno" in ok(home, "playlists").stdout
    ok(home, "snapshot", "restore", "library", snapshot, "--apply", "--yes")
    assert "Techno" not in ok(home, "playlists").stdout


def test_delete_as_json(home: Path) -> None:
    planned = plan(home, "playlist", "delete", "Sets/Friday")

    assert [(n["change"], n["path"]) for n in planned["playlists"]] == [
        ("removed", ["Sets", "Friday"])
    ]


def test_unknown_node(home: Path) -> None:
    result = invoke(home, "playlist", "rename", "Sets/Nope", "Other")

    assert result.exit_code == 1
    assert "Sets/Nope" in result.output


def test_by_id(home: Path) -> None:
    friday = node(home, "playlist", "Sets/Friday")

    assert node(home, "playlist", friday["id"])["path"] == "Sets/Friday"


def test_wrong_group_names_the_right_one(home: Path) -> None:
    result = invoke(home, "crate", "rename", "Sets/Friday", "Saturday")

    assert result.exit_code == 1
    assert "Sets/Friday is a playlist: use tunedex playlist rename" in result.output


def test_wrong_group_without_that_command(home: Path) -> None:
    result = invoke(home, "smartlist", "rules", "Sets/Friday", "--rule", "bpm>1")

    assert result.exit_code == 1
    assert "Sets/Friday is a playlist: tunedex smartlist rules needs a smartlist" in result.output


def test_create_first_in_a_folder(home: Path) -> None:
    ok(home, "playlist", "create", "Sunday", "--in", "Sets", "--position", "1", "--apply", "-y")

    tree = json.loads(ok(home, "playlists", "--json").stdout)["nodes"]
    assert [n["name"] for n in tree] == ["Sets", "Sunday", "Friday"]


def test_folder_at_the_top(home: Path) -> None:
    ok(home, "folder", "create", "Gigs", "--apply", "--yes")

    assert node(home, "folder", "Gigs")["path"] == "Gigs"


def test_create_in_a_playlist(home: Path) -> None:
    result = invoke(home, "crate", "create", "Techno", "--in", "Sets/Friday")

    assert result.exit_code == 1
    assert "not a folder" in result.output


def test_position_out_of_range(home: Path) -> None:
    result = invoke(home, "playlist", "create", "X", "--in", "Sets", "--position", "5")

    assert result.exit_code == 1
    assert "position 5 is out of range (1 to 2)" in result.output


def test_smartlist_with_rules(home: Path) -> None:
    ok(home, "smartlist", "create", "Fast DnB", "--rule", "genre=Drum And Bass",
       "--rule", "bpm>=172", "--apply", "--yes")  # fmt: skip

    shown = ok(home, "smartlist", "show", "Fast DnB").stdout
    assert "match: all" in shown
    assert "genre=Drum And Bass" in shown and "bpm>=172" in shown
    assert node(home, "smartlist", "Fast DnB")["tracks"] == 1


def test_bad_rule(home: Path) -> None:
    result = invoke(home, "smartlist", "create", "X", "--rule", "bpm>fast")

    assert result.exit_code == 1
    assert "bpm>fast" in result.output


def test_add_in_list_order(home: Path) -> None:
    ok(home, "playlist", "add", "Sets/Friday", "--where", "artist=X", "--sort", "bpm",
       "--apply", "--yes")  # fmt: skip

    assert titles(home, "Sets/Friday") == ["B", "C", "A"]


def test_add_needs_a_selection(home: Path) -> None:
    result = invoke(home, "playlist", "add", "Sets/Friday")

    assert result.exit_code == 1
    assert "choose the tracks" in result.output


def test_add_matching_nothing(home: Path) -> None:
    planned = plan(home, "playlist", "add", "Sets/Friday", "--search", "zzzz")

    assert planned["playlists"] == []


def test_add_at_a_position_and_unique(home: Path) -> None:
    fill(home, "A", "B")
    ok(home, "playlist", "add", "Sets/Friday", "--search", "C", "--position", "1", "--apply", "-y")
    ok(home, "playlist", "add", "Sets/Friday", "--where", "artist=X", "--unique", "--apply", "-y")

    assert titles(home, "Sets/Friday") == ["C", "A", "B"]


def test_remove_by_position(home: Path) -> None:
    fill(home, "A", "B", "C", "D")

    ok(home, "playlist", "remove", "Sets/Friday", "1", "3", "--apply", "--yes")

    assert titles(home, "Sets/Friday") == ["B", "D"]


def test_remove_by_selection(home: Path) -> None:
    fill(home, "A", "B", "A")

    ok(home, "playlist", "remove", "Sets/Friday", "--search", "A", "--apply", "--yes")

    assert titles(home, "Sets/Friday") == ["B"]


def test_remove_out_of_range(home: Path) -> None:
    fill(home, "A", "B", "C", "D")

    result = invoke(home, "playlist", "remove", "Sets/Friday", "9")

    assert result.exit_code == 1
    assert "position 9" in result.output


def test_remove_needs_one_way(home: Path) -> None:
    both = invoke(home, "playlist", "remove", "Sets/Friday", "1", "--search", "A")
    neither = invoke(home, "playlist", "remove", "Sets/Friday")

    assert both.exit_code == neither.exit_code == 1


def test_reorder(home: Path) -> None:
    fill(home, "A", "B", "C")

    ok(home, "playlist", "reorder", "Sets/Friday", "3", "--to", "1", "--apply", "--yes")

    assert titles(home, "Sets/Friday") == ["C", "A", "B"]


def test_reorder_twice_given(home: Path) -> None:
    fill(home, "A", "B", "C")

    result = invoke(home, "playlist", "reorder", "Sets/Friday", "2", "2", "--to", "1")

    assert result.exit_code == 1


def test_crate_add_and_remove(home: Path) -> None:
    ok(home, "crate", "create", "Techno", "--apply", "--yes")
    ok(home, "crate", "add", "Techno", "--search", "A", "--apply", "--yes")

    added = plan(home, "crate", "add", "Techno", "--where", "genre=Techno")
    ok(home, "crate", "add", "Techno", "--where", "genre=Techno", "--apply", "--yes")
    removed = plan(home, "crate", "remove", "Techno", "--where", "bpm<120", "--apply", "--yes")

    assert len(added["playlists"][0]["entries_added"]) == 1
    assert len(removed["playlists"][0]["entries_removed"]) == 1
    assert node(home, "crate", "Techno")["tracks"] == 1


def test_smartlist_rules(home: Path) -> None:
    ok(home, "smartlist", "create", "Fast", "--rule", "bpm>=120", "--apply", "--yes")

    ok(home, "smartlist", "rules", "Fast", "--rule", "bpm>=174", "--apply", "--yes")
    ok(home, "smartlist", "rules", "Fast", "--match", "any", "--apply", "--yes")

    shown = node(home, "smartlist", "Fast")
    assert [r["where"] for r in shown["rules"]] == ["bpm>=174"]
    assert shown["match"] == "any"
    assert invoke(home, "smartlist", "rules", "Fast").exit_code == 1


def test_rename(home: Path) -> None:
    ok(home, "playlist", "rename", "Sets/Friday", "Saturday", "--apply", "--yes")

    assert node(home, "playlist", "Sets/Saturday")["name"] == "Saturday"


def test_move_to_the_top(home: Path) -> None:
    ok(home, "playlist", "move", "Sets/Friday", "--top", "--apply", "--yes")

    tree = json.loads(ok(home, "playlists", "--json").stdout)["nodes"]
    assert [n["path"] for n in tree] == ["Sets", "Friday"]


def test_move_among_siblings(home: Path) -> None:
    ok(home, "crate", "create", "Techno", "--in", "Sets", "--apply", "--yes")

    ok(home, "crate", "move", "Sets/Techno", "--position", "1", "--apply", "--yes")

    tree = json.loads(ok(home, "playlists", "--json").stdout)["nodes"]
    assert [n["path"] for n in tree] == ["Sets", "Sets/Techno", "Sets/Friday"]


def test_folder_into_itself(home: Path) -> None:
    ok(home, "folder", "create", "Old", "--in", "Sets", "--apply", "--yes")

    result = invoke(home, "folder", "move", "Sets", "--in", "Sets/Old")

    assert result.exit_code == 1


def test_in_and_top(home: Path) -> None:
    assert invoke(home, "playlist", "move", "Sets/Friday", "--top", "--in", "Sets").exit_code == 1


def test_show_playlist(home: Path) -> None:
    fill(home, "A", "A")

    shown = ok(home, "playlist", "show", "Sets/Friday").stdout

    assert "Sets/Friday  (playlist)" in shown
    assert "1 track, 2 entries" in shown


def test_a_name_with_a_slash_needs_the_id(home: Path) -> None:
    ok(home, "playlist", "create", "AC/DC", "--apply", "--yes")
    result = invoke(home, "playlist", "show", "AC/DC")
    assert result.exit_code == 1
    assert "give the id" in result.stderr
    assert "did you mean" not in result.stderr


def test_create_example_names_one_node(home: Path) -> None:
    assert "playlist create Friday --in Gigs" in ok(home, "playlist", "create", "--help").stdout
