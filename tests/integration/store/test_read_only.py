import sqlite3
from pathlib import Path

import pytest

from tunedex.model.library import Library
from tunedex.model.track import Track
from tunedex.store import NotATunedexDatabaseError, Store


def test_read_only_store_reads_and_refuses_writes(tmp_path: Path) -> None:
    path = tmp_path / "library.db"
    with Store.open(path) as store:
        store.replace_library(Library.build([Track(path_origin=str(tmp_path / "a.mp3"))], ()))
        revision = store.revision()

    with Store.open_read_only(path) as reader:
        assert len(reader.list_tracks()) == 1
        assert reader.revision() == revision
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            reader.replace_library(Library())


def test_read_only_store_sees_later_commits(tmp_path: Path) -> None:
    path = tmp_path / "library.db"
    with Store.open(path) as writer, Store.open_read_only(path) as reader:
        before = reader.revision()
        writer.replace_library(Library.build([Track(path_origin=str(tmp_path / "a.mp3"))], ()))

        assert reader.revision() > before


def test_read_only_refuses_other_files(tmp_path: Path) -> None:
    path = tmp_path / "other.db"
    sqlite3.connect(path).execute("CREATE TABLE t (x)").connection.close()

    with pytest.raises(NotATunedexDatabaseError):
        Store.open_read_only(path)
