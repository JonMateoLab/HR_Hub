"""Errors of the compile and execute layers.

They carry the same `code / message / hint` triple as `QVError` (qpl/validate.py) so a pipeline can route either of
them into the one repair-or-clarify path (design §5.1: a `SemanticError` of the compiler becomes a `QplError`).
"""

from __future__ import annotations

from app.agents.consulta.v4.qpl.validate import QVError


class CompileError(ValueError):
    """The plan cannot become requests: unknown measure combination, too many terms, unsupported shape.

    `code` is a QV code when a validation rule would have caught it (QV-02, QV-07, QV-08, QV-10, QV-25...), or
    `CP-*` for a compiler-only limit (CP-01 not built yet, CP-02 reference cannot be resolved).
    """

    def __init__(self, code: str, message: str, hint: str = "", path: str = ""):
        super().__init__(f"{code}: {message}")
        self.code, self.message, self.hint, self.path = code, message, hint, path

    def as_qv(self) -> QVError:
        return QVError(self.code, self.path, self.message, self.hint)


class ExecError(RuntimeError):
    """A request failed or a reference cannot be read at run time (never turned into a figure)."""

    def __init__(self, code: str, message: str, hint: str = ""):
        super().__init__(f"{code}: {message}")
        self.code, self.message, self.hint = code, message, hint
