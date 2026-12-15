"""``tunedex organize``: move the tracks' files into one folder, laid out by their tags."""

from pathlib import Path
from typing import Annotated

import typer

from tunedex.cli import _options, _paths
from tunedex.cli._flow import home_of, reported_errors, run
from tunedex.home import RULES
from tunedex.planning.organizing import chosen_pattern, chosen_unsorted
from tunedex.renaming import DEFAULT_PATH_PATTERN, DEFAULT_UNSORTED


def organize(
    ctx: typer.Context,
    pattern: Annotated[
        str | None,
        typer.Option(
            "--pattern",
            help="Path pattern, folders separated by /, such as"
            " '{genre|Unsorted}/{artist}/{artist} - {title}'. Default: the organize pattern of"
            f" {RULES} in the tunedex home, else '{DEFAULT_PATH_PATTERN}'.",
            show_default=False,
        ),
    ] = None,
    to: Annotated[
        Path | None,
        typer.Option(
            "--to",
            help="Folder to move the files into. Default: the main library folder"
            " (tunedex folders).",
            show_default=False,
        ),
    ] = None,
    unsorted: Annotated[
        str | None,
        typer.Option(
            "--unsorted",
            help="Folder of the destination for the tracks the pattern cannot name (a field"
            " with no value and no fallback, or an empty name); they keep their file name."
            ' "" skips them instead. Default: the organize unsorted folder of'
            f" {RULES} in the tunedex home, else '{DEFAULT_UNSORTED}'.",
            show_default=False,
        ),
    ] = None,
    clean: Annotated[
        bool,
        typer.Option(
            "--clean",
            help="Also move to the system trash the files of the library folders that are"
            " neither audio nor playlists (.asd, images, .txt...). A snapshot restore does"
            " not bring them back.",
        ),
    ] = False,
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
    """Move the tracks' files into the main library folder, at paths from their tags.

    Every track of the library moves, wherever its file is, unless the selection
    options choose some. Folders are created as needed, and the ones left empty inside
    the library folders are removed. Tracks the pattern cannot name go to the Unsorted
    folder of the destination. Nothing is ever overwritten. On one drive a move is
    a rename; to another drive the file is copied and checked before the original goes.
    The library follows; other apps that list the files keep the old paths.

    Example: tunedex organize --pattern "{genre|Unsorted}/{artist} - {title}"

    Example: tunedex organize --clean --apply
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
        destination = None if to is None else _paths.folder(to)
        rules_file = home_of(ctx).rules_file
        chosen = chosen_pattern(pattern, rules_file)
        folder = chosen_unsorted(unsorted, rules_file)
    run(
        ctx,
        lambda engine: engine.plan_organize(
            chosen, to=destination, selection=selected, clean=clean, unsorted=folder
        ),
        apply=apply,
        yes=yes,
        as_json=as_json,
    )
