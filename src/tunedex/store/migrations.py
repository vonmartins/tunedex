"""Schema migrations: numbered SQL files applied in order, one transaction each.

Rules for migration files (``schema/NNNN_description.sql``):

* Versions start at 1 and have no gaps.
* A file must not contain transaction statements (``BEGIN``, ``COMMIT``, ``ROLLBACK``);
  the runner wraps each migration in its own transaction.
* From the first public release on, files are append-only: never edit a released one.
* A migration that rebuilds a table other tables point at starts with the line
  ``-- foreign_keys: off``. It then runs with foreign keys off, so dropping the old
  table deletes nothing through ``ON DELETE CASCADE``, and it is rolled back unless
  ``PRAGMA foreign_key_check`` finds every reference intact before it commits.
"""

import re
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from importlib.resources import files

from tunedex.store.errors import MigrationError

_FILE_NAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")


@dataclass(frozen=True, slots=True)
class Migration:
    version: int
    name: str
    sql: str


def bundled_migrations() -> tuple[Migration, ...]:
    """The migrations shipped with the package, in version order."""
    migrations: list[Migration] = []
    for resource in (files("tunedex.store") / "schema").iterdir():
        match = _FILE_NAME.match(resource.name)
        if match:
            migrations.append(
                Migration(int(match.group(1)), match.group(2), resource.read_text(encoding="utf-8"))
            )
    migrations.sort(key=lambda m: m.version)
    check_sequence(migrations)
    return tuple(migrations)


def check_sequence(migrations: Sequence[Migration]) -> None:
    versions = [m.version for m in migrations]
    if versions != list(range(1, len(versions) + 1)):
        raise ValueError(f"migration versions must be 1..n without gaps, got {versions}")


def schema_version(connection: sqlite3.Connection) -> int:
    (version,) = connection.execute("PRAGMA user_version").fetchone()
    return int(version)


def apply_migrations(
    connection: sqlite3.Connection,
    migrations: Sequence[Migration],
    *,
    before_first: Callable[[int], None] | None = None,
) -> list[int]:
    """Apply every migration newer than the database's version; return the versions applied.

    ``before_first`` is called with the current version just before the first pending
    migration runs (used to write a backup). If it raises, nothing is migrated.
    """
    check_sequence(migrations)
    current = schema_version(connection)
    pending = [m for m in migrations if m.version > current]
    if pending and before_first is not None:
        before_first(current)

    applied: list[int] = []
    for migration in pending:
        if migration.sql.startswith(_FOREIGN_KEYS_OFF):
            _apply_without_foreign_keys(connection, migration)
        else:
            _apply(connection, migration)
        applied.append(migration.version)
    return applied


_FOREIGN_KEYS_OFF = "-- foreign_keys: off\n"


def _apply(connection: sqlite3.Connection, migration: Migration) -> None:
    script = (
        f"BEGIN IMMEDIATE;\n{migration.sql}\nPRAGMA user_version = {migration.version};\nCOMMIT;"
    )
    try:
        connection.executescript(script)
    except sqlite3.Error as error:
        _rollback(connection)
        raise MigrationError(migration.version, error) from error


def _apply_without_foreign_keys(connection: sqlite3.Connection, migration: Migration) -> None:
    """SQLite's procedure for schema changes that rebuild a referenced table."""
    (enabled,) = connection.execute("PRAGMA foreign_keys").fetchone()
    connection.execute("PRAGMA foreign_keys = OFF")
    try:
        connection.executescript(f"BEGIN IMMEDIATE;\n{migration.sql}\n")
        broken = connection.execute("PRAGMA foreign_key_check").fetchone()
        if broken is not None:
            table, rowid, parent, _ = broken
            raise sqlite3.IntegrityError(
                f"row {rowid} of {table} references a missing row of {parent}"
            )
        connection.execute(f"PRAGMA user_version = {migration.version}")
        connection.execute("COMMIT")
    except sqlite3.Error as error:
        _rollback(connection)
        raise MigrationError(migration.version, error) from error
    finally:
        connection.execute(f"PRAGMA foreign_keys = {'ON' if enabled else 'OFF'}")


def _rollback(connection: sqlite3.Connection) -> None:
    if connection.in_transaction:
        connection.execute("ROLLBACK")
