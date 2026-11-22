"""Errors with stable codes: the UI localizes them from `code` + `params` (message is an English fallback)."""
from __future__ import annotations


class WorkerError(RuntimeError):
    kind = "error"

    def __init__(self, code: str, message: str, **params) -> None:
        super().__init__(message)
        self.code = code
        self.params = {k: "" if v is None else str(v) for k, v in params.items()}


class SetupError(WorkerError):
    """Something is not installed / not downloaded (actionable setup problem)."""
    kind = "setup"
