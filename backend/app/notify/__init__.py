"""Alert emails (ADR-0029). DESIGN ONLY: no endpoint, hook or scheduler calls this package until the Azure migration.

`AlertMailer(notifier).send(AlertEmail(...))`: allow-list -> mode -> Jinja2 template -> `Notifier` (LocalFileProvider
in tests; AcsEmailProvider stub on Azure).

TRACE: REQ FR-15; ADR-0029
"""
