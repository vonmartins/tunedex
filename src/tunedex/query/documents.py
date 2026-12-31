"""The JSON documents of the read-only views, as ``--json`` and ``tunedex rpc`` give them.

Each document names its format and version, which are part of the JSON contract.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import cast

from tunedex.model.encoding import to_json
from tunedex.model.track import Track
from tunedex.model.unmapped import JSONValue
from tunedex.planning.deduplicating import Group
from tunedex.query.browse import (
    FieldValues,
    LibraryFolder,
    NodeView,
    Status,
    TrackView,
    TreeNode,
    present,
)
from tunedex.query.locations import AppLocation

STATUS_FORMAT = "tunedex-status"
TRACKS_FORMAT = "tunedex-tracks"
TRACK_FORMAT = "tunedex-track"
PLAYLISTS_FORMAT = "tunedex-playlists"
PLAYLIST_FORMAT = "tunedex-playlist"
DUPES_FORMAT = "tunedex-dupes"
FOLDERS_FORMAT = "tunedex-folders"
VALUES_FORMAT = "tunedex-values"
WAVEFORMS_FORMAT = "tunedex-waveforms"


def status_document(home: Path, library_exists: bool, summary: Status) -> dict[str, JSONValue]:
    return {
        "format": STATUS_FORMAT,
        "version": 1,
        "home": str(home),
        "library_exists": library_exists,
        "tracks": summary.tracks,
        "missing": summary.missing,
        "playlists": summary.playlists,
        "crates": summary.crates,
        "smartlists": summary.smartlists,
        "folders": summary.folders,
        "sources": [
            {"name": s.name, "imported_at": s.imported_at.isoformat()} for s in summary.sources
        ],
        "snapshots": [
            {
                "target": s.target,
                "id": s.id,
                "created_at": s.created_at.isoformat(),
                "reason": s.reason,
            }
            for s in summary.snapshots
        ],
        "duplicate_groups": summary.duplicate_groups,
    }


def tracks_document(
    tracks: Sequence[Track], positions: Sequence[int | None] = ()
) -> dict[str, JSONValue]:
    """The tracks, each with whether its file is on this computer: only these are checked.

    ``positions`` are the rows' entry positions, for rows by playlist entry.
    """
    at = list(positions) or [None] * len(tracks)
    listed: list[JSONValue] = [_listed(t, p) for t, p in zip(tracks, at, strict=True)]
    return {"format": TRACKS_FORMAT, "version": 1, "tracks": listed}


def _listed(track: Track, position: int | None) -> dict[str, JSONValue]:
    document = cast("dict[str, JSONValue]", to_json(track))
    return {**document, "present": present(track), "position": position}


def track_document(view: TrackView) -> dict[str, JSONValue]:
    return {
        "format": TRACK_FORMAT,
        "version": 1,
        "track": to_json(view.track),
        "present": view.present,
        "playlists": list(view.playlists),
        "sources": list(view.sources),
    }


def playlists_document(tree: Sequence[TreeNode]) -> dict[str, JSONValue]:
    return {"format": PLAYLISTS_FORMAT, "version": 1, "nodes": [to_json(node) for node in tree]}


def values_document(found: FieldValues) -> dict[str, JSONValue]:
    return {
        "format": VALUES_FORMAT,
        "version": 1,
        "field": found.field,
        "values": [{"value": v.value, "count": v.count} for v in found.values],
        "total": found.total,
        "empty": found.empty,
    }


def folders_document(folders: Sequence[LibraryFolder]) -> dict[str, JSONValue]:
    return {
        "format": FOLDERS_FORMAT,
        "version": 1,
        "folders": [{"path": f.path, "found": f.found, "main": f.main} for f in folders],
    }


def playlist_document(view: NodeView) -> dict[str, JSONValue]:
    return {"format": PLAYLIST_FORMAT, "version": 1, "node": to_json(view)}


def dupes_document(groups: Sequence[Group]) -> dict[str, JSONValue]:
    return {
        "format": DUPES_FORMAT,
        "version": 1,
        "groups": [
            {
                "name": group.name,
                "reason": group.reason,
                "tracks": [
                    {
                        "track_id": str(c.track.id),
                        "path": c.track.path,
                        "format": c.track.file_format,
                        "bitrate": c.track.bitrate,
                        "duration_us": c.track.duration_us,
                        "cues": len(c.track.cues),
                        "playlists": c.playlists,
                        "present": c.present,
                        "suggested": i == 0,
                    }
                    for i, c in enumerate(group.copies)
                ],
            }
            for group in groups
        ],
    }


def locations_document(locations: Sequence[AppLocation]) -> dict[str, JSONValue]:
    """The apps' default library places, as ``library.locations`` gives them."""
    listed: list[JSONValue] = [
        {
            "name": location.name,
            "import": location.read,
            "export": location.written,
            "found": location.found,
        }
        for location in locations
    ]
    return {"locations": listed}


def waveform_entry(
    track: Track, kind: str, path: str | None, bins: int,
    bins_per_second: int | None, duration_us: int | None,
) -> dict[str, JSONValue]:  # fmt: skip
    """One track's ``kind`` waveform in the cache; ``path`` is ``None`` when it has none."""
    return {
        "track_id": str(track.id),
        "path_origin": track.path_origin,
        "kind": kind,
        "path": path,
        "bins": bins,
        "bins_per_second": bins_per_second,
        "duration_us": duration_us,
    }


def waveforms_document(entries: Sequence[dict[str, JSONValue]]) -> dict[str, JSONValue]:
    return {"format": WAVEFORMS_FORMAT, "version": 1, "waveforms": list(entries)}
