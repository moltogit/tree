"""Domain error hierarchy with machine-readable codes."""

from typing import ClassVar


class DomainError(Exception):
    """Base class for all domain-level errors."""

    default_code: ClassVar[str] = "domain_error"
    code: str
    message: str

    def __init__(self, message: str, code: str | None = None) -> None:
        self.message = message
        self.code = code if code is not None else self.default_code
        super().__init__(message)


class ValidationError(DomainError):
    """Input violates a domain value or entity invariant."""

    default_code: ClassVar[str] = "validation_error"


class NotFoundError(DomainError):
    """Requested domain object does not exist."""

    default_code: ClassVar[str] = "not_found"


class AncestryCycleError(DomainError):
    """A parent-child relation would introduce an ancestry cycle."""

    default_code: ClassVar[str] = "ancestry_cycle"


class SelfRelationshipError(DomainError):
    """A person cannot be related to themself as parent/child."""

    default_code: ClassVar[str] = "self_relationship"


class ChronologicalInconsistencyError(DomainError):
    """Dates violate genealogical chronological coherence."""

    default_code: ClassVar[str] = "chronological_inconsistency"


class ConflictError(DomainError):
    """Operation conflicts with existing state (e.g. stale undo token)."""

    default_code: ClassVar[str] = "conflict"


class TreeMismatchError(DomainError):
    """Entities referenced by an operation belong to different trees."""

    default_code: ClassVar[str] = "tree_mismatch"


class ForbiddenError(DomainError):
    """The authenticated/authorized actor lacks permission for the action."""

    default_code: ClassVar[str] = "forbidden"


class ShareExpiredError(DomainError):
    """The share link exists but its expiration timestamp has passed."""

    default_code: ClassVar[str] = "share_expired"


class ShareRevokedError(DomainError):
    """The share link exists but has been explicitly revoked."""

    default_code: ClassVar[str] = "share_revoked"
