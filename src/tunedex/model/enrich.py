"""What enrich found for a track the last time its outcome changed."""

import dataclasses
import datetime
import enum
import math
import uuid
from dataclasses import dataclass

from tunedex.model.errors import ValidationError


class EnrichOutcome(enum.StrEnum):
    """Why enrich did or did not identify a track."""

    RECOGNIZED = "recognized"
    NOT_RECOGNIZED = "not_recognized"
    """No AcoustID match reached the minimum score."""
    NOT_IN_MUSICBRAINZ = "not_in_musicbrainz"
    """AcoustID knows the sound, but no MusicBrainz recording is linked to it."""
    AMBIGUOUS = "ambiguous"
    """Several recordings that length, title and words cannot tell apart."""
    REJECTED = "rejected"
    """The recording does not fit the track's own tags."""
    ID_CONFLICT = "id_conflict"
    """The MusicBrainz id the track carries points to another recording."""
    FAILED = "failed"
    """No fingerprint could be taken."""


@dataclass(frozen=True, slots=True, kw_only=True)
class EnrichState:
    """The latest enrich outcome of a track, and the ids it found. No fingerprint."""

    outcome: EnrichOutcome
    tried_at: datetime.datetime
    """When enrich found this state, in UTC."""
    fingerprint: bool = True
    """Whether a fingerprint was taken on that try."""
    acoustid_id: str | None = None
    """The best AcoustID match, when it reached the minimum score."""
    acoustid_score: float | None = None
    recording_id: str | None = None
    """The MusicBrainz recording, for a recognized track."""
    release_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.outcome, EnrichOutcome):  # pyright: ignore[reportUnnecessaryIsInstance]
            try:
                object.__setattr__(self, "outcome", EnrichOutcome(self.outcome))
            except ValueError:
                raise ValidationError("EnrichState", "outcome", "unknown outcome") from None
        if not isinstance(self.tried_at, datetime.datetime) or self.tried_at.tzinfo is None:  # pyright: ignore[reportUnnecessaryIsInstance]
            raise ValidationError("EnrichState", "tried_at", "must be an aware datetime")
        object.__setattr__(self, "tried_at", self.tried_at.astimezone(datetime.UTC))
        if self.fingerprint != (self.outcome is not EnrichOutcome.FAILED):
            raise ValidationError(
                "EnrichState", "fingerprint", "is false exactly when the outcome is failed"
            )
        for name in ("acoustid_id", "recording_id", "release_id"):
            _check_id(name, getattr(self, name))
        if (self.acoustid_id is None) != (self.acoustid_score is None):
            raise ValidationError(
                "EnrichState", "acoustid_score", "is given exactly with acoustid_id"
            )
        score = self.acoustid_score
        if score is not None and (
            type(score) not in (int, float) or not math.isfinite(score) or not 0 <= score <= 1
        ):
            raise ValidationError("EnrichState", "acoustid_score", "must be from 0 to 1")
        recognized = self.outcome is EnrichOutcome.RECOGNIZED
        if recognized and self.recording_id is None:
            raise ValidationError("EnrichState", "recording_id", "is required when recognized")
        if not recognized and (self.recording_id is not None or self.release_id is not None):
            raise ValidationError(
                "EnrichState", "recording_id", "is only kept for a recognized track"
            )

    def same_as(self, other: "EnrichState | None") -> bool:
        """Whether ``other`` holds the same outcome and ids, whenever it was found."""
        return other is not None and dataclasses.replace(other, tried_at=self.tried_at) == self


def _check_id(name: str, value: object) -> None:
    if value is None:
        return
    try:
        uuid.UUID(str(value))
    except ValueError:
        raise ValidationError("EnrichState", name, "must be a UUID") from None
    if not isinstance(value, str):
        raise ValidationError("EnrichState", name, "must be text")
