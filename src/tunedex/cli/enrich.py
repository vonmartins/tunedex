"""``tunedex enrich``: tags from MusicBrainz for tracks AcoustID recognizes by their sound."""

from typing import Annotated

import typer

from tunedex.cli import _options
from tunedex.cli._flow import home_of, reported_errors, run, stderr_is_interactive
from tunedex.cli._progress import StepProgress
from tunedex.enrich.cache import Cache
from tunedex.enrich.service import Services
from tunedex.planning import Engine, Plan


def services(cache: Cache) -> Services:
    """The real services; tests replace this function."""
    return Services.create(cache)


def enrich(
    ctx: typer.Context,
    track: _options.Tracks = None,
    where: _options.Where = None,
    any_of: _options.AnyOf = None,
    search: _options.Search = None,
    under: _options.Under = None,
    playlist: _options.Playlists = None,
    source: _options.Sources = None,
    missing: _options.Missing = False,
    refresh: Annotated[
        bool,
        typer.Option("--refresh", help="Ask AcoustID and MusicBrainz again, ignoring the cache."),
    ] = False,
    apply: _options.Apply = False,
    yes: _options.Yes = False,
    as_json: _options.Json = False,
    _no_color: _options.NoColor = False,
) -> None:
    """Fill in tags from MusicBrainz for the tracks AcoustID recognizes by their sound.

    Sends each file's fingerprint (from fpcalc) to AcoustID, then asks MusicBrainz. The
    only command that uses the network; answers are cached in the tunedex home. Edits made
    in tunedex are kept, and audio files are never touched.

    Without selection options, every track is looked up.

    Example: tunedex enrich --under ~/Music/new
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
    home = home_of(ctx)
    # A home without a library has nothing to enrich: do not create one for the cache.
    cache_path = home.cache_file if home.exists else None

    def make_plan(engine: Engine) -> Plan:
        progress = StepProgress() if stderr_is_interactive() else None
        with Cache(cache_path, refresh=refresh) as cache:
            try:
                return engine.plan_enrich(services(cache), selection=selected, steps=progress)
            finally:
                if progress is not None:
                    progress.clear()

    run(ctx, make_plan, apply=apply, yes=yes, as_json=as_json)
