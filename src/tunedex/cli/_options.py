"""Options shared by several commands."""

import uuid
from pathlib import Path
from typing import Annotated

import typer

from tunedex import query
from tunedex.cli import _console, _paths

Apply = Annotated[bool, typer.Option("--apply", help="Apply the plan (asks for confirmation).")]
Yes = Annotated[bool, typer.Option("--yes", "-y", help="Do not ask for confirmation.")]
Json = Annotated[bool, typer.Option("--json", help="Print only a JSON document on stdout.")]
Under = Annotated[
    Path | None,
    typer.Option("--under", help="Only the tracks under this folder.", show_default=False),
]
Playlists = Annotated[
    list[str] | None,
    typer.Option(
        "--playlist",
        "-p",
        help="Playlist or folder path such as Techno/Peak, or its id; repeatable.",
        show_default=False,
    ),
]

Where = Annotated[
    list[str] | None,
    typer.Option(
        "--where",
        "-w",
        help="Only tracks where FIELD OP VALUE holds, such as bpm>=170 or title~remix."
        " Operators: = != ~ !~ > >= < <=. Repeatable; all must hold.",
        show_default=False,
    ),
]
AnyOf = Annotated[
    list[str] | None,
    typer.Option(
        "--any",
        help="Only tracks where at least one of these holds, such as --any artist= --any"
        " title=. Same syntax as --where; repeatable.",
        show_default=False,
    ),
]
Search = Annotated[
    str | None,
    typer.Option(
        "--search",
        "-s",
        help="Only tracks with every word in the title, artist, album, remixer, label,"
        " comment or file name, ignoring case and accents.",
        show_default=False,
    ),
]
Sources = Annotated[
    list[str] | None,
    typer.Option(
        "--source",
        help="Only tracks from this source, by name as status lists it or by kind such as"
        " mixxx; repeatable.",
        show_default=False,
    ),
]
Missing = Annotated[
    bool, typer.Option("--missing", help="Only tracks whose file is not on this computer.")
]
Tracks = Annotated[
    list[str] | None,
    typer.Option(
        "--track",
        "-t",
        help="Only this track, by id or by the path of its file; repeatable.",
        show_default=False,
    ),
]


def selection(
    *,
    tracks: list[str] | None,
    where: list[str] | None,
    any_of: list[str] | None,
    search: str | None,
    under: Path | None,
    playlists: list[str] | None,
    sources: list[str] | None,
    missing: bool,
) -> query.Selection:
    """The tracks the selection options choose, all of which must hold."""
    return query.Selection(
        tracks=None if not tracks else tuple(_track_ref(ref) for ref in tracks),
        where=tuple(query.parse_where(text) for text in where or ()),
        any_of=tuple(query.parse_where(text) for text in any_of or ()),
        search=search,
        under=_paths.optional_folder(under),
        playlists=tuple(playlists or ()),
        sources=tuple(sources or ()),
        missing=missing,
    )


def _track_ref(text: str) -> str:
    """A track id as given, or a file path made absolute as other path arguments are."""
    try:
        uuid.UUID(text)
    except ValueError:
        return str(_paths.file(Path(text)))
    return text


def _turn_color_off(value: bool) -> None:
    if value:
        _console.set_no_color(True)


# The root's --no-color, also accepted after a command's name.
NoColor = Annotated[
    bool,
    typer.Option(
        "--no-color",
        help="Print without color. Also: NO_COLOR=1.",
        callback=_turn_color_off,
        expose_value=False,
        hidden=True,
    ),
]
