"""Agente Consulta (FR-11, FR-13): Q&A en lenguaje natural sobre el motor determinista.

Public surface: ``answer()`` and ``AskResult`` (lazy import: the MCP server must not import the agent).
The MCP server (``server.py``) exposes read-only engine tools; ``semantic.py`` + config/semantic_layer.yaml
are the single source of truth for vocabulary and validation.

TRACE: REQ FR-11, FR-13 (TDS §7); ADR-0006, ADR-0007
"""

__all__ = ["PROMPT_VERSION", "AskResult", "answer"]


def __getattr__(name: str):
    if name in __all__:
        from app.agents.consulta import agent

        return getattr(agent, name)
    raise AttributeError(name)
