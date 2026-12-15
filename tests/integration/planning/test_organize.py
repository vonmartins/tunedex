"""Planning an organize (specs/file-organizing)."""

import contextlib
import datetime
import os
from pathlib import Path

import pytest

from support.audio import tagged_copy
from tunedex.model.paths import normalize_path
from tunedex.planning import (
    ApplyFailedError,
    Engine,
    InvalidArgumentError,
    PlanError,
    assume_yes,
)
from tunedex.planning import engine as engine_module
from tunedex.planning.organizing import files_to_clean
from tunedex.planning.render import render_text
from tunedex.query import Selection
from tunedex.snapshots import SnapshotStore
from tunedex.store import Store


def norm(path: Path) -> str:
    return normalize_path(str(path))


def files(folder: Path) -> list[str]:
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def moves(engine: Engine, **options: object) -> list[tuple[str | None, str]]:
    plan = engine.plan_organize(**options)  # type: ignore[arg-type]
    return [(t.old_path, t.path) for t in plan.tracks]


@pytest.fixture
def music(engine: Engine, tmp_path: Path) -> Path:
    """A library folder `music`, main, with a messy `dl` folder, scanned."""
    root = tmp_path / "music"
    tagged_copy(root / "dl", "mp3", "x.mp3", genre="Techno", artist="Rødhåd", title="Target")
    tagged_copy(root / "dl" / "new 2", "flac", "y.flac", artist="Bicep", title="Glue")
    engine.apply(engine.plan_folders(add=[root]), assume_yes)
    engine.apply(engine.plan_scan(), assume_yes)
    return root


def test_paths_from_the_tags(engine: Engine, music: Path) -> None:
    before = files(music)

    plan = engine.plan_organize(pattern="{genre|Unsorted}/{artist} - {title}")

    assert [(t.old_path, t.path) for t in plan.tracks] == [
        (norm(music / "dl/new 2/y.flac"), norm(music / "Unsorted/Bicep - Glue.flac")),
        (norm(music / "dl/x.mp3"), norm(music / "Techno/Rødhåd - Target.mp3")),
    ]
    assert plan.target == "renames"
    assert files(music) == before


def test_default_pattern(engine: Engine, music: Path) -> None:
    assert (norm(music / "dl/new 2/y.flac"), norm(music / "Unsorted/Bicep - Glue.flac")) in moves(
        engine
    )


def test_destination_named(engine: Engine, store: Store, music: Path, tmp_path: Path) -> None:
    big = tmp_path / "big"
    big.mkdir()

    plan = engine.plan_organize(to=big)

    assert all(t.path.startswith(norm(big) + "/") for t in plan.tracks)
    assert any("not in a library folder" in w for w in plan.warnings)
    assert store.main_library_folder() == norm(music)


def test_tracks_outside_the_library_folders(engine: Engine, music: Path, tmp_path: Path) -> None:
    downloads = tmp_path / "Downloads"
    tagged_copy(downloads, "mp3", "z.mp3", genre="House", artist="A", title="B")
    engine.apply(engine.plan_scan(downloads), assume_yes)

    assert (norm(downloads / "z.mp3"), norm(music / "House/A - B.mp3")) in moves(engine)


def test_already_organized(engine: Engine, music: Path) -> None:
    engine.apply(engine.plan_organize(), assume_yes)

    assert engine.plan_organize().empty


def test_missing_file(engine: Engine, music: Path) -> None:
    (music / "dl" / "x.mp3").unlink()

    plan = engine.plan_organize()

    assert len(plan.tracks) == 1
    assert any("x.mp3: not moved, the file is missing" in w for w in plan.warnings)


def test_no_destination(engine: Engine) -> None:
    with pytest.raises(InvalidArgumentError, match="no library folders"):
        engine.plan_organize()


def test_slash_in_a_field(engine: Engine, store: Store, music: Path) -> None:
    tagged_copy(music / "dl", "mp3", "acdc.mp3", artist="AC/DC", title="T.N.T")
    engine.apply(engine.plan_scan(), assume_yes)

    planned = dict(moves(engine, pattern="{artist}/{title}"))

    assert planned[norm(music / "dl/acdc.mp3")] == norm(music / "AC_DC/T.N.T.mp3")


def test_empty_segment_and_missing_field_skipped_without_unsorted(
    engine: Engine, music: Path
) -> None:
    tagged_copy(music / "dl", "mp3", "dots.mp3", artist="...", title="B")
    engine.apply(engine.plan_scan(), assume_yes)

    plan = engine.plan_organize(pattern="{artist}/{title}", unsorted="")
    nogenre = engine.plan_organize(pattern="{genre}/{title}", unsorted="")

    assert any("dots.mp3: not moved, the pattern gives it an empty" in w for w in plan.warnings)
    assert any("y.flac: not moved, it has no genre" in w for w in nogenre.warnings)


def test_unnamed_tracks_go_to_unsorted(engine: Engine, music: Path) -> None:
    tagged_copy(music / "dl", "mp3", "dots.mp3", artist="...", title="B")
    tagged_copy(music / "dl", "mp3", "z.mp3", title="C")
    engine.apply(engine.plan_scan(), assume_yes)

    plan = engine.plan_organize(pattern="{genre}/{artist} - {title}")

    assert sorted((t.old_path, t.path) for t in plan.tracks) == [
        (norm(music / "dl/dots.mp3"), norm(music / "Unsorted/dots.mp3")),
        (norm(music / "dl/new 2/y.flac"), norm(music / "Unsorted/y.flac")),
        (norm(music / "dl/x.mp3"), norm(music / "Techno/Rødhåd - Target.mp3")),
        (norm(music / "dl/z.mp3"), norm(music / "Unsorted/z.mp3")),
    ]
    assert "3 tracks with no genre go to Unsorted" in plan.warnings
    assert not any("not moved" in w for w in plan.warnings)


def test_empty_name_goes_to_unsorted(engine: Engine, music: Path) -> None:
    tagged_copy(music / "dl", "mp3", "dots.mp3", artist="...", title="B")
    engine.apply(engine.plan_scan(), assume_yes)

    plan = engine.plan_organize(pattern="{artist|X}/{title}", unsorted="Inbox")

    assert (norm(music / "dl/dots.mp3"), norm(music / "Inbox/dots.mp3")) in [
        (t.old_path, t.path) for t in plan.tracks
    ]
    assert "1 track with an empty name goes to Inbox" in plan.warnings


def test_unsorted_is_idempotent(engine: Engine, music: Path) -> None:
    engine.apply(engine.plan_organize(pattern="{genre}/{title}"), assume_yes)

    again = engine.plan_organize(pattern="{genre}/{title}")

    assert (music / "Unsorted" / "y.flac").is_file()
    assert again.tracks == ()
    assert not any("Unsorted" in w for w in again.warnings)


def test_unsorted_path_taken_is_skipped(engine: Engine, music: Path) -> None:
    tagged_copy(music / "Unsorted", "flac", "y.flac", artist="A", title="Other")

    plan = engine.plan_organize(pattern="{genre}/{title}", selection=Selection(search="Glue"))

    assert plan.tracks == ()
    assert any("y.flac: not moved" in w and "already has that name" in w for w in plan.warnings)
    assert not any("go to Unsorted" in w or "goes to Unsorted" in w for w in plan.warnings)


@pytest.mark.parametrize("name", ["a/b", "..", "CON", " x"])
def test_bad_unsorted_folder(engine: Engine, music: Path, name: str) -> None:
    with pytest.raises(PlanError, match="not a valid folder name"):
        engine.plan_organize(unsorted=name)


def test_two_tracks_to_one_path(engine: Engine, music: Path) -> None:
    tagged_copy(music / "other", "mp3", "x.mp3", genre="Techno", artist="Rødhåd", title="Target")
    engine.apply(engine.plan_scan(), assume_yes)

    plan = engine.plan_organize()

    assert [t.old_path for t in plan.tracks] == [norm(music / "dl/new 2/y.flac")]
    assert any("none of them is moved" in w for w in plan.warnings)


def test_path_taken(engine: Engine, music: Path) -> None:
    taken = music / "Techno" / "Rødhåd - Target.mp3"
    taken.parent.mkdir()
    taken.write_bytes(b"not audio")

    plan = engine.plan_organize()

    assert any("x.mp3: not moved" in w and "already has that name" in w for w in plan.warnings)


def test_same_name_elsewhere_is_taken(engine: Engine, music: Path) -> None:
    """A file named like the track in another folder is in the way, not the track itself."""
    other = music / "Techno" / "x.mp3"
    other.parent.mkdir()
    other.write_bytes(b"not audio")

    plan = engine.plan_organize(pattern="{genre|Unsorted}/x")

    assert any("dl/x.mp3: not moved" in w.replace(os.sep, "/") for w in plan.warnings)


def test_selection(engine: Engine, music: Path) -> None:
    plan = engine.plan_organize(selection=Selection(search="glue"))

    assert [t.old_path for t in plan.tracks] == [norm(music / "dl/new 2/y.flac")]


def test_other_apps_warned(engine: Engine, store: Store, music: Path) -> None:
    track = store.find_track_by_path(str(music / "dl" / "x.mp3"))
    assert track is not None
    now = datetime.datetime(2026, 12, 12, tzinfo=datetime.UTC)
    store.record_sync("mixxx-0123456789ab", {}, now, source_values={track.id: {}})

    plan = engine.plan_organize()

    assert any(
        w.startswith("the Mixxx database mixxx-0123456789ab still refers to the old paths of 1")
        for w in plan.warnings
    )


# Clean


def clutter(music: Path) -> None:
    for name in ("a.asd", "cover.jpg", "set.m3u8", "notes.txt", "desktop.ini", "track.cue"):
        (music / "dl" / name).write_bytes(b"x" * 10)
    (music / ".git").mkdir()
    (music / ".git" / "config").write_bytes(b"x")
    (music / "dl" / "rare.opus").write_bytes(b"x")


def test_clean_listed(engine: Engine, music: Path) -> None:
    clutter(music)

    plan = engine.plan_organize(clean=True)

    assert sorted(Path(f.path).name for f in plan.trash) == [
        "a.asd",
        "cover.jpg",
        "desktop.ini",
        "notes.txt",
    ]
    assert all(f.size == 10 for f in plan.trash)
    assert any("not brought back by a snapshot restore" in w for w in plan.warnings)
    assert "Files to move to the trash: 4" in render_text(plan)


def test_without_clean_nothing_listed(engine: Engine, music: Path) -> None:
    clutter(music)

    assert engine.plan_organize().trash == ()


def test_clean_leaves_links_home_and_outside_alone(
    engine: Engine, store: Store, music: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "Downloads"
    outside.mkdir()
    (outside / "cover.jpg").write_bytes(b"x")
    with contextlib.suppress(OSError):  # no symbolic links on Windows without the right
        (music / "link.jpg").symlink_to(outside / "cover.jpg")
    assert store.path is not None
    home = store.path.parent
    if home.is_relative_to(music):
        (home / "notes.txt").write_bytes(b"x")

    plan = engine.plan_organize(clean=True)

    assert [Path(f.path).name for f in plan.trash] == []


def test_clean_under(engine: Engine, music: Path) -> None:
    clutter(music)
    (music / "keep").mkdir()
    (music / "keep" / "cover.jpg").write_bytes(b"x")

    plan = engine.plan_organize(clean=True, under=music / "keep")

    assert [Path(f.path).name for f in plan.trash] == ["cover.jpg"]


# Applying


@pytest.fixture
def trashed(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Files sent to the system trash, which the tests only record and delete."""
    sent: list[str] = []

    def trash(path: str) -> None:
        sent.append(path)
        Path(path).unlink()

    monkeypatch.setattr(engine_module, "send2trash", trash)
    return sent


def test_files_moved(engine: Engine, store: Store, music: Path) -> None:
    result = engine.apply(engine.plan_organize(), assume_yes)

    assert result.files_renamed == 2
    assert files(music) == ["Techno/Rødhåd - Target.mp3", "Unsorted/Bicep - Glue.flac"]
    assert sorted(t.path for t in store.list_tracks()) == [
        norm(music / "Techno/Rødhåd - Target.mp3"),
        norm(music / "Unsorted/Bicep - Glue.flac"),
    ]
    rescan = engine.plan_scan()
    assert not [t for t in rescan.tracks if t.change in ("added", "missing", "moved")]


def test_old_folder_emptied(engine: Engine, music: Path) -> None:
    engine.apply(engine.plan_organize(), assume_yes)

    assert not (music / "dl").exists()
    assert music.is_dir()


def test_library_folder_itself_stays(engine: Engine, music: Path, tmp_path: Path) -> None:
    big = tmp_path / "big"
    big.mkdir()
    engine.apply(engine.plan_folders(add=[big], main=big), assume_yes)

    engine.apply(engine.plan_organize(), assume_yes)

    assert music.is_dir() and list(music.iterdir()) == []
    assert files(big) == ["Techno/Rødhåd - Target.mp3", "Unsorted/Bicep - Glue.flac"]


def test_outside_the_library_folders(engine: Engine, music: Path, tmp_path: Path) -> None:
    downloads = tmp_path / "Downloads" / "new"
    tagged_copy(downloads, "mp3", "z.mp3", genre="House", artist="A", title="B")
    engine.apply(engine.plan_scan(downloads), assume_yes)

    engine.apply(engine.plan_organize(), assume_yes)

    assert (music / "House" / "A - B.mp3").is_file()
    assert downloads.is_dir()


def test_failure_halfway(
    engine: Engine, store: Store, music: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for index in range(3):
        tagged_copy(music / "more", "mp3", f"{index}.mp3", genre="G{index}", artist="A",
                    title=f"T{index}")  # fmt: skip
    engine.apply(engine.plan_scan(), assume_yes)
    before, revision = files(music), store.revision()
    calls: list[Path] = []
    real = engine_module.move_file

    def failing(old: Path, new: Path) -> tuple[Path, ...]:
        calls.append(old)
        if len(calls) == 3:
            raise OSError(f"{old}: permission denied")
        return real(old, new)

    monkeypatch.setattr(engine_module, "move_file", failing)
    with pytest.raises(ApplyFailedError) as raised:
        engine.apply(engine.plan_organize(), assume_yes)

    assert raised.value.restored
    assert files(music) == before
    assert sorted(p.name for p in music.iterdir()) == ["dl", "more"]
    assert store.revision() == revision


def test_clean_applied(engine: Engine, music: Path, trashed: list[str]) -> None:
    clutter(music)

    result = engine.apply(engine.plan_organize(clean=True), assume_yes)

    assert sorted(Path(p).name for p in trashed) == [
        "a.asd",
        "cover.jpg",
        "desktop.ini",
        "notes.txt",
    ]
    assert result.files_trashed == 4
    assert sorted(p.name for p in (music / "dl").iterdir()) == [
        "rare.opus",
        "set.m3u8",
        "track.cue",
    ]


def test_without_clean(engine: Engine, music: Path, trashed: list[str]) -> None:
    (music / "dl" / "cover.jpg").write_bytes(b"x")

    engine.apply(engine.plan_organize(), assume_yes)

    assert trashed == []
    assert (music / "dl" / "cover.jpg").is_file()


def test_clean_skips_a_changed_file(engine: Engine, music: Path, trashed: list[str]) -> None:
    clutter(music)
    plan = engine.plan_organize(clean=True)
    (music / "dl" / "notes.txt").write_bytes(b"changed, longer")

    result = engine.apply(plan, assume_yes)

    assert (music / "dl" / "notes.txt").is_file()
    assert any("notes.txt was not moved to the trash" in w for w in result.warnings)


def test_undo(engine: Engine, store: Store, snapshots: SnapshotStore, music: Path) -> None:
    before = files(music)
    old_paths = sorted(t.path for t in store.list_tracks())
    result = engine.apply(engine.plan_organize(), assume_yes)
    assert result.snapshot is not None and store.path is not None
    path = store.path
    store.close()

    snapshots.restore(snapshots.get("renames", result.snapshot))

    assert files(music) == before
    assert sorted(p.name for p in music.iterdir()) == ["dl"]
    with Store.open(path) as restored:
        assert sorted(t.path for t in restored.list_tracks()) == old_paths


def test_clean_skips_the_home(music: Path) -> None:
    home = music / "tunedex-home"
    home.mkdir()
    (home / "rules.yaml").write_bytes(b"x")
    (music / "dl" / "cover.jpg").write_bytes(b"x")

    listed = files_to_clean([music], skip=[home])

    assert [Path(f.path).name for f in listed] == ["cover.jpg"]
