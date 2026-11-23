"""Compiler of Consulta v3 (design 18 §5.1-§5.2): BoundQuery -> ExecPlan, perimeter algebra, measure resolution."""

from app.agents.consulta.v4.compile.compiler import (
    CompiledStep,
    CompileError,
    ExecPlan,
    RequestSpec,
    compile_query,
    compile_step,
)
from app.agents.consulta.v4.compile.measures import ResolvedMeasure, resolve_measure
from app.agents.consulta.v4.compile.perimeter import DimCond, Term, normal_form

__all__ = [
    "CompileError", "CompiledStep", "DimCond", "ExecPlan", "RequestSpec", "ResolvedMeasure", "Term",
    "compile_query", "compile_step", "normal_form", "resolve_measure",
]  # fmt: skip
