"""QPL: schema, catalog view, validation rules (QV-01…QV-30), canonical form and `plan_hash`."""

from app.agents.consulta.v4.qpl.canonical import canonical, canonical_json, plan_hash
from app.agents.consulta.v4.qpl.catalog import Catalog, load_catalog
from app.agents.consulta.v4.qpl.schema import (
    QPL_VERSION,
    TURN_PLAN,
    BoundQuery,
    Patch,
    Plan,
    Query,
    Refusal,
    Step,
    TurnPlan,
    parse_turn_plan,
    turnplan_json_schema,
)
from app.agents.consulta.v4.qpl.units import NumberInfo, UnitError, to_engine
from app.agents.consulta.v4.qpl.validate import (
    MentionInfo,
    QplError,
    QVError,
    ResultInfo,
    ValidationContext,
    perimeter_terms,
    validate,
)

__all__ = [
    "QPL_VERSION", "TURN_PLAN", "BoundQuery", "Catalog", "MentionInfo", "NumberInfo", "Patch", "Plan", "QVError",
    "QplError", "Query", "Refusal", "ResultInfo", "Step", "TurnPlan", "UnitError", "ValidationContext", "canonical",
    "canonical_json", "load_catalog", "parse_turn_plan", "perimeter_terms", "plan_hash", "to_engine",
    "turnplan_json_schema", "validate",
]  # fmt: skip
