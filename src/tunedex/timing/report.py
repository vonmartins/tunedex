"""Counting which tracks' times were corrected, and why the others were not."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

from tunedex.model.unmapped import JSONValue
from tunedex.timing.table import Correction, Reason

_REASONS = {
    Reason.NO_OFFSET_FOR_CASE: "no offset is measured for {detail}",
    Reason.FILE_MISSING: "the file is not on this computer",
    Reason.FILE_UNREADABLE: "the file's start could not be read",
    Reason.UNMEASURED_PLATFORM: "no offset is measured for this app on {detail}",
    Reason.UNMEASURED_VERSION: "no offset is measured for {detail}",
}


def _detail(app: str, correction: Correction, limited: str | None) -> str | None:
    if correction.reason is Reason.NO_OFFSET_FOR_CASE and correction.timing is not None:
        return correction.timing.case.text
    if correction.reason in (Reason.UNMEASURED_PLATFORM, Reason.UNMEASURED_VERSION):
        return limited or app
    return None


@dataclass
class TimingReport:
    """How many tracks' times were corrected, and the others by reason."""

    corrected: int = 0
    not_corrected: Counter[tuple[Reason, str | None]] = field(
        default_factory=Counter[tuple[Reason, str | None]]
    )

    def add(self, app: str, correction: Correction, limited: str | None = None) -> None:
        """Count one track's correction in ``app``; ``limited`` names its platform or version."""
        if correction.reason is None:
            self.corrected += 1
        else:
            self.not_corrected[correction.reason, _detail(app, correction, limited)] += 1

    def extend(self, others: Iterable["TimingReport"]) -> None:
        for other in others:
            self.corrected += other.corrected
            self.not_corrected.update(other.not_corrected)

    @property
    def empty(self) -> bool:
        return not self.corrected and not self.not_corrected

    def to_json(self) -> dict[str, JSONValue]:
        return {
            "corrected": self.corrected,
            "not_corrected": [
                {"reason": reason.value, "detail": detail, "tracks": count, "text": text}
                for (reason, detail), count, text in self._groups()
            ],
        }

    def lines(self) -> list[str]:
        """One line for people, then one per reason."""
        total = sum(self.not_corrected.values())
        lines = [f"Timing: {_tracks(self.corrected)} corrected, {total} not corrected"]
        lines += [f"  {count} not corrected: {text}" for _, count, text in self._groups()]
        return lines

    def _groups(self) -> list[tuple[tuple[Reason, str | None], int, str]]:
        groups = sorted(self.not_corrected.items(), key=lambda item: (-item[1], item[0][0].value))
        return [(key, count, _REASONS[key[0]].format(detail=key[1])) for key, count in groups]


def _tracks(count: int) -> str:
    return f"{count} track" if count == 1 else f"{count} tracks"
