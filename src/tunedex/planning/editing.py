"""Planning edits by hand: the same values and tags set on every selected track."""

import dataclasses
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from tunedex.adapters.losses import display_name
from tunedex.model.errors import ValidationError
from tunedex.model.track import Track
from tunedex.planning.errors import InvalidArgumentError
from tunedex.planning.model import FieldChange, TrackChange
from tunedex.rules.errors import RuleError
from tunedex.rules.runner import field_value
from tunedex.store.operations import EditTrack

EDIT = "edit"
"""What made the changes of an edit, as each field change names it."""

EDITABLE_FIELDS = (
    "title",
    "artist",
    "album",
    "album_artist",
    "original_artist",
    "genre",
    "comment",
    "grouping",
    "composer",
    "producer",
    "lyricist",
    "remixer",
    "mix",
    "label",
    "extra1",
    "extra2",
    "year",
    "track_number",
    "disc_number",
    "bpm",
    "key",
    "energy",
    "rating",
    "color",
)
"""The fields an edit can set, in the order plans list them."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Edit:
    """Checked values: each field's new value as the model holds it, and tags to change."""

    values: Mapping[str, Any]
    add_tags: tuple[str, ...] = ()
    remove_tags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class EditPlan:
    operations: tuple[EditTrack, ...]
    tracks: tuple[TrackChange, ...]


def check_edit(
    values: Mapping[str, Any], add_tags: Sequence[str] = (), remove_tags: Sequence[str] = ()
) -> Edit:
    """``values`` as the model holds them; ``InvalidArgumentError`` naming what is not valid.

    ``None`` clears a field. Keys are read in any notation tunedex reads.
    """
    for name in values:
        if name not in EDITABLE_FIELDS:
            raise InvalidArgumentError(
                f"{name} cannot be edited; the fields are {', '.join(EDITABLE_FIELDS)}"
            )
    typed: dict[str, Any] = {}
    for name in EDITABLE_FIELDS:
        if name not in values:
            continue
        try:
            typed[name] = field_value(name, values[name])
        except RuleError as error:
            raise InvalidArgumentError(f"{name}: {error}") from None
    try:
        # The model's own checks: ranges, positive BPM, colors.
        checked = Track(path_origin="/edit", **typed)
    except ValidationError as error:
        raise InvalidArgumentError(f"{error.field}: {error.message}") from None
    added, removed = _tags(add_tags, "add"), _tags(remove_tags, "remove")
    both = sorted(set(added) & set(removed))
    if both:
        raise InvalidArgumentError(f"the tags {', '.join(both)} are both added and removed")
    if not typed and not added and not removed:
        raise InvalidArgumentError("the edit changes nothing: give a value or a tag")
    return Edit(
        values={name: getattr(checked, name) for name in typed},
        add_tags=added,
        remove_tags=removed,
    )


def _tags(tags: Sequence[str], verb: str) -> tuple[str, ...]:
    for tag in tags:
        if not isinstance(tag, str) or not tag.strip():  # pyright: ignore[reportUnnecessaryIsInstance]
            raise InvalidArgumentError(f"a tag to {verb} is empty")
    return tuple(dict.fromkeys(tag.strip() for tag in tags))


def plan_edit(edit: Edit, listed: Iterable[Track]) -> EditPlan:
    """The changes ``edit`` makes to the ``listed`` tracks; unchanged tracks are left out."""
    operations: list[EditTrack] = []
    changes: list[TrackChange] = []
    for track in sorted(listed, key=lambda t: t.path):
        removed = set(edit.remove_tags)
        kept = [tag for tag in track.tags if tag not in removed]
        tags = (*kept, *(tag for tag in edit.add_tags if tag not in kept))
        edited = dataclasses.replace(track, **edit.values, tags=tags)
        fields = tuple(
            FieldChange(name, getattr(track, name), getattr(edited, name), EDIT)
            for name in (*edit.values, "tags")
            if getattr(track, name) != getattr(edited, name)
        )
        if not fields:
            continue
        operations.append(EditTrack(edited))
        changes.append(
            TrackChange(
                change="updated",
                track_id=track.id,
                path=track.path,
                name=display_name(track),
                fields=fields,
            )
        )
    return EditPlan(operations=tuple(operations), tracks=tuple(changes))
