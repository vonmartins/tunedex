from pathlib import Path

from tunedex.model.track import Track
from tunedex.store import Store
from tunedex.store.database import transaction
from tunedex.store.migrations import bundled_migrations
from tunedex.store.repository import _TRACK_COLUMNS, _track_row  # pyright: ignore[reportPrivateUsage]


def old_database(path: Path, version: int, tracks: list[Track]) -> None:
    """Create a database at an older schema version holding ``tracks``.

    Write methods need the latest schema, so the rows are inserted directly.
    """
    with Store.open(path, migrations=bundled_migrations()[:version]) as store:
        db = store._db  # pyright: ignore[reportPrivateUsage]
        columns = {row[1] for row in db.execute("PRAGMA table_info(tracks)")}
        names = [name for name in _TRACK_COLUMNS if name in columns]
        insert = f"INSERT INTO tracks ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})"
        with transaction(db):
            for track in tracks:
                row = dict(zip(_TRACK_COLUMNS, _track_row(track), strict=True))
                db.execute(insert, [row[name] for name in names])
            store._insert_track_children(tracks)  # pyright: ignore[reportPrivateUsage]
