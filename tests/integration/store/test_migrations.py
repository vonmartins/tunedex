import json
import sqlite3

import pytest

from tunedex.store.errors import MigrationError
from tunedex.store.migrations import (
    Migration,
    apply_migrations,
    bundled_migrations,
    schema_version,
)

V1 = Migration(1, "initial", "CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL);")
V2 = Migration(2, "add_color", "ALTER TABLE items ADD COLUMN color TEXT;")
V2_FAILING = Migration(
    2,
    "broken",
    "ALTER TABLE items ADD COLUMN color TEXT;\nUPDATE items SET color = 'x';\nTHIS IS NOT SQL;",
)


def v1_database() -> sqlite3.Connection:
    connection = sqlite3.connect(":memory:", isolation_level=None)
    apply_migrations(connection, [V1])
    connection.execute("INSERT INTO items (name) VALUES ('kept')")
    return connection


def columns(connection: sqlite3.Connection) -> list[str]:
    return [row[1] for row in connection.execute("PRAGMA table_info(items)")]


def test_bundled_migrations_start_at_one() -> None:
    migrations = bundled_migrations()
    assert migrations[0].version == 1
    assert migrations[0].name == "initial"


def test_new_database_reaches_latest_version() -> None:
    connection = sqlite3.connect(":memory:", isolation_level=None)

    bundled = bundled_migrations()
    assert apply_migrations(connection, bundled) == [m.version for m in bundled]
    assert schema_version(connection) == bundled[-1].version


def test_upgrade_from_older_version_preserves_data() -> None:
    connection = v1_database()

    assert apply_migrations(connection, [V1, V2]) == [2]
    assert schema_version(connection) == 2
    assert columns(connection) == ["id", "name", "color"]
    assert connection.execute("SELECT name, color FROM items").fetchall() == [("kept", None)]


def test_up_to_date_database_is_left_alone() -> None:
    connection = v1_database()
    calls: list[int] = []

    assert apply_migrations(connection, [V1], before_first=calls.append) == []
    assert calls == []


def test_failing_migration_keeps_previous_version_and_data() -> None:
    connection = v1_database()

    with pytest.raises(MigrationError) as excinfo:
        apply_migrations(connection, [V1, V2_FAILING])

    assert excinfo.value.version == 2
    assert not connection.in_transaction
    assert schema_version(connection) == 1
    assert columns(connection) == ["id", "name"]
    assert connection.execute("SELECT name FROM items").fetchall() == [("kept",)]


def test_before_first_runs_once_with_current_version() -> None:
    connection = v1_database()
    calls: list[int] = []

    apply_migrations(
        connection, [V1, V2, Migration(3, "c", "SELECT 1;")], before_first=calls.append
    )

    assert calls == [1]


def test_failing_before_first_migrates_nothing() -> None:
    connection = v1_database()

    def refuse(_version: int) -> None:
        raise OSError("disk full")

    with pytest.raises(OSError):
        apply_migrations(connection, [V1, V2], before_first=refuse)
    assert schema_version(connection) == 1


def test_gaps_rejected() -> None:
    with pytest.raises(ValueError):
        apply_migrations(sqlite3.connect(":memory:"), [V1, Migration(3, "c", "SELECT 1;")])


PARENTS = Migration(
    1,
    "parents",
    "CREATE TABLE parents (id INTEGER PRIMARY KEY, kind TEXT NOT NULL CHECK (kind IN ('a')));\n"
    "CREATE TABLE children (id INTEGER PRIMARY KEY,"
    " parent INTEGER NOT NULL REFERENCES parents (id) ON DELETE CASCADE);",
)


def _rebuild(tail: str = "") -> Migration:
    return Migration(
        2,
        "rebuild",
        "-- foreign_keys: off\n"
        "CREATE TABLE parents_new (id INTEGER PRIMARY KEY,"
        " kind TEXT NOT NULL CHECK (kind IN ('a', 'b')));\n"
        "INSERT INTO parents_new SELECT id, kind FROM parents;\n"
        "DROP TABLE parents;\n"
        f"ALTER TABLE parents_new RENAME TO parents;\n{tail}",
    )


def parents_database() -> sqlite3.Connection:
    connection = sqlite3.connect(":memory:", isolation_level=None)
    connection.execute("PRAGMA foreign_keys = ON")
    apply_migrations(connection, [PARENTS])
    connection.execute("INSERT INTO parents (id, kind) VALUES (1, 'a')")
    connection.execute("INSERT INTO children (id, parent) VALUES (10, 1)")
    return connection


def test_rebuild_without_foreign_keys_keeps_referencing_rows() -> None:
    connection = parents_database()

    assert apply_migrations(connection, [PARENTS, _rebuild()]) == [2]

    assert connection.execute("SELECT id, parent FROM children").fetchall() == [(10, 1)]
    connection.execute("INSERT INTO parents (id, kind) VALUES (2, 'b')")
    assert connection.execute("PRAGMA foreign_keys").fetchone() == (1,)


def test_rebuild_leaving_a_dangling_row_is_rolled_back() -> None:
    connection = parents_database()

    with pytest.raises(MigrationError):
        apply_migrations(connection, [PARENTS, _rebuild("DELETE FROM parents;")])

    assert schema_version(connection) == 1
    assert connection.execute("SELECT id FROM parents").fetchall() == [(1,)]
    assert connection.execute("PRAGMA foreign_keys").fetchone() == (1,)


def test_first_library_folder_becomes_main() -> None:
    migrations = bundled_migrations()
    connection = sqlite3.connect(":memory:")
    apply_migrations(connection, [m for m in migrations if m.version <= 12])
    connection.executemany(
        "INSERT INTO library_folders (path, position) VALUES (?, ?)",
        [("/samples", 3), ("/music", 1)],
    )

    apply_migrations(connection, migrations)

    rows = connection.execute("SELECT path, main FROM library_folders ORDER BY path").fetchall()
    assert rows == [("/music", 1), ("/samples", 0)]


def test_dates_added_become_midnight_utc() -> None:
    migrations = bundled_migrations()
    connection = sqlite3.connect(":memory:")
    apply_migrations(connection, [m for m in migrations if m.version <= 13])
    track = "00000000-0000-4000-8000-000000000001"
    connection.execute(
        "INSERT INTO tracks (id, path, path_origin, date_added, last_played)"
        " VALUES (?, '/a.mp3', '/a.mp3', '2026-11-12', '2026-11-13T01:02:03+00:00')",
        (track,),
    )
    connection.execute("INSERT INTO sources (name, imported_at) VALUES ('mixxx-1', 'x')")
    connection.execute(
        "INSERT INTO source_values (source, track_id, field_values) VALUES ('mixxx-1', ?, ?)",
        (track, '{"date_added": "2026-11-12", "title": "T"}'),
    )

    apply_migrations(connection, migrations)

    assert connection.execute("SELECT date_added, last_played FROM tracks").fetchone() == (
        "2026-11-12T00:00:00+00:00",
        "2026-11-13T01:02:03+00:00",
    )
    (values,) = connection.execute("SELECT field_values FROM source_values").fetchone()
    assert json.loads(values) == {"date_added": "2026-11-12T00:00:00+00:00", "title": "T"}
