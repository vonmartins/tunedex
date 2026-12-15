import pytest

from tunedex.model.key import Key, Mode
from tunedex.model.track import Track
from tunedex.renaming import (
    DEFAULT_PATH_PATTERN,
    DEFAULT_PATTERN,
    Missing,
    PatternError,
    parse_path_pattern,
    parse_pattern,
    safe_name,
)

TRACK = Track(path_origin="/music/dl/x.mp3", artist="Sam Paganini", title="Galaxy")


def name(track: Track, pattern: str = DEFAULT_PATTERN, extension: str = ".mp3") -> str | None:
    stem = parse_pattern(pattern).format(track)
    assert isinstance(stem, str), stem
    return safe_name(stem, extension)


def test_default_pattern() -> None:
    assert name(TRACK) == "Sam Paganini - Galaxy.mp3"


def test_optional_part() -> None:
    pattern = "{artist} - {title}{ (remixer remix)}"
    remixed = Track(path_origin="/m/a.mp3", artist="Bicep", title="Glue", remixer="Scuba")
    plain = Track(path_origin="/m/b.mp3", artist="Bicep", title="Glue")
    assert name(remixed, pattern) == "Bicep - Glue (Scuba remix).mp3"
    assert name(plain, pattern) == "Bicep - Glue.mp3"


def test_formats_of_numbers_and_keys() -> None:
    track = Track(
        path_origin="/m/a.flac",
        artist="Bicep",
        title="Glue",
        year=2017,
        bpm=127.6,
        key=Key(tonic=9, mode=Mode.MINOR),
        track_number=3,
    )
    pattern = "{track_number} {artist} - {title} [{year}] {bpm} {key}"
    assert name(track, pattern, ".flac") == "03 Bicep - Glue [2017] 128 1m.flac"


def test_fallback() -> None:
    track = Track(path_origin="/m/a.mp3", title="Glue")
    pattern = "{artist|Unknown} - {title|x}"
    assert name(track, pattern) == "Unknown - Glue.mp3"
    assert name(TRACK, pattern) == "Sam Paganini - Galaxy.mp3"


def test_missing_field() -> None:
    track = Track(path_origin="/m/a.mp3", title="Galaxy")
    assert parse_pattern(DEFAULT_PATTERN).format(track) == Missing("artist")


@pytest.mark.parametrize(
    ("pattern", "message"),
    [
        ("{artist} - {name}", "unknown field 'name'"),
        ("{artist} - {title", "without"),
        ("artist} - {title}", "without"),
        ("{ (foo remix)}", "exactly one field"),
        ("{ (remixer mix)}", "exactly one field"),
        ("{{title}}", "nested"),
        ("no fields", "has no field"),
        ("{}", "exactly one field"),
        ("{ (remixer remix)|x}", "fallback"),
        ("{genre|}", "empty fallback"),
        ("{name|x}", "unknown field 'name'"),
    ],
)
def test_bad_patterns(pattern: str, message: str) -> None:
    with pytest.raises(PatternError, match=message):
        parse_pattern(pattern)


def test_forbidden_characters() -> None:
    track = Track(path_origin="/m/a.mp3", artist="AC/DC", title="Who: Made Who?")
    assert name(track) == "AC_DC - Who - Made Who_.mp3"


@pytest.mark.parametrize(
    ("stem", "expected"),
    [
        ('a\\b*c?"d<e>f|g', "a_b_c__d_e_f_g.mp3"),
        ("tab\there", "tab_here.mp3"),
        ("  spaced   out  ", "spaced out.mp3"),
        ("ends with dots...", "ends with dots.mp3"),
        ("CON", "CON_.mp3"),
        ("com1", "com1_.mp3"),
        ("NUL.remix", "NUL_.remix.mp3"),
        ("CONTROL", "CONTROL.mp3"),
        ("...", None),
        # Names from a real collection.
        ("Conformal - Tåglek", "Conformal - Tåglek.mp3"),
        (
            "Zombie Nation (Hardtrance Remix) - Zoinks",
            "Zombie Nation (Hardtrance Remix) - Zoinks.mp3",
        ),
        ("Âme - Rej (Original Mix)", "Âme - Rej (Original Mix).mp3"),
        ("DJ Koze - XTC: Edit", "DJ Koze - XTC - Edit.mp3"),
    ],
)
def test_safe_names(stem: str, expected: str | None) -> None:
    assert safe_name(stem, ".mp3") == expected


def test_decomposed_names_are_composed() -> None:
    assert safe_name("Åme", ".mp3") == "Åme.mp3"


def test_long_names_are_cut_to_255_bytes() -> None:
    cut = safe_name("é" * 300, ".flac")
    assert cut is not None
    assert len(cut.encode()) <= 255
    assert cut.endswith(".flac")
    assert cut.startswith("é")


def test_the_extension_is_kept() -> None:
    assert safe_name("Galaxy", ".MP3") == "Galaxy.MP3"


# Patterns with folders (specs/file-organizing)


def path(track: Track, pattern: str, extension: str = ".mp3") -> object:
    return parse_path_pattern(pattern).format(track, extension)


def test_path_segments() -> None:
    track = Track(path_origin="/m/a.mp3", artist="Rødhåd", title="Target", genre="Techno")
    assert path(track, "{genre}/{artist} - {title}") == ("Techno", "Rødhåd - Target.mp3")
    assert path(track, "Music/{genre|Unsorted}/{title}") == ("Music", "Techno", "Target.mp3")
    assert path(TRACK, DEFAULT_PATH_PATTERN) == ("Unsorted", "Sam Paganini - Galaxy.mp3")


def test_slash_in_a_field() -> None:
    track = Track(path_origin="/m/a.mp3", artist="AC/DC", title="T.N.T.")
    assert path(track, "{artist}/{title}") == ("AC_DC", "T.N.T.mp3")


def test_braces_keep_slashes() -> None:
    track = Track(path_origin="/m/a.mp3", artist="A", title="B", remixer="C")
    assert path(track, "{artist}/{title}{ / remixer}") == ("A", "B _ C.mp3")


def test_empty_segment_and_missing_field() -> None:
    track = Track(path_origin="/m/a.mp3", artist="...", title="B")
    assert path(track, "{artist}/{title}") is None
    assert path(Track(path_origin="/m/a.mp3", title="B"), "{artist}/{title}") == Missing("artist")


@pytest.mark.parametrize(
    ("pattern", "message"),
    [
        ("/{artist}", "empty folder name"),
        ("{artist}/", "empty folder name"),
        ("{genre}//{artist}", "empty folder name"),
        ("Music/Sorted", "has no field"),
        ("{genre}/{name}", "unknown field 'name'"),
    ],
)
def test_bad_path_patterns(pattern: str, message: str) -> None:
    with pytest.raises(PatternError, match=message):
        parse_path_pattern(pattern)
