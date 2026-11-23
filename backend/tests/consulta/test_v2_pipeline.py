"""Consulta v2 pipeline with a mocked `claude` CLI: contracts per step, deterministic paths, repair loops,
verification, flags, audit log, version switch.

TRACE: REQ FR-11, FR-13 (TDS §7, §12); NFR-06, NFR-07; ADR-0006, ADR-0025
"""

from __future__ import annotations

import json
import re
import subprocess
from types import SimpleNamespace

import pytest

from app.agents.consulta.tools import ConsultaTools
from app.agents.consulta.v2 import llm as L
from app.agents.consulta.v2.adapter import EngineDataAccess
from app.agents.consulta.v2.pipeline import NO_UNDERSTAND, OUT_OF_SCOPE, answer_v2
from app.analysis.contracts import AggregateRequest

SMALL = "Pequeñas cuentas (sin cliente)"


def plan_json(**kw):
    base = {
        "intent": "valor", "metrics": ["Revenue"], "perimeter": {"lens": None, "filters": {}},
        "group_by": None, "n": None, "period": None, "follow_up_of": None, "topic": None, "order": None,
    }  # fmt: skip
    return json.dumps({**base, **kw})


def writer_ok(user: str) -> str:
    """A well-behaved writer: quotes the first fact verbatim and places every component."""
    first = re.search(r"^F1 \| .*? \| (.+)$", user, re.M)
    ids = re.findall(r"^((?:ch|kp|tb|al)_\w+) \|", user, re.M)
    fences = "".join(f'\n\n```ui\n{{"id": "{i}"}}\n```' for i in ids)
    return f"Resultado: **{first.group(1)}**.{fences}" if first else "Sin cifras."


class FakeCli:
    def __init__(self, planner, writer=writer_ok):
        self.planner = list(planner) if isinstance(planner, list | tuple) else [planner]
        self.writer = list(writer) if isinstance(writer, list | tuple) else [writer]
        self.calls: list[dict] = []

    def __call__(self, cmd, **kw):
        sysp = cmd[cmd.index("--system-prompt") + 1]
        is_planner = "**Planner**" in sysp
        queue = self.planner if is_planner else self.writer
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        self.calls.append({"cmd": cmd, "kw": kw, "planner": is_planner, "user": kw["input"]})
        text = item(kw["input"]) if callable(item) else item
        out = json.dumps({"result": text, "is_error": False, "total_cost_usd": 0.01})
        return SimpleNamespace(stdout=out, stderr="", returncode=0)


@pytest.fixture()
def data(synthetic_state, tmp_path):
    from app.agents.consulta.session import SessionRecorder

    return EngineDataAccess(ConsultaTools(synthetic_state, SessionRecorder(log_path=tmp_path / "x.jsonl")))


def ask(q, cli, data, tmp_path, **kw):
    return answer_v2(
        q,
        run=cli,
        claude_bin="/bin/claude",
        data=data,
        work_dir=tmp_path,
        log_path=tmp_path / "log.jsonl",
        **kw,
    )


def test_valor_flow_one_planner_one_writer_kpi_component(data, tmp_path):
    cli = FakeCli(plan_json(metrics=["revenue", "Revenue B/(W) Plan"]))
    r = ask("¿Revenue?", cli, data, tmp_path)
    assert r.verified and r.error is None
    assert [c["type"] for c in r.components] == ["kpi"] and f'"{r.components[0]["id"]}"' in r.answer_md
    assert r.meta["llm_calls"] == 2 and r.meta["requests"] == 1 and r.meta["prompt_version"] == "v2"
    assert r.meta["plan"]["metrics"] == [
        "Revenue",
        "Revenue Plan",
        "Revenue B/(W) Plan",
    ]  # synonym resolved from the layer; a deviation always comes with its real + plan columns
    assert [t["tool"] for t in r.tool_calls] == [
        f"v2.{s}" for s in ("planner", "requester", "analyzer", "visualizer", "writer", "verifier")
    ]


def test_every_step_is_logged_with_hashes_and_ms(data, tmp_path):
    ask("¿Revenue?", FakeCli(plan_json()), data, tmp_path)
    rows = [json.loads(x) for x in (tmp_path / "log.jsonl").read_text().splitlines()]
    assert [r["step"] for r in rows] == [
        "planner",
        "requester",
        "analyzer",
        "visualizer",
        "writer",
        "verifier",
    ]
    for r in rows:
        assert (
            len(r["inputs_hash"]) == 16
            and len(r["outputs_hash"]) == 16
            and r["ms"] >= 0
            and r["version"] == "v2"
        )
    assert len({r["question_id"] for r in rows}) == 1


def test_cli_flags_no_tools_no_mcp_timeouts_and_budget(data, tmp_path):
    cli = FakeCli(plan_json())
    ask("¿Revenue?", cli, data, tmp_path)
    assert len(cli.calls) == 2
    for c in cli.calls:
        cmd = c["cmd"]
        assert cmd[:2] == ["/bin/claude", "-p"] and cmd[cmd.index("--tools") + 1] == ""
        assert "--strict-mcp-config" in cmd and "--mcp-config" not in cmd and "--allowedTools" not in cmd
        assert "--no-session-persistence" in cmd and "--max-budget-usd" in cmd
        assert cmd[cmd.index("--output-format") + 1] == "json"
    assert (
        cli.calls[0]["kw"]["timeout"] <= L.PLANNER_TIMEOUT_S
        and cli.calls[1]["kw"]["timeout"] <= L.WRITER_TIMEOUT_S
    )


def test_puente_builds_waterfall_with_start_end_and_small_accounts(data, tmp_path):
    cli = FakeCli(plan_json(intent="puente_desviacion", metrics=["Revenue"]))
    r = ask("Explica la desviación de Revenue", cli, data, tmp_path)
    assert r.verified, r.meta["reasons"]
    (wf,) = r.components
    assert wf["type"] == "chart" and wf["kind"] == "waterfall"
    pts = wf["series"][0]["points"]
    assert [p["role"] for p in pts][0] == "start" and pts[-1]["role"] == "end"
    assert pts[0]["label"] == "Plan" and pts[-1]["label"] == "Real" and pts[1]["label"] == SMALL
    assert abs(pts[0]["value"] + sum(p["value"] for p in pts[1:-1]) - pts[-1]["value"]) < 0.02
    writer_user = cli.calls[-1]["user"]
    assert "elegido porque: Puente de desviación" in writer_user and "pequeñas cuentas" in writer_user.lower()
    assert "<spp_data>" in writer_user  # untrusted labels fenced


def test_composicion_and_comparacion_components(data, tmp_path):
    r = ask(
        "composición",
        FakeCli(plan_json(intent="composicion", metrics=["Missing Revenues"], group_by=["Service Group"])),
        data,
        tmp_path,
    )
    assert r.verified is not None and r.error is None
    assert (
        r.components == [] or r.components[0]["kind"] == "stacked_bar"
    )  # 1 group in synthetic data: no chart
    r = ask(
        "cci", FakeCli(plan_json(intent="comparacion", metrics=["CCI%"], group_by=["Sub-CG"])), data, tmp_path
    )
    assert [c["kind"] for c in r.components] == ["bar"] and r.components[0]["unit"] == "ratio"


def test_unverified_figure_is_flagged_after_one_repair(data, tmp_path):
    bad = lambda _u: "Revenue **99.999,00 k$**"  # noqa: E731
    cli = FakeCli(plan_json(), writer=bad)
    r = ask("¿Revenue?", cli, data, tmp_path)
    # bank baseline 2026-10-28: after the repair the engine's own sentences are shown (verified like any answer); the
    # writer's invented figure is never shown and the reason stays in the meta
    assert "99.999,00" in r.meta["writer_rejected"][0] and "99.999,00" not in r.answer_md
    assert r.verified and r.meta["writer_fallback"] is True
    assert (
        r.meta["llm_calls"] == 3 and r.meta["writer_repaired"] is True
    )  # planner + writer + repaired writer
    assert "rechazada por el verificador" in cli.calls[-1]["user"]


def test_writer_repair_can_recover(data, tmp_path):
    cli = FakeCli(plan_json(), writer=[lambda _u: "Revenue **99.999,00 k$**", writer_ok])
    r = ask("¿Revenue?", cli, data, tmp_path)
    assert r.verified and r.meta["llm_calls"] == 3


def test_writer_cannot_add_a_chart(data, tmp_path):
    cli = FakeCli(plan_json(), writer=lambda u: writer_ok(u) + '\n\n```ui\n{"id": "ch_made_up"}\n```')
    r = ask("¿Revenue?", cli, data, tmp_path)
    assert "componente desconocido" in r.meta["writer_rejected"][0] and "ch_made_up" not in r.answer_md
    assert r.verified and r.meta["writer_fallback"] is True


def test_forgotten_component_is_appended_not_dropped(data, tmp_path):
    cli = FakeCli(
        plan_json(),
        writer=lambda u: "Revenue: **" + re.search(r"^F1 \| .*? \| (.+)$", u, re.M).group(1) + "**",
    )
    r = ask("¿Revenue?", cli, data, tmp_path)
    assert r.verified and len(r.components) == 1


def test_sin_fuente_is_deterministic_no_figures_one_llm_call(data, tmp_path):
    cli = FakeCli(plan_json(intent="sin_fuente", metrics=[], topic="pipeline"))
    r = ask("¿Cuál es el pipeline de Q4?", cli, data, tmp_path)
    assert r.verified and r.answer_md.startswith("Sin fuente") and r.components == []
    assert r.meta["llm_calls"] == 1 and r.meta["requests"] == 0


def test_other_period_overrides_the_planner(data, tmp_path):
    r = ask(
        "¿y el mes pasado?",
        FakeCli(plan_json(period="Aug FY27")),
        data,
        tmp_path,
        history=[("¿Revenue?", "Revenue **1 k$**")],
    )
    assert (
        r.verified
        and r.answer_md.startswith("Sin dato para ese periodo")
        and r.meta["plan"]["intent"] == "sin_fuente"
    )
    r = ask(
        "¿Revenue en octubre?", FakeCli(plan_json()), data, tmp_path
    )  # guard from the semantic layer, even if the LLM says valor
    assert r.meta["plan"]["intent"] == "sin_fuente" and r.meta["llm_calls"] == 1


def test_fuera_de_alcance_is_deterministic(data, tmp_path):
    r = ask("¿Qué tiempo hace?", FakeCli(plan_json(intent="fuera_de_alcance", metrics=[])), data, tmp_path)
    assert r.answer_md == OUT_OF_SCOPE and r.verified


def test_planner_repair_loop_once_then_no_entendi(data, tmp_path):
    cli = FakeCli([plan_json(metrics=["Inventada"]), plan_json()])
    r = ask("¿Revenue?", cli, data, tmp_path)
    assert r.verified and r.meta["planner"]["repaired"] is True and r.meta["llm_calls"] == 3
    assert "Métrica desconocida: 'Inventada'" in cli.calls[1]["user"]
    cli = FakeCli([plan_json(metrics=["Inventada"]), "esto no es json"])
    r = ask("¿Revenue?", cli, data, tmp_path)
    assert r.answer_md == NO_UNDERSTAND and r.meta["llm_calls"] == 2 and r.components == []


def test_unknown_dimension_value_goes_through_repair(data, tmp_path):
    cli = FakeCli(
        [
            plan_json(perimeter={"filters": {"Sub-CG": "NOEXISTE"}}),
            plan_json(perimeter={"filters": {"Sub-CG": "ls"}}),
        ]
    )
    r = ask("¿Revenue de LS?", cli, data, tmp_path)
    assert r.meta["plan"]["perimeter"]["filters"] == {"Sub-CG": "LS"}  # canonical casing


def test_puente_for_a_ratio_metric_is_rejected_by_the_plan_validator(data, tmp_path):
    cli = FakeCli(
        [
            plan_json(intent="puente_desviacion", metrics=["CCI%"]),
            plan_json(intent="comparacion", metrics=["CCI%"], group_by=["Sub-CG"]),
        ]
    )
    r = ask("¿por qué CCI%?", cli, data, tmp_path)
    assert (
        "solo admite Revenue, Sales o Contract CI" in cli.calls[1]["user"]
        and r.meta["plan"]["intent"] == "comparacion"
    )


def test_cli_missing_timeout_and_error_are_unavailable(data, tmp_path):
    def boom(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 1)

    r = ask("¿Revenue?", boom, data, tmp_path)

    def nocli(cmd, **kw):
        raise FileNotFoundError("claude")

    r = ask("¿Revenue?", nocli, data, tmp_path)
    assert r.error == "Consulta no disponible: el servicio de IA no está disponible"  # closed reason (M2)


def test_run_consulta_always_runs_v4_and_never_v2(monkeypatch):
    from app.agents.consulta import AskResult
    from app.consulta import runner

    def no_v2(*a, **k):
        raise AssertionError("the product path must not call v2")

    monkeypatch.setattr("app.agents.consulta.v2.answer_v2", no_v2, raising=False)
    monkeypatch.setattr(
        "app.agents.consulta.v4.pipeline.answer_v3", lambda q, c, h: AskResult(answer_md="x", verified=True)
    )
    for env in (None, "garbage", "v1", "v2"):  # the old switch is gone: no env value changes the engine
        if env is None:
            monkeypatch.delenv("SPP_CONSULTA_VERSION", raising=False)
        else:
            monkeypatch.setenv("SPP_CONSULTA_VERSION", env)
        r = runner.run_consulta("q", {}, [])
        assert r.answer_md == "x" and r.engine == "v3" and r.meta["v4"]["core"] == "v3"


def test_the_v2_donor_path_is_still_callable(monkeypatch):
    from app.agents.consulta import AskResult
    from app.consulta import runner

    monkeypatch.setattr(
        "app.agents.consulta.v2.answer_v2", lambda q, c=None, h=None: AskResult(answer_md="x", verified=True)
    )
    assert runner._run_v1_v2("q", {}, [], "v2").answer_md == "x"


def test_adapter_matches_the_legacy_engine_path(data):
    """aggregate() via FinancialsRepository == ConsultaTools._sums path (v1 numbers)."""
    from app.agents.consulta import catalog as C

    t = data.tools
    req = AggregateRequest(
        metrics=["Revenue", "Revenue B/(W) Plan", "CCI%", "Missing Revenues"], group_by=["Sub-CG"]
    )
    res = data.aggregate(req)
    ms = [C.resolve_metric(m) for m in req.metrics]
    legacy = {
        lab[0]: {m.key: t._metric_value(m, s) for m in ms}
        for lab, s in t._sums(t._filtered(None), ["Sub-CG"])
    }
    new = {r.group["Sub-CG"]: r.values for r in res.rows}
    assert set(new) == set(legacy)
    for g, vals in legacy.items():
        for k, v in vals.items():
            assert (new[g][k] is None and v is None) or abs(new[g][k] - v) < 1e-6
    assert res.request_hash == req.hash() and res.units["CCI%"] == "ratio"


def test_system_prompts_explain_the_contract():
    from app.agents.consulta.v2.planner import planner_system_prompt
    from app.agents.consulta.v2.writer import writer_system_prompt

    w = writer_system_prompt()
    for must in (
        "Nunca calculas",
        "`display`",
        "waterfall",
        "se eligió",
        "no añades",
        "<spp_data>",
        "≤ 120 palabras",
        "Sin fuente",
        "pequeñas cuentas",
    ):
        assert must.lower() in w.lower(), must
    p = planner_system_prompt()
    assert (
        "{{VOCABULARIO}}" not in p
        and "Revenue B/(W) Plan" in p
        and "PORTUGAL" in p
        and "puente_desviacion" in p
    )
    # "short prompt": 2600 until round 4 added Missing CCI; 2700 since the v4 merge added article-less «frente a plan»
    # cues to the shared catalog (2026-11-03). v2 is frozen donor/reference code: the product runs v4 only.
    # 2700 -> 2800 (2026-11-05): the hold-out fix round grew the shared catalog (vs-plan / LFY cues, bridge words);
    # v2 is frozen donor code, the product runs v4 only.
    assert len(p.split()) < 2800


def test_llm_wrapper_error_paths(tmp_path):
    def bad_json(cmd, **kw):
        return SimpleNamespace(stdout="nope", stderr="boom", returncode=1)

    with pytest.raises(L.LlmUnavailable):
        L.call_llm(
            "/bin/claude", "s", "u", model="m", budget_usd="0.1", timeout=5, cwd=tmp_path, run=bad_json
        )


def test_lens_outside_alertas_goes_through_repair(data, tmp_path):
    """A named perimeter must be translated to filters: a bare lens would silently answer for the whole portfolio."""
    cli = FakeCli(
        [
            plan_json(perimeter={"lens": "top-clients", "filters": {}}),
            plan_json(perimeter={"lens": None, "filters": {"Sub-CG": "LS"}}),
        ]
    )
    r = ask(
        "¿Revenue de LS?", cli, data, tmp_path
    )  # the filter must be explained by the question (provenance, P3)
    assert "solo vale para alertas" in cli.calls[1]["user"]
    assert r.meta["plan"]["perimeter"]["filters"] == {"Sub-CG": "LS"}


def test_calidad_uses_the_requested_dimension_and_counts_rows(data, tmp_path):
    from app.analysis.analyzer import analyze
    from app.analysis.contracts import Plan
    from app.analysis.requester import gather

    g = gather(Plan(intent="calidad", group_by=["Sub-CG"]), data)
    g.side["data_quality"] = {
        "unmapped": [
            {"dimension": "Industry", "rows_with_0": 239, "sales_plan": {"value": 1.0, "display": "1,00 k$"}},
            {
                "dimension": "Sub-CG",
                "rows_with_0": 1296,
                "sales_plan": {"value": 30070.65, "display": "30.070,65 k$"},
            },
        ]
    }
    (f,) = analyze(g)
    assert (
        "Sub-CG: 1.296 filas" in f.text_hint
        and "Industry" not in f.text_hint
        and "30.070,65 k$" in f.text_hint
    )


def test_planner_vocabulary_lists_measured_values_of_mid_cardinality_dimensions(data):
    from app.agents.consulta.v2.planner import planner_system_prompt

    p = planner_system_prompt(data)
    assert "MM-Cluster" in p and "MM-LS" in p  # synthetic MM-Cluster values come from the loaded data
