import datetime

import pytest

from tunedex.model.enrich import EnrichOutcome, EnrichState
from tunedex.model.key import parse_open_key
from tunedex.model.playlist import Rule
from tunedex.model.track import Track
from tunedex.query import parse_where
from tunedex.query.where import rule_where, where_rule
from tunedex.rules import RuleError


def track(**fields: object) -> Track:
    return Track(path_origin="/music/a.mp3", **fields)  # pyright: ignore[reportArgumentType]


def test_text_contains_ignores_case() -> None:
    where = parse_where("title ~ remix")

    assert where.holds(track(title="Storm (Mira Remix)"))
    assert not where.holds(track(title="Storm"))


def test_number_range() -> None:
    low, high = parse_where("bpm>=170"), parse_where("bpm<180")

    assert [
        bpm
        for bpm in (169.9, 170, 175.5, 180)
        if low.holds(track(bpm=bpm)) and high.holds(track(bpm=bpm))
    ] == [170, 175.5]


def test_operators() -> None:
    assert parse_where("genre=techno").holds(track(genre="Techno"))
    assert parse_where("genre!=House").holds(track(genre="Techno"))
    assert parse_where("genre!~hou").holds(track(genre="Techno"))
    assert parse_where("year>2000").holds(track(year=2001))
    assert parse_where("year<=2000").holds(track(year=2000))


def test_empty_and_not_empty() -> None:
    assert parse_where("genre=").holds(track())
    assert not parse_where("genre=").holds(track(genre="Techno"))
    assert parse_where("genre!=").holds(track(genre="Techno"))


def test_dates_keys_and_tags() -> None:
    assert parse_where("date_added>=2026-01-01").holds(
        track(date_added=datetime.datetime(2026, 3, 1, 18, tzinfo=datetime.UTC))
    )
    assert parse_where("key=1m").holds(track(key=parse_open_key("1m")))
    assert parse_where("key=Am").holds(track(key=parse_open_key("1m")))
    assert parse_where("tags=warmup").holds(track(tags=("Warmup",)))
    assert parse_where("tags!=peak").holds(track(tags=("Warmup",)))


def test_operator_in_the_value_is_kept() -> None:
    where = parse_where("title~a=b")

    assert (where.op, where.values) == ("contains", ("a=b",))


@pytest.mark.parametrize("text", ["gnre=Techno", "bpm>fast", "title>a", "genre", "=x", "key=H"])
def test_invalid_expressions_name_the_expression(text: str) -> None:
    with pytest.raises(RuleError, match=f"'{text}'"):
        parse_where(text)


ENRICH_TIME = datetime.datetime(2026, 12, 9, tzinfo=datetime.UTC)


def tried(outcome: str) -> Track:
    if outcome == "recognized":
        state = EnrichState(
            outcome=EnrichOutcome.RECOGNIZED,
            tried_at=ENRICH_TIME,
            recording_id="5b11f4ce-a62d-471e-81fc-a69a8278c7da",
        )
    else:
        state = EnrichState(outcome=EnrichOutcome(outcome), tried_at=ENRICH_TIME)
    return track(enrich=state)


def test_enrich_outcome() -> None:
    where = parse_where("enrich=not_recognized")

    assert where.holds(tried("not_recognized"))
    assert not where.holds(tried("recognized"))
    assert not where.holds(track())


def test_enrich_never_tried_and_not_recognized() -> None:
    never, other = parse_where("enrich="), parse_where("enrich!=recognized")

    assert never.holds(track()) and not never.holds(tried("ambiguous"))
    assert other.holds(tried("ambiguous")) and not other.holds(tried("recognized"))


def test_unknown_enrich_outcome() -> None:
    with pytest.raises(RuleError, match="unknown outcome 'unknown'"):
        parse_where("enrich=unknown")
    with pytest.raises(RuleError, match="operator 'contains' does not apply to enrich"):
        parse_where("enrich~recog")


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("bpm>=128", Rule(field="bpm", operator="gte", values=(128,))),
        ("bpm<127.5", Rule(field="bpm", operator="lt", values=(127.5,))),
        ("genre=Techno", Rule(field="genre", operator="equals", values=("Techno",))),
        ("genre!=Techno", Rule(field="genre", operator="not_equals", values=("Techno",))),
        ("title~remix", Rule(field="title", operator="contains", values=("remix",))),
        ("title!~edit", Rule(field="title", operator="not_contains", values=("edit",))),
        ("bpm>120", Rule(field="bpm", operator="gt", values=(120,))),
        ("bpm<=130", Rule(field="bpm", operator="lte", values=(130,))),
        ("tags=peak", Rule(field="tags", operator="contains", values=("peak",))),
        ("tags!=warmup", Rule(field="tags", operator="not_contains", values=("warmup",))),
        ("comment=", Rule(field="comment", operator="empty")),
        ("comment!=", Rule(field="comment", operator="not_empty")),
    ],
)
def test_rule_round_trip(text: str, rule: Rule) -> None:
    assert where_rule(text) == rule
    assert rule_where(rule) == text


@pytest.mark.parametrize(
    "rule",
    [
        Rule(field="genre", operator="starts_with", values=("Tech",)),
        Rule(field="genre", operator="in", values=("Techno", "House")),
        Rule(field="title", operator="equals", values=(" padded",)),
        Rule(field="title", operator="equals", values=("",)),
        Rule(field="nope", operator="equals", values=("x",)),
    ],
)
def test_rule_without_where(rule: Rule) -> None:
    assert rule_where(rule) is None


def test_where_rule_refused() -> None:
    with pytest.raises(RuleError, match="bpm>=fast"):
        where_rule("bpm>=fast")
