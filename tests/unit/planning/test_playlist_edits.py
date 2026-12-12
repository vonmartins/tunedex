"""Playlist operations on an in-memory tree (specs/playlist-editing)."""

import pytest

from tunedex.model.ids import TrackId, new_track_id
from tunedex.model.playlist import Crate, Folder, MatchMode, Node, Playlist, Rule, Smartlist
from tunedex.planning.errors import InvalidArgumentError, UnknownPlaylistError
from tunedex.planning.model import NodeChange
from tunedex.planning.playlists import (
    Add,
    Create,
    Delete,
    Move,
    PlaylistOperation,
    Remove,
    Rename,
    Reorder,
    SetRules,
    edit_playlists,
)
from tunedex.store.errors import NotFoundError

A, B, C, D, E = (new_track_id() for _ in range(5))
PATHS: dict[TrackId, str] = {
    t: f"/music/{n}.mp3" for t, n in zip((A, B, C, D, E), "abcde", strict=True)
}


def tree() -> tuple[Node, ...]:
    return (
        Folder(
            name="Sets",
            children=(
                Playlist(name="Friday", entries=(A,)),
                Folder(name="Old", children=(Playlist(name="Saturday", entries=(B, C)),)),
            ),
        ),
        Smartlist(name="Peak time", rules=(Rule(field="bpm", operator="gte", values=(128,)),)),
        Playlist(name="AC/DC", entries=(A,)),
        Playlist(name="Mix", entries=(A, B, C, D, E)),
    )


def edit(*operations: PlaylistOperation) -> tuple[tuple[Node, ...], tuple[NodeChange, ...]]:
    result = edit_playlists(tree(), operations, PATHS)
    return result.nodes, result.changes


def at(nodes: tuple[Node, ...], *names: str) -> Node:
    node: Node | None = None
    children: tuple[Node, ...] = nodes
    for name in names:
        node = next(n for n in children if n.name == name)
        children = node.children if isinstance(node, Folder) else ()
    assert node is not None
    return node


def entries(node: Node) -> tuple[TrackId, ...]:
    assert isinstance(node, Playlist)
    return node.entries


def test_create_at_position_then_add_by_path() -> None:
    nodes, changes = edit(
        Create(kind="playlist", name="Sunday", parent="Sets", position=0),
        Add(playlist="Sets/Sunday", tracks=(A, B)),
    )

    sets = at(nodes, "Sets")
    assert isinstance(sets, Folder)
    assert [c.name for c in sets.children] == ["Sunday", "Friday", "Old"]
    assert entries(sets.children[0]) == (A, B)
    assert changes == (
        NodeChange(
            change="added",
            path=("Sets", "Sunday"),
            kind="playlist",
            entries_added=(PATHS[A], PATHS[B]),
        ),
    )


def test_create_smartlist_with_rules() -> None:
    nodes, _ = edit(
        Create(kind="smartlist", name="Fast", match="any", rules=("bpm>=140", "genre=Techno"))
    )

    fast = at(nodes, "Fast")
    assert isinstance(fast, Smartlist)
    assert fast.match is MatchMode.ANY
    assert [r.operator for r in fast.rules] == ["gte", "equals"]


def test_parent_must_be_a_folder() -> None:
    with pytest.raises(InvalidArgumentError, match="operation 0: 'Sets/Friday' is not a folder"):
        edit(Create(kind="playlist", name="X", parent="Sets/Friday"))


def test_empty_name_refused() -> None:
    with pytest.raises(InvalidArgumentError, match="empty"):
        edit(Rename(node="Sets", name="  "))


def test_add_unique_and_at_position() -> None:
    nodes, changes = edit(Add(playlist="Sets/Friday", tracks=(B, A, B), position=0, unique=True))

    assert entries(at(nodes, "Sets", "Friday")) == (B, A)
    assert changes[0].entries_added == (PATHS[B],)


def test_add_repeats_without_unique() -> None:
    nodes, _ = edit(Add(playlist="Sets/Friday", tracks=(A,)))

    assert entries(at(nodes, "Sets", "Friday")) == (A, A)


def test_add_to_smartlist_or_folder_refused() -> None:
    with pytest.raises(InvalidArgumentError, match="smartlist, not a playlist"):
        edit(Add(playlist="Peak time", tracks=(A,)))
    with pytest.raises(InvalidArgumentError, match="folder, not a playlist"):
        edit(Add(playlist="Sets", tracks=(A,)))


def test_unknown_track() -> None:
    with pytest.raises(NotFoundError, match="operation 0"):
        edit(Add(playlist="Sets/Friday", tracks=(new_track_id(),)))


def test_remove_one_of_two_copies() -> None:
    nodes, changes = edit(
        Add(playlist="Sets/Friday", tracks=(B, A)), Remove(playlist="Sets/Friday", positions=(2,))
    )

    assert entries(at(nodes, "Sets", "Friday")) == (A, B)
    assert changes[0].entries_added == (PATHS[B],)


def test_reorder_to_the_top() -> None:
    nodes, changes = edit(Reorder(playlist="Mix", positions=(3, 4), to=0))

    assert entries(at(nodes, "Mix")) == (D, E, A, B, C)
    assert changes == (
        NodeChange(change="updated", path=("Mix",), kind="playlist", reordered=True),
    )


def test_entry_position_out_of_range() -> None:
    with pytest.raises(InvalidArgumentError, match="entry position 5"):
        edit(Remove(playlist="Mix", positions=(5,)))
    with pytest.raises(InvalidArgumentError, match="position 5 is out of range"):
        edit(Reorder(playlist="Mix", positions=(0,), to=5))


def test_reference_by_id_reaches_a_name_with_a_slash() -> None:
    nodes = tree()
    acdc = nodes[2]

    result = edit_playlists(nodes, [Rename(node=str(acdc.id), name="ACDC")], PATHS)

    assert result.changes == (
        NodeChange(change="updated", path=("ACDC",), kind="playlist", renamed_from=("AC/DC",)),
    )


def test_unknown_node_names_the_operation() -> None:
    with pytest.raises(
        UnknownPlaylistError, match="operation 1: no playlist or folder at 'Sets/Nope'"
    ) as error:
        edit(Rename(node="Sets", name="Sets"), Delete(node="Sets/Nope"))
    assert error.value.operation == 1


def test_rename_listed_with_old_path() -> None:
    _, changes = edit(Rename(node="Sets/Old/Saturday", name="Saturday night"))

    assert changes == (
        NodeChange(
            change="updated",
            path=("Sets", "Old", "Saturday night"),
            kind="playlist",
            renamed_from=("Sets", "Old", "Saturday"),
        ),
    )


def test_move_keeps_id_and_lists_the_subtree() -> None:
    before = tree()
    old = at(before, "Sets", "Old")

    result = edit_playlists(before, [Move(node="Sets/Old", parent=None, position=0)], PATHS)

    assert result.nodes[0].id == old.id
    assert [c.path for c in result.changes] == [("Old",), ("Old", "Saturday")]
    assert all(c.change == "updated" for c in result.changes)


def test_folder_into_itself_refused() -> None:
    with pytest.raises(InvalidArgumentError, match="into itself"):
        edit(Move(node="Sets", parent="Sets/Old"))


def test_delete_folder_lists_everything_removed_and_later_operations_miss_it() -> None:
    _, changes = edit(Delete(node="Sets/Old"))

    assert [(c.change, c.path) for c in changes] == [
        ("removed", ("Sets", "Old")),
        ("removed", ("Sets", "Old", "Saturday")),
    ]
    with pytest.raises(UnknownPlaylistError):
        edit(Delete(node="Sets/Old"), Rename(node="Sets/Old/Saturday", name="X"))


def test_rules_replaced() -> None:
    nodes, changes = edit(
        SetRules(
            smartlist="Peak time",
            rules=("bpm>=128", Rule(field="energy", operator="gte", values=(7,))),
            match="all",
        )
    )

    peak = at(nodes, "Peak time")
    assert isinstance(peak, Smartlist)
    assert [r.field for r in peak.rules] == ["bpm", "energy"]
    assert changes == (NodeChange(change="updated", path=("Peak time",), kind="smartlist"),)


def test_refused_rule_named() -> None:
    with pytest.raises(InvalidArgumentError, match="bpm>=fast"):
        edit(SetRules(smartlist="Peak time", rules=("bpm>=fast",)))
    with pytest.raises(InvalidArgumentError, match="not a smartlist"):
        edit(SetRules(smartlist="Mix", rules=()))


def test_no_operations_refused() -> None:
    with pytest.raises(InvalidArgumentError):
        edit_playlists(tree(), [], PATHS)


def test_no_change_is_empty() -> None:
    assert edit(Rename(node="Sets", name="Sets"))[1] == ()


# Crates


def crate_edit(*operations: PlaylistOperation) -> tuple[tuple[Node, ...], tuple[NodeChange, ...]]:
    result = edit_playlists((*tree(), Crate(name="Techno", tracks=(A, B))), operations, PATHS)
    return result.nodes, result.changes


def held(node: Node) -> tuple[TrackId, ...]:
    assert isinstance(node, Crate)
    return node.tracks


def test_crate_created() -> None:
    nodes, changes = edit(Create(kind="crate", name="House"))

    assert held(at(nodes, "House")) == ()
    assert changes == (NodeChange(change="added", path=("House",), kind="crate"),)


def test_held_track_skipped_in_a_crate() -> None:
    nodes, changes = crate_edit(Add(playlist="Techno", tracks=(A, C, C)))

    assert held(at(nodes, "Techno")) == (A, B, C)
    assert changes == (
        NodeChange(
            change="updated", path=("Techno",), kind="crate", entries_added=("/music/c.mp3",)
        ),
    )


def test_position_on_a_crate_refused() -> None:
    with pytest.raises(InvalidArgumentError, match=r"operation 0: .*no position"):
        crate_edit(Add(playlist="Techno", tracks=(C,), position=0))


def test_track_removed_from_a_crate() -> None:
    nodes, changes = crate_edit(Remove(playlist="Techno", tracks=(A,)))

    assert held(at(nodes, "Techno")) == (B,)
    assert changes[0].entries_removed == ("/music/a.mp3",)


@pytest.mark.parametrize(
    "operation",
    [
        Remove(playlist="Techno", tracks=(C,)),
        Remove(playlist="Techno", positions=(0,)),
        Remove(playlist="Mix", tracks=(A,)),
        Reorder(playlist="Techno", positions=(0,), to=1),
    ],
    ids=["not held", "positions on a crate", "tracks on a playlist", "reorder"],
)
def test_crate_operations_refused(operation: PlaylistOperation) -> None:
    with pytest.raises(InvalidArgumentError):
        crate_edit(operation)
