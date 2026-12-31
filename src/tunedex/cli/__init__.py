"""Command-line interface for tunedex.

This layer is thin: it parses arguments and calls into the core library.
The core must never import from this package.
"""

from importlib.metadata import version
from pathlib import Path
from typing import Annotated

import typer

from tunedex.cli import _console, export, imports, library, snapshot, tree
from tunedex.cli.browse import list_tracks, playlists, show, values
from tunedex.cli.dupes import dupes
from tunedex.cli.edit import edit
from tunedex.cli.enrich import enrich
from tunedex.cli.fix import fix
from tunedex.cli.organize import organize
from tunedex.cli.relocate import relocate
from tunedex.cli.rename import rename
from tunedex.cli.rpc import rpc
from tunedex.cli.scan import scan
from tunedex.cli.shift import CONTEXT as SHIFT_CONTEXT
from tunedex.cli.shift import shift
from tunedex.cli.status import status
from tunedex.cli.waveforms import waveforms
from tunedex.cli.write_tags import write_tags
from tunedex.home import Home, resolve_home

LIBRARY, PLAYLISTS, TAGS, APPS, SAFETY, CLIENTS = (
    "Library",
    "Playlists",
    "Change tags",
    "Other apps",
    "Safety",
    "For apps",
)

app = typer.Typer(
    rich_markup_mode="markdown",
    name="tunedex",
    help="Free, local-first, scriptable DJ library manager.",
    epilog=(
        "Commands that change something show a plan and write nothing unless --apply is"
        " given. --json prints one JSON document instead. Exit codes: 0 success (also a dry"
        " run or a declined plan), 1 error, 2 wrong usage."
    ),
    add_completion=False,
)
app.command(rich_help_panel=LIBRARY)(status)
app.command("list", rich_help_panel=LIBRARY)(list_tracks)
app.command(rich_help_panel=LIBRARY)(values)
app.command(rich_help_panel=LIBRARY)(show)
app.command(rich_help_panel=LIBRARY)(scan)
app.command(rich_help_panel=LIBRARY)(relocate)
app.command(rich_help_panel=LIBRARY, context_settings=SHIFT_CONTEXT)(shift)
app.command(rich_help_panel=PLAYLISTS)(playlists)
app.add_typer(tree.playlist_app, name="playlist", rich_help_panel=PLAYLISTS)
app.add_typer(tree.crate_app, name="crate", rich_help_panel=PLAYLISTS)
app.add_typer(tree.smartlist_app, name="smartlist", rich_help_panel=PLAYLISTS)
app.add_typer(tree.folder_app, name="folder", rich_help_panel=PLAYLISTS)
app.command(rich_help_panel=TAGS)(edit)
app.command(rich_help_panel=TAGS)(fix)
app.command(rich_help_panel=TAGS)(enrich)
app.command(rich_help_panel=TAGS)(dupes)
app.command("write-tags", rich_help_panel=TAGS)(write_tags)
app.command(rich_help_panel=TAGS)(rename)
app.command(rich_help_panel=TAGS)(organize)
app.add_typer(imports.app, name="import", rich_help_panel=APPS)
app.add_typer(export.app, name="export", rich_help_panel=APPS)
app.add_typer(snapshot.app, name="snapshot", rich_help_panel=SAFETY)
app.add_typer(library.app, name="library", rich_help_panel=LIBRARY)
app.command(rich_help_panel=CLIENTS)(rpc)
app.command(rich_help_panel=CLIENTS)(waveforms)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"tunedex {version('tunedex')}")
        raise typer.Exit


@app.callback(invoke_without_command=True)
def root(
    ctx: typer.Context,
    home: Annotated[
        Path | None,
        typer.Option(
            "--home",
            help="Directory for the library and the snapshots. Default: $TUNEDEX_HOME, else the"
            " user data directory.",
            show_default=False,
        ),
    ] = None,
    no_color: Annotated[
        bool,
        typer.Option("--no-color", help="Print without color. Also: NO_COLOR=1."),
    ] = False,
    _version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_version_callback,
            is_eager=True,
            help="Show the version and exit.",
        ),
    ] = False,
) -> None:
    """Free, local-first, scriptable DJ library manager."""
    _console.set_no_color(no_color)
    ctx.obj = Home(resolve_home(home))
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())


def main() -> None:
    """Console script entry point."""
    app()
