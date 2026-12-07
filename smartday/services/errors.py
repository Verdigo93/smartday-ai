"""Domain errors. ``key`` is a localisation key shown to the user."""

from __future__ import annotations

from typing import Any


class DomainError(Exception):
    key = "err.generic"

    def __init__(self, key: str | None = None, **params: Any) -> None:
        super().__init__(key or self.key)
        if key:
            self.key = key
        self.params = params


class NotFound(DomainError):
    key = "err.not_found"


class Forbidden(DomainError):
    key = "err.forbidden"


class LimitExceeded(DomainError):
    key = "err.limit"


class InvalidInput(DomainError):
    key = "err.invalid"
