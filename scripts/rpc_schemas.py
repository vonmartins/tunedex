"""Writes the JSON Schemas of the ``tunedex rpc`` protocol.

Usage:
    uv run python scripts/rpc_schemas.py src/tunedex/rpc/schemas

The schemas are the protocol's contract; this script is where they are written. Edit it,
run it, and commit the JSON files it writes. A test checks that the committed files match
it. Then regenerate the reference page with ``scripts/rpc_reference.py``.
"""

import json
import sys
from pathlib import Path
from typing import Any

from tunedex.model.enrich import EnrichOutcome
from tunedex.planning.editing import EDITABLE_FIELDS
from tunedex.timing.table import Reason

Schema = dict[str, Any]

DRAFT = "https://json-schema.org/draft/2020-12/schema"
BASE = "https://schemas.tunedex.invalid/rpc/1/"

STRING: Schema = {"type": "string"}
INTEGER: Schema = {"type": "integer"}
NUMBER: Schema = {"type": "number"}
BOOLEAN: Schema = {"type": "boolean"}
OBJECT: Schema = {"type": "object"}
ANY: Schema = {}
REQUEST_ID: Schema = {"type": ["string", "integer"]}


def ref(name: str) -> Schema:
    return {"$ref": f"defs.json#/$defs/{name}"}


def nullable(schema: Schema) -> Schema:
    return {"anyOf": [schema, {"type": "null"}]}


def array(items: Schema) -> Schema:
    return {"type": "array", "items": items}


def enum(*values: str) -> Schema:
    return {"enum": list(values)}


def described(schema: Schema, text: str, **more: Any) -> Schema:
    return {**schema, "description": text, **more}


def result(
    properties: Schema,
    required: list[str] | None = None,
    *,
    extra: bool = False,
    description: str | None = None,
) -> Schema:
    """An object the server sends: every property required unless ``required`` says."""
    schema: Schema = {"description": description} if description else {}
    return schema | {
        "type": "object",
        "properties": properties,
        "required": sorted(properties if required is None else required),
        "additionalProperties": extra,
    }


def params(properties: Schema, required: tuple[str, ...] = ()) -> Schema:
    """An object the client sends: unknown properties are refused."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


def under(text: str = "Only the tracks under this folder.") -> Schema:
    return described(STRING, text)


def track_ref(text: str = "The track's id or the path of its file.") -> Schema:
    return described(STRING, text, minLength=1)


def node_ref(text: str = "A node's id, or its path such as Sets/Friday.") -> Schema:
    return described(STRING, text, minLength=1)


def playlist_operation() -> Schema:
    """One operation of plan.playlists; the server checks which fields each op takes."""
    rule = described(
        {"type": ["string", "object"]},
        "A where expression such as bpm>=128, or {field, op, values}.",
    )
    return described(
        {
            "type": "object",
            "properties": {
                "op": enum(
                    "create", "add", "remove", "reorder", "rename", "move", "delete", "rules"
                ),
                "kind": described(
                    enum("folder", "playlist", "crate", "smartlist"), "create: the kind."
                ),
                "name": described(STRING, "create, rename: the name.", minLength=1),
                "parent": described(
                    {"type": ["string", "null"]},
                    "create, move: the folder's id or path; null for the top.",
                ),
                "position": described(
                    {**INTEGER, "minimum": 0},
                    "create, move: the place among siblings; add: the entry position"
                    " (not for a crate). Last when left out.",
                ),
                "match": described(enum("all", "any"), "create, rules: a smartlist's match."),
                "rules": described(array(rule), "create, rules: a smartlist's rules."),
                "playlist": node_ref(
                    "add, remove: the playlist's or crate's id or path; reorder: the playlist's."
                ),
                "tracks": described(
                    array(track_ref()),
                    "add: the tracks, in order; remove: the tracks to take out of a crate.",
                ),
                "unique": described(
                    BOOLEAN,
                    "add: skip tracks the playlist already holds. A crate always skips them.",
                ),
                "positions": described(
                    array({**INTEGER, "minimum": 0}),
                    "remove: a playlist's entry positions, from 0 (a crate takes tracks);"
                    " reorder: entry positions.",
                ),
                "to": described(
                    {**INTEGER, "minimum": 0},
                    "reorder: where the first moved entry lands in the result.",
                ),
                "node": node_ref("rename, move, delete: the node's id or path."),
                "smartlist": node_ref("rules: the smartlist's id or path."),
            },
            "required": ["op"],
            "additionalProperties": False,
        },
        "One edit; each op takes only its own fields.",
    )


def selection() -> Schema:
    """The track filters of library.tracks and the track plans, all of which must hold."""
    return {
        "tracks": described(
            array(track_ref()),
            "Only these tracks, by id or by the path of the file. Not empty.",
            minItems=1,
        ),
        "where": described(
            array(STRING),
            'Where expressions that must all hold, such as "bpm>=125".',
        ),
        "any": described(
            array(STRING),
            'Where expressions of which at least one must hold, such as "artist=".',
        ),
        "search": described(
            STRING,
            "Words that must each be in the title, artist, album, remixer, label,"
            " comment or file name, ignoring case and accents.",
        ),
        "under": under("Only tracks under this folder."),
        "playlists": described(
            array(STRING),
            'Only tracks of these playlists or folders, by path such as "Sets/Friday".',
        ),
        "sources": described(
            array(STRING),
            "Only tracks linked to these sources, by name such as"
            ' "mixxx-1a2b3c4d5e6f" or by kind such as "mixxx".',
        ),
        "missing": described(BOOLEAN, "Only tracks whose file is not on this computer."),
    }


def edit_values() -> Schema:
    """The fields an edit can set, each typed as in a track; null clears it."""
    # type lists rather than anyOf: the server checks params with type, not anyOf.
    kinds: dict[str, Schema] = {}
    for name in EDITABLE_FIELDS:
        if name in INTEGER_FIELDS:
            kinds[name] = {"type": ["integer", "null"]}
        elif name == "bpm":
            kinds[name] = {"type": ["number", "null"]}
        else:
            kinds[name] = {"type": ["string", "null"]}
    kinds["key"] = described(
        kinds["key"], 'A key in Open Key or musical notation, such as "1m" or "Am".'
    )
    kinds["color"] = described(kinds["color"], 'A color such as "#FF0000".')
    return params(kinds)


# Shared types

TEXT_FIELDS = [
    "title",
    "artist",
    "album",
    "album_artist",
    "original_artist",
    "genre",
    "key_original",
    "color",
    "comment",
    "grouping",
    "composer",
    "producer",
    "lyricist",
    "remixer",
    "mix",
    "label",
    "file_format",
    "extra1",
    "extra2",
]
INTEGER_FIELDS = [
    "year",
    "track_number",
    "disc_number",
    "rating",
    "play_count",
    "duration_us",
    "bitrate",
    "sample_rate",
    "energy",
    "danceability",
    "happiness",
    "popularity",
]
DATE_FIELDS = ["date_modified", "release_date"]
DATETIME_FIELDS = ["date_added", "last_played"]


def _track(*, listed: bool = False) -> Schema:
    fields: Schema = {"id": STRING, "path": STRING, "path_origin": STRING}
    fields |= {name: nullable(STRING) for name in TEXT_FIELDS}
    fields |= {name: nullable(INTEGER) for name in INTEGER_FIELDS}
    fields["bpm"] = nullable(NUMBER)
    fields |= {
        name: described(nullable(STRING), "A day, such as 2026-12-12.") for name in DATE_FIELDS
    }
    fields |= {
        name: described(nullable(STRING), "A moment in UTC, such as 2026-12-12T18:04:31+00:00.")
        for name in DATETIME_FIELDS
    }
    fields |= {
        "key": nullable(ref("key")),
        "tags": array(STRING),
        "cues": array(ref("cue")),
        "beatgrid": nullable(ref("beatgrid")),
        "timeline": described(
            enum("file", "mixxx", "rekordbox"),
            "The timeline the cue, loop and grid times are on: the file's own, or an"
            " app's for times stored before timing correction.",
        ),
        "enrich": described(
            nullable(ref("enrich_state")), "What enrich found; null until it tries the track."
        ),
        "unmapped": OBJECT,
    }
    if listed:
        fields["present"] = described(BOOLEAN, "Whether the file is on this computer.")
        fields["position"] = described(
            nullable(INTEGER),
            "The row's entry position in its playlist, from 0, when one playlist is listed"
            " sorted by position: then each entry is a row. Null otherwise.",
        )
    return result(
        fields,
        description=(
            "A track, as in the tunedex-tracks document"
            + (", with whether its file is on this computer." if listed else ".")
            + " Clients must ignore fields they do not know."
        ),
    )


def _plan() -> Schema:
    return result(
        {
            "format": {"const": "tunedex-plan"},
            "version": {"const": 3},
            "target": STRING,
            "title": STRING,
            "location": nullable(STRING),
            "empty": BOOLEAN,
            "tracks": array(
                result(
                    {
                        "change": enum("added", "updated", "moved", "missing", "present", "merged"),
                        "track_id": nullable(STRING),
                        "path": STRING,
                        "old_path": nullable(STRING),
                        "merged_into": nullable(STRING),
                        "name": STRING,
                        "fields": array(ref("field_change")),
                    }
                )
            ),
            "refreshed": INTEGER,
            "rebased": INTEGER,
            "playlists": array(
                result(
                    {
                        "change": enum("added", "updated", "removed"),
                        "path": array(STRING),
                        "kind": enum("folder", "playlist", "crate", "smartlist"),
                        "entries_added": array(STRING),
                        "entries_removed": array(STRING),
                        "reordered": BOOLEAN,
                        "renamed_from": nullable(array(STRING)),
                        "moved": described(
                            BOOLEAN,
                            "Placed elsewhere among the nodes of the same folder, or of the top.",
                        ),
                    }
                )
            ),
            "untouched_playlists": INTEGER,
            "folders": array(result({"change": enum("added", "removed", "main"), "path": STRING})),
            "files": array(
                result(
                    {
                        "path": STRING,
                        "action": STRING,
                        "bytes": INTEGER,
                        "sha256_before": nullable(STRING),
                        "sha256_after": STRING,
                        "description": nullable(STRING),
                    }
                )
            ),
            "trash": array(result({"path": STRING, "bytes": nullable(INTEGER)})),
            "losses": array(
                result(
                    {
                        "kind": STRING,
                        "description": STRING,
                        "count": INTEGER,
                        "examples": array(STRING),
                    }
                )
            ),
            "warnings": array(STRING),
            "conflicts": array(
                result(
                    {
                        "track_id": STRING,
                        "path": STRING,
                        "name": STRING,
                        "field": STRING,
                        "library_value": ANY,
                        "file_value": ANY,
                    }
                )
            ),
            "tags": array(
                result(
                    {
                        "track_id": nullable(STRING),
                        "path": STRING,
                        "name": STRING,
                        "fields": array(ref("field_change")),
                    }
                )
            ),
            "snapshot_bytes": nullable(INTEGER),
            "result": nullable(ref("apply_result")),
            "timing": described(
                nullable(
                    result(
                        {
                            "corrected": INTEGER,
                            "not_corrected": array(
                                result(
                                    {
                                        "reason": enum(*(r.value for r in Reason)),
                                        "detail": nullable(STRING),
                                        "tracks": INTEGER,
                                        "text": STRING,
                                    }
                                )
                            ),
                        }
                    )
                ),
                "How many tracks' cue and grid times were moved between the app's"
                " timeline and the file's, and the others by reason; null when the plan"
                " reads or writes no times.",
            ),
        },
        description="A plan, as the tunedex-plan document of the command line.",
    )


def _restore() -> Schema:
    return result(
        {
            "format": {"const": "tunedex-restore"},
            "version": {"const": 1},
            "target": STRING,
            "snapshot": STRING,
            "files": array(result({"path": STRING, "action": enum("put_back", "remove")})),
            "renames": array(result({"from": STRING, "to": STRING})),
        }
    )


def defs() -> Schema:
    return {
        "$schema": DRAFT,
        "$id": f"{BASE}defs.json",
        "title": "Types shared by the tunedex rpc schemas",
        "$defs": {
            "key": result(
                {"open_key": STRING, "musical": STRING},
                description="A musical key in Open Key and musical notation.",
            ),
            "cue": result(
                {
                    "kind": enum("hot", "memory", "loop"),
                    "start_us": INTEGER,
                    "end_us": nullable(INTEGER),
                    "slot": nullable(INTEGER),
                    "name": nullable(STRING),
                    "color": nullable(STRING),
                    "active": BOOLEAN,
                    "unmapped": OBJECT,
                },
                description="A cue point or loop; times in microseconds.",
            ),
            "beatgrid": result(
                {
                    "markers": array(
                        result({"position_us": INTEGER, "bpm": NUMBER, "beat": INTEGER})
                    )
                },
                description="Grid markers; times in microseconds.",
            ),
            "enrich_state": result(
                {
                    "outcome": described(
                        enum(*(o.value for o in EnrichOutcome)),
                        "Why enrich did or did not identify the track.",
                    ),
                    "tried_at": described(STRING, "When enrich found this state (ISO 8601, UTC)."),
                    "fingerprint": described(
                        BOOLEAN, "Whether a fingerprint was taken; false only when failed."
                    ),
                    "acoustid_id": described(
                        nullable(STRING), "The best AcoustID match, at or above the minimum score."
                    ),
                    "acoustid_score": described(nullable(NUMBER), "Its score, from 0 to 1."),
                    "recording_id": described(
                        nullable(STRING), "The MusicBrainz recording, when recognized."
                    ),
                    "release_id": described(
                        nullable(STRING), "The MusicBrainz release, when recognized and known."
                    ),
                },
                description="What enrich found the last time its outcome for the track changed.",
            ),
            "track": _track(),
            "listed_track": _track(listed=True),
            "tree_node": result(
                {
                    "id": described(
                        STRING,
                        "The node's id; it stays the same while the node exists, through"
                        " renames and moves.",
                    ),
                    "name": described(STRING, "The node's name."),
                    "kind": enum("folder", "playlist", "crate", "smartlist"),
                    "depth": described(INTEGER, "0 at the top of the tree."),
                    "tracks": described(
                        nullable(INTEGER), "Tracks of a playlist, crate or smartlist."
                    ),
                    "path": described(
                        STRING, "The path to give as a playlist filter, such as Sets/Friday."
                    ),
                    "entries": described(
                        nullable(INTEGER),
                        "A playlist's entries, a repeated track counted each time; null for"
                        " folders, crates and smartlists.",
                    ),
                },
                description="A folder, playlist, crate or smartlist; tracks is null for folders.",
            ),
            "apply_result": result(
                {
                    "status": described(
                        enum("applied", "declined", "nothing"),
                        "applied, or nothing for an empty plan.",
                    ),
                    "snapshot": described(nullable(STRING), "The snapshot taken before writing."),
                    "files_written": described(INTEGER, "Audio files whose tags were written."),
                    "operations_applied": described(INTEGER, "Changes made to the library."),
                    "files_trashed": described(INTEGER, "Files moved to the system trash."),
                    "files_renamed": described(INTEGER, "Files renamed."),
                    "warnings": described(array(STRING), "Problems that did not stop the apply."),
                },
                description="What applying a plan did.",
            ),
            "field_change": result(
                {"field": STRING, "before": ANY, "after": ANY, "by": nullable(STRING)}
            ),
            "plan": _plan(),
            "planned": result(
                {
                    "plan_id": described(STRING, "The id to give plan.apply."),
                    "plan": described(ref("plan"), "The plan, to show to the user."),
                },
                description="A kept plan: apply it with plan.apply and its plan_id.",
            ),
            "error_data": result(
                {
                    "code": described(
                        STRING, "The stable error code, as in the command line's JSON errors."
                    ),
                    "message": described(STRING, "For people; may change."),
                },
                ["code", "message"],
                extra=True,
                description=(
                    "The data of an operation-failed error: the command line's JSON error."
                ),
            ),
        },
    }


# Methods: name -> (params, result, title)

Method = tuple[Schema, Schema, str]


def _protocol_methods() -> dict[str, Method]:
    return {
        "rpc.hello": (
            params(
                {
                    "protocol": described(
                        STRING,
                        'The protocol major version the client speaks, such as "1".',
                        minLength=1,
                    )
                },
                ("protocol",),
            ),
            result(
                {
                    "protocol": described(
                        STRING, "The server's protocol version, MAJOR.MINOR.PATCH."
                    ),
                    "tunedex": described(STRING, "The tunedex version."),
                    "home": described(STRING, "The home the server serves."),
                    "library_exists": described(BOOLEAN, "Whether the home has a library yet."),
                    "methods": described(array(STRING), "Every method the server offers."),
                    "notifications": described(
                        array(STRING), "Every notification of the protocol."
                    ),
                },
                description=(
                    "The server's protocol version (MAJOR.MINOR.PATCH), the tunedex version,"
                    " the home, and what it offers."
                ),
            ),
            "Start the session: required before any other method.",
        ),
        "rpc.schema": (
            params(
                {"method": described(STRING, "A method or notification name.", minLength=1)},
                ("method",),
            ),
            result(
                {
                    "params": described(OBJECT, "The schema of the params."),
                    "result": described(
                        OBJECT, "The schema of the result; absent for notifications."
                    ),
                    "defs": described(OBJECT, "defs.json, which both reference."),
                },
                ["params", "defs"],
                description=(
                    "The JSON Schemas of the method's params and result (none for"
                    " notifications), and defs.json, which they reference."
                ),
            ),
            "The JSON Schemas of a method or notification.",
        ),
    }


def _read_methods() -> dict[str, Method]:
    return {
        "library.status": (
            params({}),
            result(
                {
                    "format": {"const": "tunedex-status"},
                    "version": {"const": 1},
                    "home": STRING,
                    "library_exists": BOOLEAN,
                    "tracks": INTEGER,
                    "missing": INTEGER,
                    "playlists": INTEGER,
                    "crates": INTEGER,
                    "smartlists": INTEGER,
                    "folders": INTEGER,
                    "sources": array(result({"name": STRING, "imported_at": STRING})),
                    "snapshots": array(
                        result(
                            {
                                "target": STRING,
                                "id": STRING,
                                "created_at": STRING,
                                "reason": nullable(STRING),
                            }
                        )
                    ),
                    "duplicate_groups": INTEGER,
                }
            ),
            "The status summary: the tunedex-status document.",
        ),
        "library.revision": (
            params({}),
            result({"revision": described(INTEGER, "The current revision.")}),
            "The library's revision; it grows with every change."
            " Poll it to know when to read again.",
        ),
        "library.playlists": (
            params({}),
            result(
                {
                    "format": {"const": "tunedex-playlists"},
                    "version": {"const": 1},
                    "nodes": array(ref("tree_node")),
                }
            ),
            "The playlist tree, depth first: the tunedex-playlists document.",
        ),
        "library.playlist": (
            params({"playlist": node_ref()}, ("playlist",)),
            result(
                {
                    "format": {"const": "tunedex-playlist"},
                    "version": {"const": 1},
                    "node": result(
                        {
                            "id": STRING,
                            "name": STRING,
                            "kind": enum("folder", "playlist", "crate", "smartlist"),
                            "path": STRING,
                            "tracks": described(
                                nullable(INTEGER), "Tracks of a playlist, crate or smartlist."
                            ),
                            "entries": described(
                                nullable(INTEGER), "A playlist's entries; null for others."
                            ),
                            "match": described(
                                nullable(enum("all", "any")), "A smartlist's; null for others."
                            ),
                            "rules": described(
                                nullable(
                                    array(
                                        result(
                                            {
                                                "field": STRING,
                                                "op": STRING,
                                                "values": array(ANY),
                                                "where": described(
                                                    nullable(STRING),
                                                    "The rule as a where expression; null when"
                                                    " no where expression can write it.",
                                                ),
                                            }
                                        )
                                    )
                                ),
                                "A smartlist's rules; null for others.",
                            ),
                        }
                    ),
                }
            ),
            "One folder, playlist or smartlist, with a smartlist's rules: the"
            " tunedex-playlist document.",
        ),
        "library.snapshots": (
            params(
                {
                    "target": described(
                        STRING, "Only this target's snapshots, such as library.", minLength=1
                    )
                }
            ),
            result(
                {
                    "format": {"const": "tunedex-snapshots"},
                    "version": {"const": 1},
                    "snapshots": array(
                        result(
                            {
                                "target": STRING,
                                "id": STRING,
                                "created_at": STRING,
                                "reason": nullable(STRING),
                                "tunedex_version": STRING,
                                "files": array(STRING),
                            }
                        )
                    ),
                }
            ),
            "The snapshots, newest first within each target: the tunedex-snapshots document.",
        ),
        "library.dupes": (
            params({"under": under("Only the groups with a track under this folder.")}),
            result(
                {
                    "format": {"const": "tunedex-dupes"},
                    "version": {"const": 1},
                    "groups": array(
                        result(
                            {
                                "name": described(STRING, "Artist and title of the song."),
                                "reason": described(STRING, "Why they are the same song."),
                                "tracks": array(
                                    result(
                                        {
                                            "track_id": STRING,
                                            "path": STRING,
                                            "format": nullable(STRING),
                                            "bitrate": nullable(INTEGER),
                                            "duration_us": nullable(INTEGER),
                                            "cues": described(INTEGER, "How many cues."),
                                            "playlists": described(
                                                INTEGER, "How many playlists hold it."
                                            ),
                                            "present": BOOLEAN,
                                            "suggested": described(
                                                BOOLEAN, "The track to keep: the first one."
                                            ),
                                        }
                                    )
                                ),
                            }
                        )
                    ),
                }
            ),
            "The duplicate groups, the suggested track first: the tunedex-dupes document.",
        ),
        "library.locations": (
            params({}),
            result(
                {
                    "locations": array(
                        result(
                            {
                                "name": enum("mixxx", "rekordbox", "beets", "m3u"),
                                "import": described(
                                    nullable(STRING),
                                    "What plan.import reads without a location; null when"
                                    " one must be given.",
                                ),
                                "export": described(
                                    nullable(STRING),
                                    "What plan.export writes without a location; null when"
                                    " one must be given.",
                                ),
                                "found": described(
                                    BOOLEAN, "Whether a library of the app is at import."
                                ),
                            }
                        )
                    )
                }
            ),
            "Where plans read and write for each app when no location is given.",
        ),
        "library.values": (
            params(
                {
                    "field": described(
                        {**STRING, "minLength": 1}, "A field, as where names it, such as genre."
                    ),
                    **selection(),
                    "limit": described(
                        {**INTEGER, "minimum": 1}, "Only this many values, the most held first."
                    ),
                },
                ("field",),
            ),
            result(
                {
                    "format": {"const": "tunedex-values"},
                    "version": {"const": 1},
                    "field": STRING,
                    "values": array(
                        result(
                            {
                                "value": described(
                                    {"type": ["string", "number"]},
                                    "The value as where takes it: key in Open Key notation,"
                                    " dates as ISO text.",
                                ),
                                "count": described(INTEGER, "How many selected tracks hold it."),
                            }
                        )
                    ),
                    "total": described(INTEGER, "The number of distinct values before limit."),
                    "empty": described(INTEGER, "Selected tracks without a value."),
                }
            ),
            "The distinct values of one track field among the selected tracks, most held"
            " first, grouped as where compares them: field=value selects count tracks.",
        ),
        "library.folders": (
            params({}),
            result(
                {
                    "format": {"const": "tunedex-folders"},
                    "version": {"const": 1},
                    "folders": array(
                        result(
                            {
                                "path": described(STRING, "The folder, absolute."),
                                "found": described(
                                    BOOLEAN, "Whether it is a folder on this computer now."
                                ),
                                "main": described(
                                    BOOLEAN,
                                    "Whether plan.organize moves the files into this folder."
                                    " Exactly one folder is main.",
                                ),
                            }
                        )
                    ),
                }
            ),
            "The library folders, in the order they were added.",
        ),
        "library.tracks": (
            params(
                {
                    **selection(),
                    "sort": described(
                        params(
                            {
                                "field": described(
                                    STRING,
                                    "A track field, as in where expressions, or position for"
                                    " the order of the one playlist selected.",
                                    minLength=1,
                                ),
                                "descending": described(
                                    BOOLEAN,
                                    "Largest first. Tracks without a value come last either way.",
                                ),
                            },
                            ("field",),
                        ),
                        "The order; by default artist, title, path.",
                    ),
                    "offset": described(
                        INTEGER, "Position of the first track of the page, from 0.", minimum=0
                    ),
                    "limit": described(
                        INTEGER, "Tracks in the page; 500 by default.", minimum=1, maximum=5000
                    ),
                }
            ),
            result(
                {
                    "format": {"const": "tunedex-tracks"},
                    "version": {"const": 1},
                    "tracks": array(ref("listed_track")),
                    "total": described(
                        INTEGER, "How many tracks the filters select, before paging."
                    ),
                    "duration_us": described(
                        INTEGER,
                        "The summed length of the selected tracks before paging, in"
                        " microseconds; tracks of unknown length count as 0.",
                    ),
                    "offset": described(INTEGER, "The page's offset, as asked."),
                },
                description=(
                    "A page of the tunedex-tracks document, and how many tracks are"
                    " selected in all."
                ),
            ),
            "A page of tracks, filtered and sorted.",
        ),
        "library.track": (
            params({"track": track_ref()}, ("track",)),
            result(
                {
                    "format": {"const": "tunedex-track"},
                    "version": {"const": 1},
                    "track": ref("track"),
                    "present": BOOLEAN,
                    "playlists": array(STRING),
                    "sources": array(STRING),
                }
            ),
            "One track with its playlists and sources: the tunedex-track document.",
        ),
        "track.artwork": (
            params({"track": track_ref()}, ("track",)),
            result(
                {
                    "path": described(
                        nullable(STRING),
                        "The image file in the home's artwork cache;"
                        " it never changes while it exists.",
                    ),
                    "media_type": described(
                        nullable(enum("image/jpeg", "image/png", "image/gif", "image/webp")),
                        "The kind of image, from its bytes.",
                    ),
                    "width": described(
                        nullable(INTEGER), "Width in pixels, when the image header gives it."
                    ),
                    "height": described(
                        nullable(INTEGER), "Height in pixels, when the image header gives it."
                    ),
                },
                description=(
                    "The cached cover image, or all null when the file has no picture"
                    " or is missing."
                ),
            ),
            "The track's embedded cover, extracted into the home's artwork cache.",
        ),
    }


def _plan_methods() -> dict[str, Method]:
    planned: dict[str, tuple[Schema, str]] = {
        "plan.scan": (
            params(
                {
                    "folder": described(
                        STRING,
                        "The music folder; every library folder when left out.",
                        minLength=1,
                    )
                }
            ),
            "Plan bringing the library in line with a music folder, or with every library"
            " folder (tunedex scan).",
        ),
        "plan.import": (
            params(
                {
                    "source": described(
                        enum("mixxx", "rekordbox", "beets"), "The app to import from."
                    ),
                    "location": described(
                        STRING,
                        "Mixxx: mixxxdb.sqlite or its folder; Rekordbox: the XML export"
                        " (required); beets: its library.db. Default: the app's own.",
                    ),
                    "find_in": described(
                        STRING,
                        "Look for missing files in this folder;"
                        " only the found tracks are imported.",
                    ),
                    "music_dir": described(
                        STRING, "beets only: its music folder, for relative paths."
                    ),
                },
                ("source",),
            ),
            "Plan importing another app's library (tunedex import).",
        ),
        "plan.fix": (
            params(
                {
                    "rules": described(
                        STRING,
                        "A rules file. Default: rules.yaml in the home, else the bundled fixes.",
                    ),
                    "only": described(array(STRING), "Only these fix or rule ids."),
                    **selection(),
                }
            ),
            "Plan cleaning tags with fixes and rules (tunedex fix); with no filter, of every"
            " track.",
        ),
        "plan.shift": (
            params(
                {
                    "ms": described(
                        NUMBER,
                        "Milliseconds to move the times by: positive is later, negative"
                        " earlier. Up to three decimals, and not zero.",
                        minimum=-1000,
                        maximum=1000,
                    ),
                    **selection(),
                },
                ("ms",),
            ),
            "Plan moving the cue, loop and grid times of the selected tracks; with no"
            " filter, of every track (tunedex shift).",
        ),
        "plan.merge": (
            params(
                {
                    "keep": described(array(STRING), "Keep these tracks in their groups."),
                    "skip": described(array(STRING), "Leave the groups of these tracks unmerged."),
                    "ignore": described(
                        array(STRING), "Mark the groups of these tracks as not duplicates."
                    ),
                    "keep_files": described(BOOLEAN, "Move no file to the trash."),
                    "under": under("Only the groups with a track under this folder."),
                }
            ),
            "Plan merging duplicates (tunedex dupes --merge).",
        ),
        "plan.relocate": (
            params(
                {"folder": described(STRING, "Where to look for the missing files.", minLength=1)},
                ("folder",),
            ),
            "Plan new paths for tracks whose files moved (tunedex relocate).",
        ),
        "plan.enrich": (
            params(
                {
                    **selection(),
                    "refresh": described(BOOLEAN, "Ask the services again, ignoring the cache."),
                }
            ),
            "Plan tags from MusicBrainz (tunedex enrich); with no filter, for every track."
            " Uses the network.",
        ),
        "plan.export": (
            params(
                {
                    "target": described(enum("m3u", "mixxx"), "The format or app to export to."),
                    "location": described(
                        STRING,
                        "M3U: the folder (required); Mixxx: mixxxdb.sqlite or its folder,"
                        " default Mixxx's own.",
                    ),
                    "playlists": described(array(STRING), "Only these playlists or folders."),
                    "modified_only": described(
                        BOOLEAN, "Only playlists changed since the last export there."
                    ),
                    "relative_paths": described(
                        BOOLEAN, "M3U only: track paths relative to each playlist file."
                    ),
                },
                ("target",),
            ),
            "Plan writing the library to another app (tunedex export).",
        ),
        "plan.write_tags": (
            params(selection()),
            "Plan writing the library's tags into the audio files (tunedex write-tags); with"
            " no filter, of every track.",
        ),
        "plan.rename": (
            params(
                {
                    "pattern": described(
                        STRING,
                        "A file name pattern. Default: the rules file's,"
                        ' else "{artist} - {title}".',
                    ),
                    **selection(),
                }
            ),
            "Plan renaming files from their tags (tunedex rename); with no filter, of every track.",
        ),
        "plan.organize": (
            params(
                {
                    "pattern": described(
                        STRING,
                        "A path pattern, folders separated by /. Default: the rules file's,"
                        ' else "{genre|Unsorted}/{artist} - {title}".',
                    ),
                    "to": described(
                        {**STRING, "minLength": 1},
                        "The folder to move the files into. Default: the main library folder.",
                    ),
                    "unsorted": described(
                        STRING,
                        "The folder of the destination for the tracks the pattern cannot name"
                        " (a field with no value and no fallback, or an empty name); they keep"
                        ' their file name. "" skips them instead. Default: the rules file\'s,'
                        ' else "Unsorted".',
                    ),
                    "clean": described(
                        BOOLEAN,
                        "Also trash the files of the library folders that are neither audio nor"
                        " playlists. A restore does not bring them back. Default: false.",
                    ),
                    **selection(),
                }
            ),
            "Plan moving the tracks' files into one folder at paths from their tags (tunedex"
            " organize); with no filter, of every track.",
        ),
        "plan.folders": (
            params(
                {
                    "add": described(
                        array({**STRING, "minLength": 1}),
                        "Folders to add; one holding library folders replaces them.",
                    ),
                    "remove": described(
                        array({**STRING, "minLength": 1}),
                        "Library folders to remove. Their tracks stay.",
                    ),
                    "main": described(
                        {**STRING, "minLength": 1},
                        "The library folder to make main, listed or added in this plan.",
                    ),
                }
            ),
            "Plan adding and removing library folders, and choosing the main one. Give at"
            " least one folder.",
        ),
        "plan.playlists": (
            params(
                {
                    "operations": described(
                        {**array(playlist_operation()), "minItems": 1},
                        "The edits, run in order, each on the tree the earlier ones leave.",
                    )
                },
                ("operations",),
            ),
            "Plan edits of the playlist tree: create, add, remove, reorder, rename, move,"
            " delete and rules, as one change with one snapshot. Errors name the operation"
            " by its index.",
        ),
        "plan.edit": (
            params(
                {
                    **selection(),
                    "set": described(
                        edit_values(),
                        "The fields to set on every selected track; null clears a field.",
                    ),
                    "add_tags": described(
                        array(described(STRING, "A tag.", minLength=1)),
                        "Tags to add to every selected track that lacks them.",
                    ),
                    "remove_tags": described(
                        array(described(STRING, "A tag.", minLength=1)),
                        "Tags to remove from every selected track that has them.",
                    ),
                }
            ),
            "Plan editing the selected tracks by hand (tunedex edit): the same values on"
            " every track. Needs at least one filter, and changes only the library.",
        ),
    }
    methods = {name: (schema, ref("planned"), title) for name, (schema, title) in planned.items()}
    methods["plan.restore"] = (
        params(
            {
                "target": described(STRING, "The snapshot's target, such as library.", minLength=1),
                "snapshot": described(
                    STRING,
                    "The snapshot's id, as library.snapshots or an apply result gives it.",
                    minLength=1,
                ),
            },
            ("target", "snapshot"),
        ),
        result(
            {
                "plan_id": described(STRING, "The id to give plan.apply."),
                "restore": described(
                    _restore(),
                    "What the restore puts back, removes and renames back: the"
                    " tunedex-restore document without result.",
                ),
            }
        ),
        "Plan putting a target's files back as they were in a snapshot (tunedex snapshot"
        " restore). Applying it takes a pre-restore snapshot first, named in the apply"
        " result, so it can be undone the same way.",
    )
    methods["plan.apply"] = (
        params(
            {
                "plan_id": described(STRING, "The id a plan.* method returned.", minLength=1),
                "confirm": described(BOOLEAN, "Must be true: the user confirmed this plan."),
            },
            ("plan_id", "confirm"),
        ),
        ref("apply_result"),
        "Apply a kept plan, once the user confirmed it.",
    )
    methods["track.waveform"] = (
        params(
            {
                "track": track_ref(),
                "kind": described(
                    enum("overview", "detail"),
                    "overview: 1024 bins over the whole track; detail: 150 bins per second.",
                ),
            },
            ("track", "kind"),
        ),
        result(
            {
                "path": described(
                    nullable(STRING),
                    "The waveform file in the home's waveform cache: bins of five unsigned"
                    " bytes (min, max, low, mid, high). It never changes while it exists.",
                ),
                "bins": described(INTEGER, "How many bins the file holds; 0 without one."),
                "bins_per_second": described(
                    nullable(INTEGER), "150 for detail; null for overview and without a file."
                ),
                "duration_us": described(
                    nullable(INTEGER),
                    "The decoded audio's length in microseconds, the bins' time span.",
                ),
            },
            description=(
                "The cached waveform, or a null path when the file is missing or its"
                " audio cannot be decoded."
            ),
        ),
        "The track's waveform, decoded on the file's own timeline and cached in the home."
        " Offered only when tunedex[waveforms] is installed; it runs on the worker, like"
        " plans.",
    )
    return methods


def _notifications() -> dict[str, tuple[Schema, str]]:
    return {
        "$/progress": (
            result(
                {
                    "id": described(REQUEST_ID, "The id of the running request."),
                    "stage": described(
                        enum("files", "tracks", "files_written"), "What is counted."
                    ),
                    "done": described(INTEGER, "How many so far."),
                    "total": described(INTEGER, "How many in all, when known."),
                    "folder": described(STRING, "The folder being walked, for files."),
                },
                ["id", "stage", "done"],
                description=(
                    "Sent by the server while a request runs: files seen in a folder walk,"
                    " tracks enriched, or files written."
                ),
            ),
            "Progress of a running request.",
        ),
        "$/cancel": (
            params({"id": described(REQUEST_ID, "The id of the request to cancel.")}, ("id",)),
            "Sent by the client to cancel a running plan or apply request.",
        ),
    }


def _document(name: str, kind: str, body: Schema, title: str) -> Schema:
    return {"$schema": DRAFT, "$id": f"{BASE}{name}.{kind}.json", "title": title, **body}


def render() -> dict[str, Schema]:
    """Every schema file, by file name."""
    files = {"defs.json": defs()}
    methods = _protocol_methods() | _read_methods() | _plan_methods()
    for name, (given, answer, title) in methods.items():
        files[f"{name}.params.json"] = _document(name, "params", given, title)
        files[f"{name}.result.json"] = _document(name, "result", answer, title)
    for name, (given, title) in _notifications().items():
        stem = f"notification.{name.removeprefix('$/')}"
        files[f"{stem}.params.json"] = _document(stem, "params", given, title)
    return files


def text(schema: Schema) -> str:
    return json.dumps(schema, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> None:
    folder = Path(argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    files = render()
    for stale in folder.glob("*.json"):
        if stale.name not in files:
            stale.unlink()
    for name, schema in files.items():
        (folder / name).write_text(text(schema), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv)
