"""``tunedex write-tags``: write the library's values into the tags of the tracks' files."""

import typer

from tunedex.cli import _options
from tunedex.cli._flow import reported_errors, run


def write_tags(
    ctx: typer.Context,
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
    """Write the library's tags into the audio files, so other apps and players see them.

    Only fields that differ are written: title, artist, album, album artist, genre, year,
    track and disc number, BPM, key, composer, remixer, label, comment, grouping and
    lyricist. Cover art and every other tag stay. MP3, FLAC, WAV and AIFF files are
    written; files changed since the last scan are skipped. A snapshot of the tags
    (target tags) is taken first, so the write can be undone.

    Without selection options, every track's file is in scope.

    Example: tunedex write-tags --under ~/Music/new --apply

    Example: tunedex write-tags --playlist Sets/Friday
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
    run(
        ctx,
        lambda engine: engine.plan_write_tags(selection=selected),
        apply=apply,
        yes=yes,
        as_json=as_json,
    )
