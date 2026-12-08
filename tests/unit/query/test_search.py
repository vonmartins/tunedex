import pytest

from tunedex.model.track import Track
from tunedex.query.search import fold, matcher


@pytest.mark.parametrize(
    ("text", "folded"),
    [
        ("Rødhåd", "rodhad"),
        ("ÆON", "aeon"),
        ("Straße", "strasse"),
        ("Łódź", "lodz"),
        ("Café Del Mar", "cafe del mar"),
    ],
)
def test_fold_drops_case_and_accents(text: str, folded: str) -> None:
    assert fold(text) == folded


def _track(**fields: str) -> Track:
    path = fields.pop("path", "/music/dl/x.mp3")
    return Track(path_origin=path, **fields)  # pyright: ignore[reportArgumentType]


def test_words_may_be_in_different_fields() -> None:
    track = _track(artist="Rødhåd", title="Target Fuse")
    test = matcher("rodhad fuse")
    assert test is not None
    assert test(track)


def test_every_word_must_appear() -> None:
    test = matcher("rodhad acid")
    assert test is not None
    assert not test(_track(artist="Rødhåd", title="Target Fuse"))


def test_file_name_is_searched_but_not_its_folder() -> None:
    track = _track(path="/music/acid/dl/acid-test.mp3")
    test = matcher("test")
    assert test is not None
    assert test(track)
    folder_only = matcher("dl")
    assert folder_only is not None
    assert not folder_only(track)


@pytest.mark.parametrize("field", ["album", "remixer", "label", "comment"])
def test_other_fields_are_searched(field: str) -> None:
    test = matcher("needle")
    assert test is not None
    assert test(_track(**{field: "A Needle Here"}))


def test_part_of_a_word_matches() -> None:
    test = matcher("rodh")
    assert test is not None
    assert test(_track(artist="Rødhåd"))


@pytest.mark.parametrize("text", ["", "   "])
def test_empty_search_is_no_filter(text: str) -> None:
    assert matcher(text) is None
