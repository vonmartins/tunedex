"""``tunedex folders``: the library's music folders, which ``tunedex scan`` scans."""

import json
from pathlib import Path
from typing import Annotated

import typer

from tunedex import query
from tunedex.cli import _console, _options, _paths
from tunedex.cli._console import Line
from tunedex.cli._flow import home_of, reported_errors, run
from tunedex.query import documents

app = typer.Typer(
    rich_markup_mode="markdown",
    help="Without a command, list the library folders that tunedex scan scans; add and"
    " remove them.",
    invoke_without_command=True,
)

Folders = Annotated[list[Path], typer.Argument(help="Music folders.", show_default=False)]


@app.callback()
def folders(
    ctx: typer.Context, as_json: _options.Json = False, _no_color: _options.NoColor = False
) -> None:
    """List the library folders, and whether each is on this computer now.

    Example: tunedex folders
    """
    if ctx.invoked_subcommand is not None:
        return
    home = home_of(ctx)
    with reported_errors(as_json), home.engine() as engine:
        listed = query.library_folders(engine.store)
    if as_json:
        typer.echo(json.dumps(documents.folders_document(listed), ensure_ascii=False, indent=2))
        return
    if not listed:
        _console.echo("No library folders. Add one with: tunedex folders add ~/Music")
        return
    lines: list[Line] = []
    for f in listed:
        marks = [mark for mark, on in (("main", f.main), ("not found", not f.found)) if on]
        text = f.path + (f"  ({', '.join(marks)})" if marks else "")
        lines.append((text, None if f.found else "missing"))
    _console.echo_lines(lines)


@app.command("add")
def add(
    ctx: typer.Context,
    paths: Folders,
    apply: _options.Apply = False,
    yes: _options.Yes = False,
    as_json: _options.Json = False,
    _no_color: _options.NoColor = False,
) -> None:
    """Add music folders. One that holds library folders replaces them.

    Example: tunedex folders add ~/Music --apply
    """
    with reported_errors(as_json):
        chosen = [_paths.folder(path) for path in paths]
    run(ctx, lambda engine: engine.plan_folders(add=chosen), apply=apply, yes=yes, as_json=as_json)


@app.command("remove")
def remove(
    ctx: typer.Context,
    paths: Folders,
    apply: _options.Apply = False,
    yes: _options.Yes = False,
    as_json: _options.Json = False,
    _no_color: _options.NoColor = False,
) -> None:
    """Remove library folders. Their tracks stay in the library as they are.

    Example: tunedex folders remove /media/old/Music --apply
    """
    chosen = [_paths.file(path) for path in paths]
    run(
        ctx, lambda engine: engine.plan_folders(remove=chosen), apply=apply, yes=yes,
        as_json=as_json,
    )  # fmt: skip


@app.command("main")
def main(
    ctx: typer.Context,
    path: Annotated[
        Path, typer.Argument(help="A library folder, listed or not yet.", show_default=False)
    ],
    apply: _options.Apply = False,
    yes: _options.Yes = False,
    as_json: _options.Json = False,
    _no_color: _options.NoColor = False,
) -> None:
    """Make a library folder the main one, where tunedex organize moves the files.

    Example: tunedex folders main /mnt/big/Music --apply
    """
    chosen = _paths.file(path)
    run(ctx, lambda engine: engine.plan_folders(main=chosen), apply=apply, yes=yes, as_json=as_json)
