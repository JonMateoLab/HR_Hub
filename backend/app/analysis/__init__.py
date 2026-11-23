"""Deterministic analysis shared by Consulta v2, Diagnóstico and the future close commentary (ADR-0025).

Contracts (`contracts.py`) -> Analyzer (`analyzer.py`) -> Visualizer policy (`visual_policy.py`).
No LLM and no I/O here: data comes in through the `DataAccess` protocol (`data_access.py`).

TRACE: REQ FR-11, FR-13 (TDS §7); ADR-0006, ADR-0018, ADR-0025
"""
