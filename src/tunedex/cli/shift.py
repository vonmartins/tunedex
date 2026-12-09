"""``tunedex shift``: move the cue, loop and grid times of chosen tracks."""

import decimal
from typing import Annotated

import typer

from tunedex.cli import _options
from tunedex.cli._flow import fail, reported_errors, run
from tunedex.planning.shifting import MAX_SHIFT_US

CONTEXT = {"ignore_unknown_options": True}
"""So that a negative amount such as -26 reaches the argument."""


def shift(
    ctx: typer.Context,
    ms: Annotated[
        str,
        typer.Argument(
            metavar="MS",
            help="Milliseconds to move the times by: positive is later, negative earlier."
            " Up to three decimals, at most 1000 either way.",
            show_default=False,
        ),
    ],
    track: _options.Tracks = None,
    where: _options.Where = None,
    any_of: _options.AnyOf = None,
    search: _options.Search = None,
    under: _options.Under = None,
    playlist: _options.Playlists = None,
    source: _options.Sources = None,
    missing: _options.Missing = False,
    apply: _options.Apply = False,
    yes: _options.Yes = False,
    as_json: _options.Json = False,
    _no_color: _options.NoColor = False,
) -> None:
    """Move the cues, loops and beat grid of the chosen tracks by a fixed amount.

    For offsets the measured timing corrections do not cover, such as a grid that sits
    late in every app. Without filters, every track is shifted. Only the library
    changes; the next export carries the new times to the apps.

    Example: tunedex shift -26 --playlist Techno/Peak
    """
    with reported_errors(as_json):
        offset_us = parse_ms(ms)
        selected = _options.selection(
            tracks=track,
            where=where,
            any_of=any_of,
            search=search,
            under=under,
            playlists=playlist,
            sources=source,
            missing=missing,
        )
    run(
        ctx,
        lambda engine: engine.plan_shift(offset_us, selection=selected),
        apply=apply,
        yes=yes,
        as_json=as_json,
    )


def parse_ms(text: str) -> int:
    """``text``, a number of milliseconds, in microseconds; fails for an invalid amount."""
    try:
        value = decimal.Decimal(text.strip())
    except decimal.InvalidOperation:
        fail(f"{text!r} is not a number of milliseconds")
    if not value.is_finite():
        fail(f"{text!r} is not a number of milliseconds")
    micro = value * 1000
    if micro != micro.to_integral_value():
        fail(f"{text} ms has more than three decimals")
    offset_us = int(micro)
    if offset_us == 0:
        fail("the shift must not be zero")
    if abs(offset_us) > MAX_SHIFT_US:
        fail(f"the shift must be at most {MAX_SHIFT_US // 1000} ms either way, not {text} ms")
    return offset_us
