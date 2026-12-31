"""``tunedex list``, ``values``, ``show`` and ``playlists``: look at the library, change
nothing."""

import dataclasses
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated

import typer
from rich.cells import cell_len

from tunedex import query
from tunedex.adapters.losses import display_name
from tunedex.artwork import ArtworkCache
from tunedex.artwork.cache import CachedCover
from tunedex.cli import _console, _options, _paths
from tunedex.cli._console import Line
from tunedex.cli._flow import home_of, reported_errors
from tunedex.model.enrich import EnrichState
from tunedex.model.key import Key
from tunedex.model.paths import normalize_path
from tunedex.model.track import Track
from tunedex.planning.errors import InvalidArgumentError
from tunedex.planning.render import bpm_text, text_value
from tunedex.query import documents
from tunedex.store import NotFoundError

# Fields shown elsewhere in the track view, or not meant for people.
_NOT_LISTED = frozenset({"id", "path", "path_origin", "cues", "beatgrid", "unmapped", "enrich"})


def list_tracks(
    ctx: typer.Context,
    track: _options.Tracks = None,
    where: _options.Where = None,
    any_of: _options.AnyOf = None,
    search: _options.Search = None,
    under: _options.Under = None,
    playlist: _options.Playlists = None,
    source: _options.Sources = None,
    missing: _options.Missing = False,
    sort: Annotated[
        str | None,
        typer.Option(
            "--sort",
            help="Order by this field, as in --where, or by position in the one --playlist.",
            show_default=False,
        ),
    ] = None,
    descending: Annotated[
        bool, typer.Option("--descending", help="With --sort: largest or last first.")
    ] = False,
    offset: Annotated[
        int,
        typer.Option("--offset", help="Skip this many tracks of the result first.", min=0),
    ] = 0,
    limit: Annotated[
        int | None,
        typer.Option("--limit", help="List at most this many tracks.", min=1, show_default=False),
    ] = None,
    as_json: _options.Json = False,
    _no_color: _options.NoColor = False,
) -> None:
    """List the library's tracks, one per line, by artist and title.

    Example: tunedex list --where "genre=Techno" --where "bpm>130"

    Example: tunedex list --playlist Sets/Friday --sort position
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
        with home_of(ctx).engine() as engine:
            page = query.select_page(
                engine.store,
                tracks=selected.tracks,
                where=selected.where,
                any_of=selected.any_of,
                search=selected.search,
                under=selected.under,
                playlists=selected.playlists,
                sources=selected.sources,
                missing=selected.missing,
                sort=None if sort is None else query.Sort(sort, descending),
                offset=offset,
                limit=limit,
            )
    if as_json:
        document = documents.tracks_document(page.tracks, page.positions)
        typer.echo(json.dumps(document, ensure_ascii=False, indent=2))
        return
    shown = None if (offset, limit) == (0, None) else offset
    _console.echo_rows(_track_table(page.tracks, page=(page, shown)))


def values(
    ctx: typer.Context,
    field: Annotated[
        str,
        typer.Argument(help="A field, as in --where, such as genre or tags.", show_default=False),
    ],
    track: _options.Tracks = None,
    where: _options.Where = None,
    any_of: _options.AnyOf = None,
    search: _options.Search = None,
    under: _options.Under = None,
    playlist: _options.Playlists = None,
    source: _options.Sources = None,
    missing: _options.Missing = False,
    limit: Annotated[
        int | None,
        typer.Option("--limit", min=1, help="Only the N most held values.", show_default=False),
    ] = None,
    as_json: _options.Json = False,
    _no_color: _options.NoColor = False,
) -> None:
    """List the values a field takes among the tracks, with how many hold each.

    Values are grouped as --where compares them: FIELD=VALUE selects as many tracks
    as are counted.

    Example: tunedex values genre --playlist Sets/Friday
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
        with home_of(ctx).engine() as engine:
            found = query.field_values(engine.store, field, selected, limit=limit)
    if as_json:
        typer.echo(json.dumps(documents.values_document(found), ensure_ascii=False, indent=2))
        return
    rows = [(str(v.count), str(v.value)) for v in found.values]
    lines: list[Line] = [(line, None) for line in _console.columns(rows)]
    summary = f"{found.total} value" + ("" if found.total == 1 else "s")
    if found.empty:
        summary += f", {found.empty} track" + ("" if found.empty == 1 else "s") + " without one"
    _console.echo_lines([*lines, (summary, "secondary")])


def _length(duration_us: int) -> str:
    """A total length as H:MM:SS, or M:SS under an hour."""
    minutes, seconds = divmod(round(duration_us / 1_000_000), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def _track_table(
    tracks: Sequence[Track], *, page: tuple[query.TrackPage, int | None] | None = None
) -> list[list[Line]]:
    """The tracks as a table, then their count and length.

    With ``page``, a page of a selection and the offset it starts at (``None`` when it is
    the whole selection): the count and length are the selection's, and say which are
    shown.
    """
    if not tracks:
        if page is None or page[0].total == 0:
            return [[("No tracks.", None)]]
        return [[(f"No tracks on this page; the selection has {page[0].total}.", None)]]
    folder = common_folder([t.path for t in tracks])
    skip = 0 if folder is None else len(folder) + 1
    rows = [
        (
            _console.cut(t.artist or "", 28),
            _console.cut(t.title or Path(t.path).name, 40),
            bpm_text(t.bpm) if t.bpm else "",
            t.key.open_key() if t.key else "",
            text_value("duration_us", t.duration_us) if t.duration_us else "",
            t.path[skip:] if folder else home_short(t.path),
        )
        for t in tracks
    ]
    header = ("ARTIST", "TITLE", "BPM", "KEY", "TIME", "PATH")
    widths = [max(cell_len(row[i]) for row in (header, *rows)) for i in range(5)]
    right = (False, False, True, True, True)

    def cells(row: Sequence[str]) -> list[str]:
        padded = [_console.pad(c, widths[i], right=right[i]) for i, c in enumerate(row[:5])]
        return [*padded, row[5]]

    lines: list[list[Line]] = [[("  ".join(cells(header)), "header")]]
    for row in rows:
        artist, title, bpm, key, time, path = cells(row)
        lines.append(
            [
                (f"{artist}  {title}  ", None),
                (bpm, "bpm"),
                ("  ", None),
                (key, _console.key_kind(row[3]) if row[3] else None),
                ("  ", None),
                (f"{time}  {path}", "secondary"),
            ]
        )
    count, duration = len(tracks), sum(t.duration_us or 0 for t in tracks)
    shown = ""
    if page is not None:
        selected, start = page
        count, duration = selected.total, selected.duration_us
        if start is not None:
            shown = f"; showing {start + 1} to {start + len(tracks)}"
    noun = "track" if count == 1 else "tracks"
    where = "" if folder is None else f" in {home_short(folder)}/"
    lines.append([(f"{count} {noun}{where}, {_length(duration)}{shown}", "notice")])
    return lines


def common_folder(paths: Sequence[str]) -> str | None:
    """The deepest folder holding every path, or None when only a drive root does.

    Paths are normalized, with ``/`` on every system.
    """
    folders = [path.split("/")[:-1] for path in paths]
    common: list[str] = []
    for parts in zip(*folders, strict=False):
        if any(part != parts[0] for part in parts):
            break
        common.append(parts[0])
    # ["", "music"] is /music; ["C:", "Music"] is C:/Music; [""] and ["C:"] are roots.
    return "/".join(common) if len(common) >= 2 else None


def home_short(path: str) -> str:
    """``path`` with ``~`` for the user's home directory."""
    home = normalize_path(str(Path.home()))
    if path == home or path.startswith(home + "/"):
        return "~" + path[len(home) :]
    return path


def show(
    ctx: typer.Context,
    track: Annotated[
        str,
        typer.Argument(
            metavar="TRACK", help="Path of the track's file, or its id.", show_default=False
        ),
    ],
    artwork: Annotated[
        Path | None,
        typer.Option(
            "--artwork",
            help="Also save the track's cover, as embedded in its file, to this new file.",
            show_default=False,
        ),
    ] = None,
    as_json: _options.Json = False,
    _no_color: _options.NoColor = False,
) -> None:
    """Show everything tunedex knows about one track.

    Its tags, cues, loops, beat grid, playlists and the apps it was imported from.

    Example: tunedex show ~/Music/techno/a.flac

    Example: tunedex show ~/Music/techno/a.flac --artwork cover.jpg
    """
    home = home_of(ctx)
    saved: CachedCover | None = None
    with reported_errors(as_json), home.engine() as engine:
        try:
            view = query.track_view(engine.store, track)
        except NotFoundError:
            view = query.track_view(engine.store, str(_paths.file(Path(track))))
        if artwork is not None:
            saved = _save_cover(home.artwork_folder, view.track.path_origin, artwork)
    if as_json:
        document = documents.track_document(view)
        if saved is not None:
            document["artwork"] = {
                "path": str(saved.path),
                "media_type": saved.media_type,
                "width": saved.width,
                "height": saved.height,
            }
        typer.echo(json.dumps(document, ensure_ascii=False, indent=2))
        return
    _console.echo_rows(_track_text(view))
    if saved is not None:
        size = "" if saved.width is None else f", {saved.width}x{saved.height}"
        _console.echo(f"Cover saved to {saved.path} ({saved.media_type}{size}).", "added")


def _save_cover(cache: Path, audio: str, target: Path) -> CachedCover:
    """Copy the cover of ``audio`` to ``target``, a new file; the cover as saved there."""
    target = _paths.file(target)
    if target.exists():
        raise InvalidArgumentError(f"{target} already exists: name a new file")
    covers = ArtworkCache(cache)
    try:
        cover = covers.cover(audio)
    finally:
        covers.close()
    if cover is None:
        raise InvalidArgumentError("the track has no cover")
    with target.open("xb") as file:
        file.write(cover.path.read_bytes())
    return dataclasses.replace(cover, path=target)


def _enrich_line(state: EnrichState | None) -> str:
    """The track's enrich state: its outcome, when it was found and the ids it has."""
    if state is None:
        return "Enrich: never tried"
    parts = [f"{state.outcome.value.replace('_', ' ')} on {state.tried_at.date().isoformat()}"]
    if not state.fingerprint:
        parts.append("no fingerprint")
    if state.acoustid_id is not None:
        parts.append(f"AcoustID {state.acoustid_id} ({state.acoustid_score:.2f})")
    if state.recording_id is not None:
        parts.append(f"recording {state.recording_id}")
    if state.release_id is not None:
        parts.append(f"release {state.release_id}")
    return "Enrich: " + " · ".join(parts)


def _track_text(view: query.TrackView) -> list[list[Line]]:
    track = view.track
    path = f"  {'path':<14} {track.path_origin}"
    lines: list[list[Line]] = [
        [(display_name(track), "heading")],
        [(path, None) if view.present else (f"{path}  (missing on this computer)", "missing")],
        [(f"  {'id':<14} {track.id}", None)],
    ]
    for field in dataclasses.fields(track):
        value = getattr(track, field.name)
        if field.name in _NOT_LISTED or value is None or value in ("", ()):
            continue
        shown = value if isinstance(value, str) else text_value(field.name, value)
        kind = _console.key_kind(value.open_key()) if isinstance(value, Key) else None
        lines.append([(f"  {field.name.removesuffix('_us'):<14} ", None), (shown, kind)])
    if track.cues:
        lines.append([("Cues:", "heading")])
        for cue in sorted(track.cues, key=lambda c: c.start_us):
            at = text_value("start_us", cue.start_us)
            if cue.end_us is not None:
                at += f"-{text_value('end_us', cue.end_us)}"
            slot = "" if cue.slot is None else f" {cue.slot + 1}"
            lines.append(
                [(f"  {cue.kind.value}{slot:<3} {at:<11} {cue.name or ''}".rstrip(), None)]
            )
    if track.beatgrid is not None:
        first = track.beatgrid.markers[0]
        markers = len(track.beatgrid.markers)
        noun = "marker" if markers == 1 else "markers"
        lines.append([(f"Beat grid: {markers} {noun}, from {bpm_text(first.bpm)} BPM", None)])
    lines.append([(_enrich_line(track.enrich), None)])
    lines.append([(f"Playlists: {', '.join(view.playlists) or 'none'}", None)])
    lines.append([(f"Imported from: {', '.join(view.sources) or 'none'}", None)])
    return lines


def playlists(
    ctx: typer.Context, as_json: _options.Json = False, _no_color: _options.NoColor = False
) -> None:
    """Show the playlist tree, with the number of tracks of each playlist.

    Example: tunedex playlists
    """
    with reported_errors(as_json), home_of(ctx).engine() as engine:
        tree = query.playlist_tree(engine.store)
    if as_json:
        document = documents.playlists_document(tree)
        typer.echo(json.dumps(document, ensure_ascii=False, indent=2))
        return
    if not tree:
        _console.echo("No playlists.")
        return
    lines: list[Line] = []
    for node in tree:
        indent = "  " * node.depth
        if node.tracks is None:
            lines.append((f"{indent}{node.name}/", "folder"))
            continue
        noun = "track" if node.tracks == 1 else "tracks"
        kind = f"{node.kind}, " if node.kind in ("smartlist", "crate") else ""
        lines.append((f"{indent}{node.name}  ({kind}{node.tracks} {noun})", None))
    _console.echo_lines(lines)
