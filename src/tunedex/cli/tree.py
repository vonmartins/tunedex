"""``tunedex playlist``, ``crate``, ``smartlist`` and ``folder``: edit the playlist tree.

Each command plans one playlist edit, applied like any other plan. Positions on the
command line count from 1.
"""

import json
from pathlib import Path
from typing import Annotated

import typer

from tunedex import query
from tunedex.cli import _console, _options, _tree
from tunedex.cli._console import Line
from tunedex.cli._flow import fail, home_of, reported_errors, run
from tunedex.model.ids import TrackId
from tunedex.model.playlist import Smartlist
from tunedex.planning import Engine, Plan
from tunedex.planning.model import NodeKind
from tunedex.planning.playlists import (
    Add,
    Create,
    Delete,
    Move,
    PlaylistOperation,
    Remove,
    Rename,
    Reorder,
    RuleSpec,
    SetRules,
)
from tunedex.query import documents
from tunedex.store import Store

_NOUNS: dict[NodeKind, str] = {
    "playlist": "playlist",
    "crate": "crate",
    "smartlist": "smartlist",
    "folder": "folder of the playlist tree",
}

Name = Annotated[str, typer.Argument(help="The new name.", show_default=False)]
In = Annotated[
    str | None,
    typer.Option("--in", help="The folder to put it in, by path or id.", show_default=False),
]
Position = Annotated[
    int | None,
    typer.Option(
        "--position", help="Its place among the others, from 1. Default: last.", show_default=False
    ),
]
Rules = Annotated[
    list[str] | None,
    typer.Option(
        "--rule",
        "-r",
        help="A rule, written as a --where expression such as bpm>=170; repeatable.",
        show_default=False,
    ),
]
Match = Annotated[
    str | None,
    typer.Option(
        "--match", help="all: every rule must hold (default); any: one is enough.",
        show_default=False,
    ),
]  # fmt: skip
Sort = Annotated[
    str | None,
    typer.Option(
        "--sort",
        help="Add in this order, by a field as in --where. Default: artist, title, path.",
        show_default=False,
    ),
]
Descending = Annotated[
    bool, typer.Option("--descending", help="With --sort: largest or last first.")
]


def _node_argument(kind: NodeKind) -> object:
    return typer.Argument(help=f"The {_NOUNS[kind]}, by path such as Sets/Friday or id.")


def _plan(engine: Engine, operation: PlaylistOperation) -> Plan:
    return engine.plan_playlists([operation])


def _chosen(
    store: Store, selected: query.Selection, sort: str | None = None, descending: bool = False
) -> list[TrackId]:
    """The selected tracks' ids, in the order ``tunedex list`` prints them."""
    if selected.empty:
        fail("choose the tracks with --track, --where, --any, --search, --under, -p, --source"
             " or --missing")  # fmt: skip
    rows = query.select_rows(
        store,
        tracks=selected.tracks,
        where=selected.where,
        any_of=selected.any_of,
        search=selected.search,
        under=selected.under,
        playlists=selected.playlists,
        sources=selected.sources,
        missing=selected.missing,
        sort=None if sort is None else query.Sort(sort, descending),
    )
    ids = [track.id for track, _ in rows]
    return list(dict.fromkeys(ids))


# Commands every group has.


def _add_shared(app: typer.Typer, kind: NodeKind) -> None:
    node_help = _node_argument(kind)
    noun = _NOUNS[kind]

    def rename(
        ctx: typer.Context,
        node: Annotated[str, node_help],
        name: Name,
        apply: _options.Apply = False,
        yes: _options.Yes = False,
        as_json: _options.Json = False,
        _no_color: _options.NoColor = False,
    ) -> None:
        def make(engine: Engine) -> Plan:
            found = _tree.find_kind(engine.store, node, kind, "rename")
            return _plan(engine, Rename(node=found.id, name=name))

        run(ctx, make, apply=apply, yes=yes, as_json=as_json)

    def move(
        ctx: typer.Context,
        node: Annotated[str, node_help],
        into: In = None,
        top: Annotated[bool, typer.Option("--top", help="Move it to the top of the tree.")] = False,
        position: Position = None,
        apply: _options.Apply = False,
        yes: _options.Yes = False,
        as_json: _options.Json = False,
        _no_color: _options.NoColor = False,
    ) -> None:
        if into is not None and top:
            with reported_errors(as_json):
                fail("give --in or --top, not both")

        def make(engine: Engine) -> Plan:
            found = _tree.find_kind(engine.store, node, kind, "move")
            parent = None if top else found.parent if into is None else into
            parent_id = _tree.folder_id(engine.store, parent)
            others = [n for n in _tree.children(found.library, parent_id) if str(n.id) != found.id]
            at = _tree.optional_index(position, len(others))
            return _plan(engine, Move(node=found.id, parent=parent_id, position=at))

        run(ctx, make, apply=apply, yes=yes, as_json=as_json)

    def delete(
        ctx: typer.Context,
        node: Annotated[str, node_help],
        apply: _options.Apply = False,
        yes: _options.Yes = False,
        as_json: _options.Json = False,
        _no_color: _options.NoColor = False,
    ) -> None:
        def make(engine: Engine) -> Plan:
            found = _tree.find_kind(engine.store, node, kind, "delete")
            return _plan(engine, Delete(node=found.id))

        run(ctx, make, apply=apply, yes=yes, as_json=as_json)

    def show(
        ctx: typer.Context,
        node: Annotated[str, node_help],
        as_json: _options.Json = False,
        _no_color: _options.NoColor = False,
    ) -> None:
        with reported_errors(as_json), home_of(ctx).engine() as engine:
            view = _tree.find_kind(engine.store, node, kind, "show").view
        if as_json:
            document = documents.playlist_document(view)
            typer.echo(json.dumps(document, ensure_ascii=False, indent=2))
            return
        _console.echo_lines(_view_lines(view))

    rename.__doc__ = f"Rename a {noun}.\n\nExample: tunedex {kind} rename {_example(kind)} New"
    move.__doc__ = (
        f"Move a {noun} into a folder, to the top, or to another place among its"
        f" neighbours.\n\nExample: tunedex {kind} move {_example(kind)} --in Archive"
    )
    delete.__doc__ = (
        f"Delete a {noun}"
        + (" and everything in it" if kind == "folder" else "")
        + f". The tracks stay in the library.\n\nExample: tunedex {kind} delete {_example(kind)}"
    )
    show.__doc__ = f"Show a {noun}.\n\nExample: tunedex {kind} show {_example(kind)}"
    for command in (rename, move, delete, show):
        app.command(command.__name__)(command)


def _example(kind: NodeKind) -> str:
    return {
        "playlist": "Sets/Friday",
        "crate": "Techno",
        "smartlist": '"Fast DnB"',
        "folder": "Sets",
    }[kind]


def _view_lines(view: query.NodeView) -> list[Line]:
    lines: list[Line] = [(f"{view.path}  ({view.kind})", "heading"), (f"id: {view.id}", None)]
    if view.tracks is not None:
        noun = "track" if view.tracks == 1 else "tracks"
        text = f"{view.tracks} {noun}"
        if view.entries is not None and view.entries != view.tracks:
            text += f", {view.entries} entries"
        lines.append((text, None))
    if view.match is not None:
        lines.append((f"match: {view.match}", None))
        lines.append(("rules:" + ("" if view.rules else " none"), None))
        for rule in view.rules or ():
            shown = rule.where or f"{rule.field} {rule.op} {list(rule.values)}"
            lines.append((f"  {shown}", None))
    return lines


def _create_command(app: typer.Typer, kind: NodeKind) -> None:
    def create(
        ctx: typer.Context,
        name: Annotated[str, typer.Argument(help="Its name.", show_default=False)],
        into: In = None,
        position: Position = None,
        rule: Rules = None,
        match: Match = None,
        apply: _options.Apply = False,
        yes: _options.Yes = False,
        as_json: _options.Json = False,
        _no_color: _options.NoColor = False,
    ) -> None:
        def make(engine: Engine) -> Plan:
            parent = _tree.folder_id(engine.store, into)
            siblings = _tree.children(engine.store.load_library(), parent)
            at = _tree.optional_index(position, len(siblings))
            operation = Create(
                kind=kind, name=name, parent=parent, position=at, match=match,
                rules=tuple(rule or ()),
            )  # fmt: skip
            return _plan(engine, operation)

        run(ctx, make, apply=apply, yes=yes, as_json=as_json)

    if kind != "smartlist":
        # Only a smartlist has rules: hide the options from the others' signatures.
        def plain(
            ctx: typer.Context,
            name: Annotated[str, typer.Argument(help="Its name.", show_default=False)],
            into: In = None,
            position: Position = None,
            apply: _options.Apply = False,
            yes: _options.Yes = False,
            as_json: _options.Json = False,
            _no_color: _options.NoColor = False,
        ) -> None:
            create(ctx, name, into, position, None, None, apply, yes, as_json)

        plain.__doc__ = (
            f"Create an empty {_NOUNS[kind]}, at the top or in a folder.\n\n"
            f"Example: tunedex {kind} create {_example(kind).rpartition('/')[2]} --in Gigs"
        )
        app.command("create")(plain)
        return
    create.__doc__ = (
        "Create a smartlist: the tracks its rules select, kept up to date.\n\n"
        'Example: tunedex smartlist create "Fast DnB" --rule "genre=Drum And Bass"'
        ' --rule "bpm>=172"'
    )
    app.command("create")(create)


def _group(kind: NodeKind, help_text: str) -> typer.Typer:
    app = typer.Typer(rich_markup_mode="markdown", help=help_text, no_args_is_help=True)
    _create_command(app, kind)
    _add_shared(app, kind)
    return app


playlist_app = _group(
    "playlist",
    "Create and edit playlists: ordered lists of tracks, which may repeat a track.",
)
crate_app = _group("crate", "Create and edit crates: sets of tracks, with no order.")
smartlist_app = _group(
    "smartlist", "Create and edit smartlists: the tracks that a set of rules selects."
)
folder_app = _group("folder", "Create and edit the folders of the playlist tree.")


# Playlist entries.

Positions = Annotated[
    list[int] | None,
    typer.Argument(help="Entry positions, counted from 1.", show_default=False),
]


@playlist_app.command("add")
def playlist_add(
    ctx: typer.Context,
    node: Annotated[str, _node_argument("playlist")],
    track: _options.Tracks = None,
    where: _options.Where = None,
    any_of: _options.AnyOf = None,
    search: _options.Search = None,
    under: _options.Under = None,
    playlist: _options.Playlists = None,
    source: _options.Sources = None,
    missing: _options.Missing = False,
    sort: Sort = None,
    descending: Descending = False,
    position: Annotated[
        int | None,
        typer.Option("--position", help="Insert at this entry, from 1. Default: at the end."),
    ] = None,
    unique: Annotated[
        bool, typer.Option("--unique", help="Skip the tracks the playlist already holds.")
    ] = False,
    apply: _options.Apply = False,
    yes: _options.Yes = False,
    as_json: _options.Json = False,
    _no_color: _options.NoColor = False,
) -> None:
    """Add the chosen tracks to a playlist, in the order tunedex list prints them.

    Example: tunedex playlist add Sets/Friday --search rodhad --sort bpm
    """
    with reported_errors(as_json):
        selected = _selection(track, where, any_of, search, under, playlist, source, missing)

    def make(engine: Engine) -> Plan:
        found = _tree.find_kind(engine.store, node, "playlist", "add")
        at = _tree.optional_index(position, len(found.entries))
        tracks = _chosen(engine.store, selected, sort, descending)
        return _plan(
            engine, Add(playlist=found.id, tracks=tuple(tracks), position=at, unique=unique)
        )

    run(ctx, make, apply=apply, yes=yes, as_json=as_json)


@playlist_app.command("remove")
def playlist_remove(
    ctx: typer.Context,
    node: Annotated[str, _node_argument("playlist")],
    positions: Positions = None,
    track: _options.Tracks = None,
    where: _options.Where = None,
    any_of: _options.AnyOf = None,
    search: _options.Search = None,
    under: _options.Under = None,
    playlist: _options.Playlists = None,
    source: _options.Sources = None,
    missing: _options.Missing = False,
    apply: _options.Apply = False,
    yes: _options.Yes = False,
    as_json: _options.Json = False,
    _no_color: _options.NoColor = False,
) -> None:
    """Remove entries of a playlist: by position, or every entry of the chosen tracks.

    Example: tunedex playlist remove Sets/Friday 1 3

    Example: tunedex playlist remove Sets/Friday --where "bpm<120"
    """
    with reported_errors(as_json):
        selected = _selection(track, where, any_of, search, under, playlist, source, missing)
        if bool(positions) == (not selected.empty):
            fail("give entry positions or tracks to remove, not both")

    def make(engine: Engine) -> Plan:
        found = _tree.find_kind(engine.store, node, "playlist", "remove")
        if positions:
            gone = [_tree.index(p, len(found.entries), space="entry") for p in positions]
        else:
            chosen = set(_chosen(engine.store, selected))
            gone = [i for i, track_id in enumerate(found.entries) if track_id in chosen]
        return _plan(engine, Remove(playlist=found.id, positions=tuple(gone)))

    run(ctx, make, apply=apply, yes=yes, as_json=as_json)


@playlist_app.command("reorder")
def playlist_reorder(
    ctx: typer.Context,
    node: Annotated[str, _node_argument("playlist")],
    positions: Annotated[
        list[int], typer.Argument(help="Entry positions to move, from 1.", show_default=False)
    ],
    to: Annotated[
        int,
        typer.Option(
            "--to", help="Where the first moved entry ends up, from 1.", show_default=False
        ),
    ],
    apply: _options.Apply = False,
    yes: _options.Yes = False,
    as_json: _options.Json = False,
    _no_color: _options.NoColor = False,
) -> None:
    """Move entries of a playlist together to another place, in the order given.

    Example: tunedex playlist reorder Sets/Friday 3 --to 1
    """

    def make(engine: Engine) -> Plan:
        found = _tree.find_kind(engine.store, node, "playlist", "reorder")
        count = len(found.entries)
        moved = [_tree.index(p, count, space="entry") for p in positions]
        if len(set(moved)) != len(moved):
            fail("an entry position is given twice")
        at = _tree.index(to, count - len(moved), space="insert")
        return _plan(engine, Reorder(playlist=found.id, positions=tuple(moved), to=at))

    run(ctx, make, apply=apply, yes=yes, as_json=as_json)


# Crate tracks.


@crate_app.command("add")
def crate_add(
    ctx: typer.Context,
    node: Annotated[str, _node_argument("crate")],
    track: _options.Tracks = None,
    where: _options.Where = None,
    any_of: _options.AnyOf = None,
    search: _options.Search = None,
    under: _options.Under = None,
    playlist: _options.Playlists = None,
    source: _options.Sources = None,
    missing: _options.Missing = False,
    apply: _options.Apply = False,
    yes: _options.Yes = False,
    as_json: _options.Json = False,
    _no_color: _options.NoColor = False,
) -> None:
    """Add the chosen tracks to a crate; the ones it holds stay as they are.

    Example: tunedex crate add Techno --where "genre=Techno"
    """
    with reported_errors(as_json):
        selected = _selection(track, where, any_of, search, under, playlist, source, missing)

    def make(engine: Engine) -> Plan:
        found = _tree.find_kind(engine.store, node, "crate", "add")
        tracks = _chosen(engine.store, selected)
        return _plan(engine, Add(playlist=found.id, tracks=tuple(tracks)))

    run(ctx, make, apply=apply, yes=yes, as_json=as_json)


@crate_app.command("remove")
def crate_remove(
    ctx: typer.Context,
    node: Annotated[str, _node_argument("crate")],
    track: _options.Tracks = None,
    where: _options.Where = None,
    any_of: _options.AnyOf = None,
    search: _options.Search = None,
    under: _options.Under = None,
    playlist: _options.Playlists = None,
    source: _options.Sources = None,
    missing: _options.Missing = False,
    apply: _options.Apply = False,
    yes: _options.Yes = False,
    as_json: _options.Json = False,
    _no_color: _options.NoColor = False,
) -> None:
    """Remove the chosen tracks from a crate; the ones it does not hold are left out.

    Example: tunedex crate remove Techno --where "bpm<120"
    """
    with reported_errors(as_json):
        selected = _selection(track, where, any_of, search, under, playlist, source, missing)

    def make(engine: Engine) -> Plan:
        found = _tree.find_kind(engine.store, node, "crate", "remove")
        held = set(found.entries)
        tracks = [t for t in _chosen(engine.store, selected) if t in held]
        return _plan(engine, Remove(playlist=found.id, tracks=tuple(tracks)))

    run(ctx, make, apply=apply, yes=yes, as_json=as_json)


# Smartlist rules.


@smartlist_app.command("rules")
def smartlist_rules(
    ctx: typer.Context,
    node: Annotated[str, _node_argument("smartlist")],
    rule: Rules = None,
    match: Match = None,
    apply: _options.Apply = False,
    yes: _options.Yes = False,
    as_json: _options.Json = False,
    _no_color: _options.NoColor = False,
) -> None:
    """Replace a smartlist's rules, its match mode, or both.

    Example: tunedex smartlist rules "Fast DnB" --rule "bpm>=174"
    """
    if not rule and match is None:
        with reported_errors(as_json):
            fail("give the new rules with --rule, or --match")

    def make(engine: Engine) -> Plan:
        found = _tree.find_kind(engine.store, node, "smartlist", "rules")
        current = found.node
        assert isinstance(current, Smartlist)  # noqa: S101 - find_kind checked it
        # Without --rule only the match mode changes: the rules stay as they are.
        rules: tuple[RuleSpec, ...] = tuple(rule) if rule else current.rules
        return _plan(engine, SetRules(smartlist=found.id, rules=rules, match=match))

    run(ctx, make, apply=apply, yes=yes, as_json=as_json)


def _selection(
    track: list[str] | None,
    where: list[str] | None,
    any_of: list[str] | None,
    search: str | None,
    under: Path | None,
    playlist: list[str] | None,
    source: list[str] | None,
    missing: bool,
) -> query.Selection:
    return _options.selection(
        tracks=track,
        where=where,
        any_of=any_of,
        search=search,
        under=under,
        playlists=playlist,
        sources=source,
        missing=missing,
    )
