"""Rekordbox times moved onto each file's own timeline."""

from pathlib import Path

from support.mp3 import mp3
from support.rekordbox import RekordboxXml
from tunedex.adapters.rekordbox import RekordboxAdapter
from tunedex.model.beatgrid import BeatMarker
from tunedex.model.cue import Cue, CueKind
from tunedex.model.track import Track
from tunedex.timing.table import Reason


def audio(folder: Path, name: str, **options: str) -> str:
    path = folder / name
    path.write_bytes(mp3(**options))  # pyright: ignore[reportArgumentType]
    return path.as_posix()


def read(xml: RekordboxXml, tmp_path: Path) -> tuple[dict[str, Track], dict[str, Reason | None]]:
    result = RekordboxAdapter().read(xml.write(tmp_path / "rekordbox.xml"))
    tracks = {Path(t.path_origin).name: t for t in result.library.tracks.values()}
    reasons = {
        Path(result.library.tracks[i].path_origin).name: c.reason for i, c in result.timing.items()
    }
    return tracks, reasons


def test_rekordbox_7_export(tmp_path: Path) -> None:
    xml = RekordboxXml(version="7.3.0")
    lame = xml.add_track(audio(tmp_path, "lame.mp3"))
    xml.add_tempo(lame, "1.050", "120.00")
    plain = xml.add_track(audio(tmp_path, "plain.mp3", tag="none"))
    xml.add_mark(plain, "1.024", num=0)

    tracks, reasons = read(xml, tmp_path)

    assert tracks["lame.mp3"].beatgrid is not None
    assert tracks["lame.mp3"].beatgrid.markers == (
        BeatMarker(position_us=999_887, bpm=120.0, beat=1),
    )
    assert tracks["plain.mp3"].cues == (Cue(kind=CueKind.HOT, start_us=1_000_009, slot=0),)
    assert reasons == {"lame.mp3": None, "plain.mp3": None}


def test_ffmpeg_mp3_is_not_corrected(tmp_path: Path) -> None:
    xml = RekordboxXml(version="7.3.0")
    track = xml.add_track(audio(tmp_path, "lavf.mp3", encoder="Lavf58.76"))
    xml.add_mark(track, "1.050", num=0)

    tracks, reasons = read(xml, tmp_path)

    assert tracks["lavf.mp3"].cues[0].start_us == 1_050_000
    assert reasons == {"lavf.mp3": Reason.NO_OFFSET_FOR_CASE}


def test_unknown_rekordbox_version(tmp_path: Path) -> None:
    xml = RekordboxXml(version="4.2")
    track = xml.add_track(audio(tmp_path, "lame.mp3"))
    xml.add_mark(track, "1.050", num=0)

    tracks, reasons = read(xml, tmp_path)

    assert tracks["lame.mp3"].cues[0].start_us == 1_050_000
    assert reasons == {"lame.mp3": Reason.UNMEASURED_VERSION}


def test_missing_file_and_tracks_without_times(tmp_path: Path) -> None:
    xml = RekordboxXml(version="7.3.0")
    gone = xml.add_track((tmp_path / "gone.mp3").as_posix())
    xml.add_mark(gone, "1.050", num=0)
    xml.add_track(audio(tmp_path, "bare.mp3"))

    tracks, reasons = read(xml, tmp_path)

    assert tracks["gone.mp3"].cues[0].start_us == 1_050_000
    assert reasons == {"gone.mp3": Reason.FILE_MISSING}
