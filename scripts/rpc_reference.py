"""Writes the protocol reference page from the JSON Schemas that ``tunedex rpc`` ships.

Usage:
    uv run python scripts/rpc_reference.py docs/reference/rpc.md

The page lists every method and notification with its parameters, its result, its errors
and an example. A test checks that the committed page matches the schemas.
"""

import json
import sys
from pathlib import Path
from typing import Any

from tunedex.rpc import PROTOCOL_VERSION, schema
from tunedex.rpc.server import NOTIFICATIONS, all_method_names

# An example of each method's params, checked against its schema by the tests.
EXAMPLES: dict[str, dict[str, Any]] = {
    "rpc.hello": {"protocol": "1"},
    "rpc.schema": {"method": "library.tracks"},
    "library.status": {},
    "library.revision": {},
    "library.playlists": {},
    "library.tracks": {
        "where": ["genre=Techno", "bpm>=125"],
        "search": "rodhad",
        "sort": {"field": "bpm", "descending": True},
        "offset": 0,
        "limit": 100,
    },
    "library.track": {"track": "/home/me/Music/techno/a.flac"},
    "library.playlist": {"playlist": "Sets/Peak time"},
    "track.artwork": {"track": "5f0c7a52-5d1e-4c11-9a5e-0b7b0e8f3d21"},
    "library.snapshots": {"target": "library"},
    "library.dupes": {"under": "/home/me/Music/new"},
    "library.locations": {},
    "library.folders": {},
    "library.values": {"field": "genre", "playlists": ["Sets/Friday"], "limit": 20},
    "plan.scan": {"folder": "/home/me/Music/new"},
    "plan.folders": {"add": ["/home/me/Music"], "remove": ["/media/old/Music"]},
    "plan.import": {"source": "rekordbox", "location": "/home/me/rekordbox.xml"},
    "plan.fix": {"only": ["remove_urls"], "playlists": ["Inbox"]},
    "plan.merge": {"keep": ["/home/me/Music/a.flac"], "keep_files": False},
    "plan.shift": {"ms": -26, "playlists": ["Techno/Peak"]},
    "plan.relocate": {"folder": "/media/disk/Music"},
    "plan.enrich": {"under": "/home/me/Music/new"},
    "plan.export": {"target": "mixxx", "modified_only": True},
    "plan.write_tags": {"tracks": ["5f0c7a52-5d1e-4c11-9a5e-0b7b0e8f3d21"]},
    "plan.rename": {"pattern": "{artist} - {title}"},
    "plan.organize": {"pattern": "{genre|Unsorted}/{artist} - {title}", "clean": True},
    "plan.edit": {
        "tracks": ["5f0c7a52-5d1e-4c11-9a5e-0b7b0e8f3d21"],
        "set": {"genre": "Techno", "year": 2024, "comment": None},
        "add_tags": ["peak"],
    },
    "plan.playlists": {
        "operations": [
            {"op": "create", "kind": "playlist", "name": "Sunday", "parent": "Sets"},
            {
                "op": "add",
                "playlist": "Sets/Sunday",
                "tracks": ["5f0c7a52-5d1e-4c11-9a5e-0b7b0e8f3d21"],
                "unique": True,
            },
            {"op": "reorder", "playlist": "Sets/Friday", "positions": [3, 4], "to": 0},
            {
                "op": "remove",
                "playlist": "Crates/Techno",
                "tracks": ["5f0c7a52-5d1e-4c11-9a5e-0b7b0e8f3d21"],
            },
            {"op": "rules", "smartlist": "Sets/Peak time", "rules": ["bpm>=128", "energy>=7"]},
        ]
    },
    "plan.restore": {"target": "library", "snapshot": "000003-20261207T101500Z"},
    "plan.apply": {"plan_id": "9f3b2c1d0e4a5b6c", "confirm": True},
    "track.waveform": {"track": "5f0c7a52-5d1e-4c11-9a5e-0b7b0e8f3d21", "kind": "overview"},
    "$/progress": {"id": 7, "stage": "files", "done": 250, "folder": "/home/me/Music"},
    "$/cancel": {"id": 7},
}

READ_ERRORS = (
    "operation failed (`-32001`) with `not_found` (such as an unknown track in `tracks`),"
    " `invalid_rule` or `unknown_playlist`"
)
PLAN_ERRORS = (
    "operation failed (`-32001`) with the codes of the matching command, such as `not_found`;"
    " cancelled (`-32800`)"
)
ERRORS: dict[str, str] = {
    "rpc.hello": "unsupported protocol (`-32003`)",
    "rpc.schema": "invalid params (`-32602`) for a name the server does not know",
    "library.status": "none beyond the protocol's",
    "library.revision": "none beyond the protocol's",
    "library.playlists": "none beyond the protocol's",
    "library.playlist": "operation failed (`-32001`) with `unknown_playlist` for an unknown node",
    "library.tracks": READ_ERRORS,
    "library.track": "operation failed (`-32001`) with `not_found`",
    "plan.edit": (
        "operation failed (`-32001`) with `invalid_argument` for no filter, a field that"
        " cannot be edited, a value it does not take or nothing to change, and the codes of"
        " library.tracks; cancelled (`-32800`)"
    ),
    "plan.playlists": (
        "operation failed (`-32001`) with `unknown_playlist` for an unknown node, `not_found`"
        " for an unknown track, and `invalid_argument` for an operation that does not fit its"
        " node, such as tracks added to a folder, a folder moved into itself, an empty name, an"
        " entry position out of range or a rule the where language refuses; each names the"
        " operation by its index, and nothing is planned; cancelled (`-32800`)"
    ),
    "track.artwork": "operation failed (`-32001`) with `not_found` for an unknown track",
    "library.snapshots": "none beyond the protocol's",
    "library.dupes": "none beyond the protocol's",
    "library.locations": "none beyond the protocol's",
    "library.folders": "none beyond the protocol's",
    "library.values": (
        "operation failed (`-32001`) with `invalid_argument` for a field where does not"
        " know, and the codes of library.tracks"
    ),
    "plan.scan": (
        "operation failed (`-32001`) with `not_found` for a folder that does not exist, and"
        " `invalid_argument` with no folder on a library without library folders; cancelled"
        " (`-32800`)"
    ),
    "plan.folders": (
        "operation failed (`-32001`) with `not_found` for a folder to add that does not"
        " exist, and `invalid_argument` for no folder, a folder already listed or inside a"
        " listed one, or one to remove that is not listed"
    ),
    "plan.restore": (
        "operation failed (`-32001`) with `snapshot_error` for an unknown target or snapshot"
    ),
    "plan.apply": (
        "operation failed (`-32001`) with `needs_confirmation`, `unknown_plan`,"
        " `stale_target` or `apply_failed`; `snapshot_error` when a restore fails, after"
        " putting back the previous state; cancelled (`-32800`)"
    ),
    "track.waveform": (
        "operation failed (`-32001`) with `not_found` for an unknown track; method not found"
        " (`-32601`) without tunedex[waveforms]"
    ),
}

INTRO = f"""\
# Protocol

The methods and notifications of
[`tunedex rpc`](../guides/from-another-program.md#with-tunedex-rpc),
protocol version **{PROTOCOL_VERSION}**. This page is generated from the JSON Schemas
that ship with tunedex; `rpc.schema` returns the same schemas. Every request may also
fail with the protocol's own errors: parse error, invalid request, method not found,
invalid params, handshake required and internal error (see
[Errors](errors.md#tunedex-rpc-errors)).

Parameters not listed are refused. Results can gain fields in later minor versions:
ignore the ones you do not know. Documents such as `tunedex-plan` are described in
[JSON formats](json.md).
"""


def _type(node: dict[str, Any]) -> str:
    if "$ref" in node:
        name = node["$ref"].rsplit("/", 1)[-1]
        return f"`{name}`"
    if "anyOf" in node:
        return " or ".join(_type(option) for option in node["anyOf"])
    if "enum" in node:
        return " \\| ".join(f"`{json.dumps(value)}`" for value in node["enum"])
    if "const" in node:
        return f"`{json.dumps(node['const'])}`"
    kind = node.get("type")
    if kind == "array":
        return f"array of {_type(node.get('items', {}))}"
    if isinstance(kind, list):
        return " or ".join(str(k) for k in kind)
    return str(kind or "any value")


def _limits(node: dict[str, Any]) -> str:
    parts: list[str] = []
    if "minimum" in node:
        parts.append(f"at least {node['minimum']}")
    if "maximum" in node:
        parts.append(f"at most {node['maximum']}")
    return f" ({', '.join(parts)})" if parts else ""


def _fields(node: dict[str, Any], prefix: str = "") -> list[str]:
    rows: list[str] = []
    required = set(node.get("required", []))
    for name, item in node.get("properties", {}).items():
        mark = "yes" if name in required else "no"
        text = item.get("description", "")
        rows.append(f"| `{prefix}{name}` | {_type(item)}{_limits(item)} | {mark} | {text} |")
        if item.get("type") == "object" and "properties" in item:
            rows += _fields(item, f"{prefix}{name}.")
    return rows


def _table(node: dict[str, Any]) -> list[str]:
    rows = _fields(node)
    if not rows:
        return ["None."]
    return ["| Name | Type | Required | Meaning |", "|---|---|---|---|", *rows]


# Shared types that are documents of the JSON reference, described there.
DOCUMENTS = {
    "key": "tunedex-tracks",
    "cue": "tunedex-tracks",
    "beatgrid": "tunedex-tracks",
    "track": "tunedex-tracks",
    "listed_track": "tunedex-tracks",
    "plan": "tunedex-plan",
}


def _document(name: str) -> str:
    return f"[`{name}`](json.md#{name})"


def _result(node: dict[str, Any]) -> list[str]:
    if "$ref" in node:
        return [f"A {_type(node)} (see [Shared types](#shared-types))."]
    lines = [node["description"], ""] if "description" in node else []
    document = node.get("properties", {}).get("format", {}).get("const")
    if document is None:
        return [*lines, *_table(node)]
    lines.append(f"The {_document(document)} document.")
    extra = {
        name: item
        for name, item in node["properties"].items()
        if "description" in item and name not in ("format", "version")
    }
    if extra:
        lines += ["", "With these fields too:", ""]
        lines += _table({"properties": extra, "required": node.get("required", [])})
    return lines


def _example(name: str, method: bool) -> list[str]:
    message: dict[str, Any] = {"jsonrpc": "2.0"}
    if method:
        message["id"] = 1
    message |= {"method": name, "params": EXAMPLES[name]}
    return ["```json", json.dumps(message, ensure_ascii=False), "```"]


def render() -> str:
    lines = [INTRO, "## Methods", ""]
    for name in all_method_names():
        params = schema.params_schema(name)
        lines += [f"### `{name}`", "", params.get("title", ""), "", "**Parameters**", ""]
        lines += _table(params)
        lines += ["", "**Result**", "", *_result(schema.result_schema(name))]
        errors = ERRORS.get(name, PLAN_ERRORS)
        lines += ["", f"**Errors:** {errors}.", "", "**Example**", "", *_example(name, True), ""]
    lines += ["## Notifications", ""]
    for name in NOTIFICATIONS:
        params = schema.params_schema(name)
        lines += [f"### `{name}`", "", params.get("title", ""), ""]
        if "description" in params:
            lines += [params["description"], ""]
        lines += [*_table(params), "", "**Example**", "", *_example(name, False), ""]
    lines += ["## Shared types", ""]
    for name, node in schema.load(schema.DEFS)["$defs"].items():
        lines += [f"### `{name}`", ""]
        if name in DOCUMENTS:
            lines += [f"As in the {_document(DOCUMENTS[name])} document.", ""]
            continue
        if "description" in node:
            lines += [node["description"], ""]
        lines += [*_table(node), ""]
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str]) -> None:
    Path(argv[1]).write_text(render(), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv)
