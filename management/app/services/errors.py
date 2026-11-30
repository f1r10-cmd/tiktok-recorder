"""Domain-level exceptions mapped to HTTP status codes by the API layer."""

from __future__ import annotations


class DomainError(Exception):
    """Base class for expected domain failures."""

    status_code = 400


class NotFoundError(DomainError):
    status_code = 404


class DuplicateError(DomainError):
    status_code = 409


class ConflictError(DomainError):
    status_code = 409


class ValidationError(DomainError):
    status_code = 422


class RecorderUnavailableError(DomainError):
    status_code = 503
