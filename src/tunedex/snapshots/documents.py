"""The JSON documents of snapshot lists and restores, as the CLI and ``tunedex rpc`` give them."""

from collections.abc import Iterable

from tunedex.model.unmapped import JSONValue
from tunedex.snapshots.manifest import Snapshot

SNAPSHOTS_FORMAT = "tunedex-snapshots"
RESTORE_FORMAT = "tunedex-restore"


def snapshots_document(snapshots: Iterable[Snapshot]) -> dict[str, JSONValue]:
    listed: list[JSONValue] = [snapshot_json(s) for s in snapshots]
    return {"format": SNAPSHOTS_FORMAT, "version": 1, "snapshots": listed}


def snapshot_json(snapshot: Snapshot) -> dict[str, JSONValue]:
    return {
        "target": snapshot.target,
        "id": snapshot.id,
        "created_at": snapshot.created_at.isoformat(),
        "reason": snapshot.reason,
        "tunedex_version": snapshot.tunedex_version,
        "files": [r.path for r in snapshot.files],
    }


def restore_document(
    snapshot: Snapshot, result: dict[str, JSONValue] | None = None
) -> dict[str, JSONValue]:
    """What restoring ``snapshot`` puts back, removes and renames back; ``result`` once done."""
    document: dict[str, JSONValue] = {
        "format": RESTORE_FORMAT,
        "version": 1,
        "target": snapshot.target,
        "snapshot": snapshot.id,
        "files": [
            {"path": r.path, "action": "put_back" if r.present else "remove"}
            for r in snapshot.files
        ],
        "renames": [{"from": r.new, "to": r.old} for r in reversed(snapshot.renames)],
    }
    if result is not None:
        document["result"] = result
    return document
