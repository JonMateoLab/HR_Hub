"""Consulta v2: code-orchestrated pipeline (Planner -> Data -> Analyzer -> Visualizer -> Writer -> Verifier).

Public surface: ``answer_v2`` (same signature and AskResult as v1 ``answer``). Lazy import so that importing
the package does not pull the engine.

TRACE: REQ FR-11, FR-13 (TDS §7); ADR-0025
"""

__all__ = ["answer_v2"]


def __getattr__(name: str):
    if name in __all__:
        from app.agents.consulta.v2 import pipeline

        return getattr(pipeline, name)
    raise AttributeError(name)
