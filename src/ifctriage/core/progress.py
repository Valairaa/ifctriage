"""Progress reporting and cancellation shared by the triage steps."""

from typing import Protocol


class CheckCancelledError(Exception):
    """Raised from a progress callback when the person cancelled the check."""


class Progress(Protocol):
    """Callback with the share of work done (0 to 1) and an optional message.

    It may raise `CheckCancelledError`; steps call it often so a cancel is quick.
    """

    def __call__(self, share: float, message: str | None = None) -> None: ...


def ignore_progress(share: float, message: str | None = None) -> None:
    """A progress callback that does nothing."""


def scaled(progress: Progress, start: float, end: float) -> Progress:
    """Map a step's 0..1 progress onto ``start..end`` of the whole run."""

    def report(share: float, message: str | None = None) -> None:
        progress(start + (end - start) * min(max(share, 0.0), 1.0), message)

    return report
