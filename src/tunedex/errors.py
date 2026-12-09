"""The failures users can act on, and their stable error codes.

The codes are part of the JSON contract of the command line and of ``tunedex rpc``.
"""

from tunedex.adapters.errors import AdapterError
from tunedex.enrich.errors import EnrichError
from tunedex.planning import (
    ApplyFailedError,
    InvalidArgumentError,
    PlanError,
    StaleTargetError,
    UnknownPlaylistError,
)
from tunedex.rules.errors import RuleError
from tunedex.snapshots import SnapshotError
from tunedex.store import NotATunedexDatabaseError, NotFoundError, SchemaTooNewError, StoreError

# Failures users can act on: a one-line message, no traceback.
EXPECTED_ERRORS = (
    AdapterError,
    EnrichError,
    OSError,
    PlanError,
    RuleError,
    SnapshotError,
    StoreError,
)

# Error codes, most specific class first.
ERROR_CODES: tuple[tuple[type[Exception], str], ...] = (
    (UnknownPlaylistError, "unknown_playlist"),
    (StaleTargetError, "stale_target"),
    (ApplyFailedError, "apply_failed"),
    (NotATunedexDatabaseError, "not_a_library"),
    (SchemaTooNewError, "library_too_new"),
    (NotFoundError, "not_found"),
    (RuleError, "invalid_rule"),
    (InvalidArgumentError, "invalid_argument"),
    (AdapterError, "adapter_error"),
    (EnrichError, "enrich_error"),
    (PlanError, "plan_error"),
    (SnapshotError, "snapshot_error"),
    (StoreError, "store_error"),
    (OSError, "os_error"),
)


def error_code(error: Exception) -> str:
    """The stable code of an expected error."""
    return next(code for kind, code in ERROR_CODES if isinstance(error, kind))
