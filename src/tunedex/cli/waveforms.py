"""``tunedex waveforms``: make the tracks' waveforms ahead of time, for apps to draw."""

import json
from typing import Annotated

import typer

from tunedex import query, waveform
from tunedex.cli import _console, _options
from tunedex.cli._console import Line
from tunedex.cli._flow import fail, home_of, reported_errors, stderr_is_interactive
from tunedex.cli._progress import StepProgress
from tunedex.cli.browse import home_short
from tunedex.model.unmapped import JSONValue
from tunedex.query import documents

KIND_CHOICES = {"overview": ("overview",), "detail": ("detail",), "both": waveform.KINDS}


def waveforms(
    ctx: typer.Context,
    track: _options.Tracks = None,
    where: _options.Where = None,
    any_of: _options.AnyOf = None,
    search: _options.Search = None,
    under: _options.Under = None,
    playlist: _options.Playlists = None,
    source: _options.Sources = None,
    missing: _options.Missing = False,
    kind: Annotated[
        str,
        typer.Option(
            "--kind",
            help="overview (1024 bins over the track), detail (150 bins a second) or both.",
        ),
    ] = "both",
    as_json: _options.Json = False,
    _no_color: _options.NoColor = False,
) -> None:
    """Make and cache the waveforms of the tracks, so that apps draw them at once.

    Every track, unless the selection options choose some. Only the cache in the
    tunedex home is written: the library and the audio files do not change. Needs the
    optional tunedex[waveforms] package.

    Example: tunedex waveforms --playlist Sets/Friday
    """
    home = home_of(ctx)
    with reported_errors(as_json):
        if kind not in KIND_CHOICES:
            fail(f"--kind {kind!r}: expected overview, detail or both")
        if not waveform.available():
            fail(
                "waveforms need the optional packages: pip install 'tunedex[waveforms]'"
                " (or uv tool install 'tunedex[waveforms]')",
                "unavailable",
            )
        # Imported here: the module needs the optional waveform dependencies.
        from tunedex.waveform.cache import WaveformCache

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
        with home.engine() as engine:
            tracks = query.select_tracks(engine.store, selected)
        cache = WaveformCache(home.waveform_folder)
        kinds = KIND_CHOICES[kind]
        entries: list[dict[str, JSONValue]] = []
        made = cached = 0
        without: list[str] = []
        progress = (
            StepProgress("Making waveforms of", "tracks") if stderr_is_interactive() else None
        )
        try:
            for done, chosen in enumerate(tracks):
                if progress is not None:
                    progress(done, len(tracks))
                # Asked before any is made: one decode makes both kinds.
                before = {each: cache.cached(chosen.path_origin, each) for each in kinds}
                for each in kinds:
                    was_cached = before[each]
                    found = cache.waveform(chosen.path_origin, each)
                    entries.append(
                        documents.waveform_entry(
                            chosen,
                            each,
                            None if found is None else str(found.path),
                            0 if found is None else found.bins,
                            None if found is None else found.bins_per_second,
                            None if found is None else found.duration_us,
                        )
                    )
                    if found is None:
                        if chosen.path_origin not in without:
                            without.append(chosen.path_origin)
                    elif was_cached:
                        cached += 1
                    else:
                        made += 1
        finally:
            if progress is not None:
                progress.clear()
    if as_json:
        document = documents.waveforms_document(entries)
        typer.echo(json.dumps(document, ensure_ascii=False, indent=2))
        return
    lines: list[Line] = [
        (f"Made {made} waveform{'' if made == 1 else 's'}; {cached} already cached.", "added")
    ]
    if without:
        noun = "track has" if len(without) == 1 else "tracks have"
        lines.append(
            (f"{len(without)} {noun} no waveform: the file is missing or unreadable.", "warning")
        )
        lines.extend((f"  {home_short(path)}", "missing") for path in without)
    _console.echo_lines(lines)
