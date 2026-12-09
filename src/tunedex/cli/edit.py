"""``tunedex edit``: set fields and tags of chosen tracks by hand."""

from collections.abc import Sequence
from typing import Annotated, Any

import typer

from tunedex.cli import _options
from tunedex.cli._flow import fail, reported_errors, run
from tunedex.planning.editing import EDITABLE_FIELDS
from tunedex.query.where import text_value
from tunedex.rules.conditions import field_kind
from tunedex.rules.errors import RuleError


def edit(
    ctx: typer.Context,
    set_values: Annotated[
        list[str] | None,
        typer.Option(
            "--set",
            metavar="FIELD=VALUE",
            help="Set this field on every chosen track, such as genre=Techno or key=Am;"
            " repeatable.",
            show_default=False,
        ),
    ] = None,
    clear: Annotated[
        list[str] | None,
        typer.Option(
            "--clear", metavar="FIELD", help="Empty this field; repeatable.", show_default=False
        ),
    ] = None,
    add_tag: Annotated[
        list[str] | None,
        typer.Option("--add-tag", help="Add this tag; repeatable.", show_default=False),
    ] = None,
    remove_tag: Annotated[
        list[str] | None,
        typer.Option("--remove-tag", help="Remove this tag; repeatable.", show_default=False),
    ] = None,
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
    """Set fields and tags of the chosen tracks by hand, the same on every track.

    Fields: title, artist, album, album_artist, original_artist, genre, comment,
    grouping, composer, producer, lyricist, remixer, mix, label, extra1, extra2, year,
    track_number, disc_number, bpm, key (Open Key or musical, such as 1m or Am),
    energy (0-10), rating (0-5) and color (#RRGGBB). Choose the tracks with the
    selection options: an edit never covers the whole library by default. Only the
    library changes; write-tags writes the new values into the files.

    Example: tunedex edit --track ~/Music/a.mp3 --set genre=Techno --set year=2024

    Example: tunedex edit --playlist Sets/Friday --add-tag peak --apply
    """
    with reported_errors(as_json):
        selected = _options.selection(
            tracks=track,
            where=where,
            any_of=any_of,
            search=search,
            under=under,
            playlists=playlist,
            sources=source,
            missing=missing,
        )
        values = _values(set_values or (), clear or ())
    run(
        ctx,
        lambda engine: engine.plan_edit(
            selected, values, add_tags=add_tag or (), remove_tags=remove_tag or ()
        ),
        apply=apply,
        yes=yes,
        as_json=as_json,
    )


def _values(assignments: Sequence[str], cleared: Sequence[str]) -> dict[str, Any]:
    """``FIELD=VALUE`` texts and cleared fields as values; numbers are read as in --where."""
    values: dict[str, Any] = {}
    for text in assignments:
        name, sign, value = text.partition("=")
        name = name.strip()
        if not sign or not name:
            fail(f"--set {text!r}: expected FIELD=VALUE, such as genre=Techno")
        _once(values, name)
        values[name] = _typed(name, value.strip())
    for name in cleared:
        _once(values, name.strip())
        values[name.strip()] = None
    return values


def _once(values: dict[str, Any], name: str) -> None:
    if name in values:
        fail(f"{name} is given twice")


def _typed(name: str, value: str) -> Any:
    """``value`` as a number for number fields; the engine checks every field and value."""
    if not value:
        return None
    if name not in EDITABLE_FIELDS:
        return value  # refused by the engine, which names the editable fields
    try:
        return text_value(field_kind(name), value)
    except RuleError as error:
        fail(f"{name}: {error}")
