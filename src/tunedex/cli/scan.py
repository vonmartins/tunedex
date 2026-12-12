"""``tunedex scan``: bring the library in line with a music folder."""

from pathlib import Path
from typing import Annotated

import typer

from tunedex.cli import _options, _paths
from tunedex.cli._flow import reported_errors, run


def scan(
    ctx: typer.Context,
    folder: Annotated[
        Path | None,
        typer.Argument(
            help="Music folder to scan. Default: every library folder (tunedex folders).",
            show_default=False,
        ),
    ] = None,
    apply: _options.Apply = False,
    yes: _options.Yes = False,
    as_json: _options.Json = False,
    _no_color: _options.NoColor = False,
) -> None:
    """Add, update, move and mark missing the tracks of a music folder, or of every
    library folder.

    Tags are read from the files; the files are never changed. A library folder that is
    not on this computer now is skipped, and its tracks are left as they are.

    Example: tunedex scan ~/Music --apply
    """
    with reported_errors(as_json):
        root = _paths.optional_folder(folder)
    run(ctx, lambda engine: engine.plan_scan(root), apply=apply, yes=yes, as_json=as_json)
