"""Lens fixtures: reuse the API ones (SYNTHETIC invented Book1 / real load via ../sources)."""

from tests.api.conftest import (  # noqa: F401
    _no_real_claude,
    real_client,
    synthetic_book1_rows,
    synthetic_client,
    synthetic_state,
)
