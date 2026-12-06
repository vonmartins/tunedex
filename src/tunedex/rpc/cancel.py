"""Cancelling a running request at its next progress point."""

import threading


class Cancelled(BaseException):
    """Raised inside a cancelled operation.

    A ``BaseException``, like ``KeyboardInterrupt``, so that the engine's handlers of
    ordinary errors never swallow it: tag writes restore their files and re-raise it, and
    library writes roll back.
    """


class Token:
    """Whether the request it belongs to was cancelled."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def check(self) -> None:
        """Raise ``Cancelled`` when the request was cancelled."""
        if self._event.is_set():
            raise Cancelled
