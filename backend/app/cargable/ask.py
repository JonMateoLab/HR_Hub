"""Consulta of the chargeability monitor: a question in Spanish -> an answer built ONLY from ``views`` / ``alerts``.

Deterministic and stateless: no LLM, nothing is computed here. The question is mapped to one of a few intents by keywords,
the matching view is read and its figures are formatted. What it cannot map it says so and offers questions it can answer.
The answer has the shape the portal's Consulta page renders (``answer_md``, ``components``, ``next_steps``...).

TRACE: spec §5-6 (views and alerts are the single source of every figure)
"""

from __future__ import annotations

import re
from typing import Any

from app.cargable import alerts as alerts_mod
from app.cargable import explain, followup, understand, views
from app.cargable.fmt import kusd as _kusd
from app.cargable.fmt import num as _num
from app.cargable.fmt import pct as _pct
from app.cargable.fmt import pp as _pp
from app.cargable.kit import CATEGORY_NAMES
from app.cargable.kit import fact as _fact
from app.cargable.kit import norm as _norm
from app.cargable.kit import result as _result
from app.cargable.kit import table as _table
from app.cargable.repo import StoredLoad
from app.cargable.understand import Plan, Scope

SUGGESTIONS = [
    "¿Cómo vamos?",
    "¿Qué servicios van peor frente al objetivo?",
    "¿Qué alertas hay y qué las explica?",
    "¿Cómo ha evolucionado la chargeability por corte?",
]


def _kpi(cid: str, label: str, row: dict[str, Any]) -> dict[str, Any]:
    notes = []
    if row.get("goal") is not None:
        notes.append(
            f"Objetivo {_pct(row['goal'])} ({'oficial' if row.get('goal_source') == 'official' else 'dinámico'}); diferencia {_pp(row.get('var_pp'))}"
        )
    if row.get("mon_var_kusd") is not None:
        notes.append(f"Impacto monetizado {_kusd(row['mon_var_kusd'])}")
    if row.get("var_prev_pp") is not None:
        notes.append(
            f"Frente al periodo anterior {_pp(row['var_prev_pp'])}"
            + (" (estimado)" if row.get("prev_is_estimate") else "")
        )
    return {
        "id": cid,
        "type": "kpi",
        "label": label,
        "value": _fact(row.get("chg"), "%", _pct(row.get("chg"))),
        "notes": notes,
    }


def _all_rows(load: StoredLoad, period: str) -> list[tuple[str, dict[str, Any]]]:
    """Every named node we can quote in one line: services, levels, countries, mgmt levels, job families, industries."""
    pairs: list[tuple[str, dict[str, Any]]] = []
    for r in views.by_service(load, period)["rows"]:
        pairs.append(("servicio", r))
    for r in views.by_level(load, period)["rows"]:
        pairs.append(("nivel", r))
    for dim, name in (
        ("country", "país"),
        ("mgmt_level", "management level"),
        ("job_family", "job family"),
        ("industry", "industria"),
    ):
        for r in views.by_dimension(load, period, dim)["rows"]:
            pairs.append((name, r))
    return pairs


# What a question can ask the hours of: the five non-chargeable categories and the chargeable hours. col is the fact column.
HOURS_MEASURES = [
    (r"\bm&o\b", "mo_hrs", "M&O"),
    (r"\bmd&i\b", "mdi_hrs", "MD&I"),
    (r"\bs&u\b", "susp_hrs", "S&U"),
    (r"\bpd&r\b", "pdr_hrs", "PD&R"),
    (r"\bbd\b", "bd_hrs", "BD"),
    (r"horas cargables|horas chg|chg hrs", "chg_hrs", "cargables"),
]
EVOLUTION_WORDS = r"evolu|tendencia|historic|cortes|corte a corte|mejora|empeora|sube|baja|como han|han cambiado|cambia|variad|a lo largo"


def _hours_evolution(loads: list[StoredLoad], period: str, col: str, name: str) -> dict[str, Any]:
    """Per cut: the hours of one category (summed over Iberia), the standard available hours (SAH) and the share of the SAH."""
    rows, prev = [], None
    for ld in sorted(loads, key=lambda x: x.manifest["as_of"][0]):
        d = ld.fact[ld.fact["period_type"] == period]
        hours, sah = float(d[col].fillna(0).sum()), float(d["std_hrs"].fillna(0).sum())
        share = hours / sah if sah > 0 else None
        delta = None if prev is None or share is None else (share - prev) * 100
        rows.append({"as_of": ld.manifest["as_of"][0], "hours": hours, "sah": sah, "share": share, "delta_pp": delta})
        prev = share
    return {"rows": rows}


def _worst_first(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rows from the furthest below target to the furthest above it. A row with no target has no deviation to rank:
    it goes LAST (never in the middle as if it were on target)."""
    return sorted(rows, key=lambda r: (r["var_pp_exact"] is None, r["var_pp_exact"] or 0))


def _worst_sentence(by: str, rows: list[dict[str, Any]]) -> str:
    """The headline of a breakdown already sorted by ``_worst_first``."""
    ranked = [r for r in rows if r["var_pp_exact"] is not None]
    if not ranked:
        return f"Por **{by}** ningún nodo tiene objetivo con el que comparar."
    worst = ranked[0]
    tail = " La tabla va de peor a mejor" + ("; los que no tienen objetivo van al final." if len(ranked) < len(rows) else ".")
    return f"Por **{by}**, el que más se aleja de su objetivo es **{worst['label']}** ({_pp(worst['var_pp'])}, impacto {_kusd(worst['mon_var_kusd'])})." + tail


def _with_scope(res: dict[str, Any], scope: Scope | None, dim: str | None = None) -> dict[str, Any]:
    """Deja en la respuesta el ámbito que de verdad se ha usado, para que el portal lo devuelva en la siguiente pregunta.

    Es lo que mantiene la Consulta SIN ESTADO y con hilo a la vez: el servidor no recuerda nada; el contexto va y viene.
    """
    res["context_used"] = {**scope.as_dict(), "dim": dim} if scope is not None else None
    return res


def _note_inherited(res: dict[str, Any], base: Scope | None, inherited: list[str], source: str) -> None:
    """Decir qué se ha heredado. Heredar en silencio sería el mismo error que responder otra cosa en silencio."""
    if not (base and inherited):
        return
    note = followup.describe(base, inherited)
    if not note:
        return
    res["understood"] = res["understood"].rstrip(".") + f", heredando de {source}: {note}."
    res["assumptions"] = [*res.get("assumptions", []), f"Hereda {note} de {source}. Si no era eso, hazme la pregunta completa."]


def _lost_context(question: str, base_present: bool) -> dict[str, Any]:
    """La negativa explícita: esto continúa algo que no tengo. Nunca se responde otra cosa en su lugar.

    Antes, «solo España» caía en las reglas por palabras clave y devolvía el ranking de países de TODA Iberia sin
    avisar. Decir «no tengo el contexto» es la respuesta correcta; equivocarse con aplomo, no.
    """
    what = followup.unsupported_reason(question)
    asked = question.strip().rstrip("?¿ ").strip()
    if what and base_present:
        md = (
            f"«{asked}» continúa la pregunta anterior, pero me pide **{what}**, que todavía no sé hacer. "
            "Puedo volver a calcular el mismo dato con otro recorte o para otro periodo: dime cuál."
        )
        understood = f"una continuación que pide {what}, algo que aún no sé hacer"
    elif what:
        md = (
            f"«{asked}» me pide **{what}**, que todavía no sé hacer, y además se apoya en una pregunta anterior que no "
            "tengo. Hazme la pregunta completa y te doy la cifra."
        )
        understood = f"una continuación sin contexto que además pide {what}"
    else:
        md = (
            f"«{asked}» parece continuar una pregunta anterior, pero **respondo cada pregunta por separado y no tengo "
            "ese contexto**, así que no sé sobre qué aplicarlo. Prefiero decírtelo a contestarte otra cosa.\n\n"
            "Dímelo completo —por ejemplo, «el cargable de Digital Core en España»— o pregunta desde **Foco**, donde "
            "la Consulta hereda los filtros que tengas en pantalla."
        )
        understood = "una continuación de una pregunta anterior, cuyo contexto no tengo"
    return _result(
        md=md,
        understood=understood,
        components=[],
        tools=[],
        steps=["¿Cómo va el cargable de Digital Core?", "¿Qué servicios van peor frente al objetivo?", "¿Cómo vamos?"],
        outcome="clarify",
    )


def _follow_up(
    question: str,
    load: StoredLoad,
    period: str,
    ptxt: str,
    repo: Any | None,
    base: Scope | None,
    base_present: bool,
    base_dim: str | None,
    source: str,
) -> dict[str, Any] | None:
    """Resuelve una repregunta sobre el contexto heredado, o devuelve ``None`` si se puede responder por sí sola."""
    reading = followup.read(question, load)
    intent, dim = followup.wants(question)

    if followup.unsupported_reason(question):
        return _lost_context(question, base_present)
    if reading.clarify:  # un nombre ambiguo dentro de una repregunta: se pregunta, no se adivina
        return explain.run(Plan(intent, Scope(), dim, False, reading.clarify, reading.ambiguous), load, period, ptxt, repo)
    if not base_present:
        # Sin contexto hay que distinguir dos cosas muy distintas:
        #   «solo España» ESTRECHA algo anterior: sin saber qué era, la pregunta no significa nada -> negarse.
        #   «y por país» solo AÑADE un corte: lo pedido está completo y el perímetro implícito es Iberia, que la
        #   respuesta nombra -> se responde por el camino normal.
        if followup.needs_context(question):
            return _lost_context(question, False)
        if intent or dim or reading.scope is not None:
            return None
        return _lost_context(question, False)

    scope, inherited = followup.inherit(reading.scope, base or Scope())
    res = explain.run(Plan(intent, scope, dim or base_dim, False), load, period, ptxt, repo)
    _note_inherited(res, base, inherited, source)
    return _with_scope(res, scope, dim or base_dim)


def answer(
    question: str,
    load: StoredLoad,
    period: str,
    repo: Any | None = None,
    context: dict[str, Any] | None = None,
    previous: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Una pregunta -> una respuesta.

    Sigue siendo **sin estado**: el contexto no se guarda en el servidor, viaja en la petición. ``context`` es el
    perímetro que el usuario tiene en pantalla (los filtros de Foco) y ``previous`` es el ámbito que usó la respuesta
    anterior (la API lo devuelve en ``context_used``). El hilo manda sobre la pantalla. Sin ninguno de los dos, una
    repregunta se rechaza diciendo por qué, en vez de contestar otra cosa.
    """
    res = _dispatch(question, load, period, repo, context, previous)
    # una respuesta con cifras SIEMPRE deja ámbito, aunque sea toda Iberia: así la siguiente repregunta sabe de qué
    # cuelga. Una negativa o una aclaración no inventan contexto que no tenían.
    if res.get("context_used") is None and res.get("outcome") == "verified":
        res["context_used"] = {**Scope().as_dict(), "dim": None}
    return res


def _dispatch(
    question: str,
    load: StoredLoad,
    period: str,
    repo: Any | None = None,
    context: dict[str, Any] | None = None,
    previous: dict[str, Any] | None = None,
) -> dict[str, Any]:
    q = _norm(question)
    if re.search(r"\bqtd\b|trimestre", q):
        period = "QTD"
    elif re.search(r"\bptd\b|periodo en curso|mes en curso", q):
        period = "PTD"
    ptxt = "trimestre (QTD)" if period == "QTD" else "periodo en curso (PTD)"
    scope = f"Iberia · corte del {(load.manifest.get('as_of') or ['?'])[0]} · {ptxt}"
    follow = [
        "¿Qué alertas hay y qué las explica?",
        "¿Y por país?",
        "¿Cómo ha evolucionado la chargeability por corte?",
    ]

    # 0) a hidden unit: no figures about it, only that it is not shown (and the alert, when it has people it must not have)
    for unit in sorted(views.hidden_units()):
        if _norm(unit) in q:
            md = f"No se muestran datos de **{unit}**."
            if unit in views.no_people_units():
                leaves = load.fact[(load.fact["period_type"] == period) & (load.fact["l3"] == unit)]
                if float(leaves["fte"].fillna(0).clip(lower=0).sum()) > 0:
                    md += " Hay una alerta de calidad activa sobre esa unidad: revísala en Alertas, pestaña «Calidad de datos»."
            return _result(
                md=md,
                understood=f"{unit} no se muestra",
                components=[],
                tools=[],
                steps=["¿Qué alertas hay y qué las explica?", "¿Cómo vamos?"],
                outcome="clarify",
            )

    # 0a) a FOLLOW-UP («solo España», «y por país», «ahora ordénalo»): it is resolved against the inherited context, or
    #     refused by name. It must run BEFORE the keyword rules, which would otherwise answer about something else.
    base_raw = previous if previous is not None else context
    base_present = base_raw is not None
    base = understand.Scope.from_dict(base_raw)
    base_dim = (base_raw or {}).get("dim") or None
    source = "la pregunta anterior" if previous is not None else "los filtros de la pantalla"
    if followup.is_followup(question):
        res = _follow_up(question, load, period, ptxt, repo, base, base_present, base_dim, source)
        if res is not None:
            # al rechazar o al pedir aclaración, el hilo NO se pierde: se devuelve el contexto que había
            if res.get("context_used") is None and base_present:
                _with_scope(res, base or Scope(), base_dim)
            return res

    # 0b) a structured question about a named slice (problems, why, where it rose, a cut by one dimension): read as pieces
    plan = understand.parse(question, load)
    if plan is not None:
        # a complete question asked from a filtered screen keeps the filters it does not name itself, and SAYS which
        inherited: list[str] = []
        if base is not None and not plan.clarify:
            plan.scope, inherited = followup.inherit(plan.scope, base)
        res = explain.run(plan, load, period, ptxt, repo)
        _note_inherited(res, base, inherited, source)
        return _with_scope(res, plan.scope, plan.dim)

    # 0c) the question asks something («¿dónde tengo los problemas?», «¿y por nivel?») but names no slice: if the screen
    #     has a perimeter, that IS the slice. This is what makes asking from Foco work without repeating the filters.
    if base is not None:
        intent, dim = followup.wants(question)
        if intent or dim:
            res = explain.run(Plan(intent, base, dim or base_dim, False), load, period, ptxt, repo)
            _note_inherited(res, base, [f for f in Scope.FIELDS if getattr(base, f)], source)
            return _with_scope(res, base, dim or base_dim)

    # 1) a named node ("Digital Core", "Manager", "Portugal") -> its figures
    hits = [
        (kind, r)
        for kind, r in _all_rows(load, period)
        if len(r["label"]) > 3 and _norm(r["label"]) in q and not r["label"].startswith("(")
    ]
    hits.sort(key=lambda kr: -len(kr[1]["label"]))
    if hits and not re.search(r"alerta|evolu|tendencia", q):
        kind, r = hits[0]
        tools = [{"tool": "cargable.views", "args": {"period": period, "node": r["label"]}}]
        md = (
            f"**{r['label']}** ({kind}) tiene una chargeability del **{_pct(r['chg'])}** frente a un objetivo del {_pct(r['goal'])} "
            f"({_pp(r['var_pp'])}); impacto monetizado {_kusd(r['mon_var_kusd'])} con {_num(r['fte'], 0)} FTE."
        )
        return _result(
            md=md,
            understood=f"chargeability de {r['label']} · {scope}",
            components=[_kpi("k1", r["label"], r)],
            tools=tools,
            steps=follow,
        )

    # 2) alerts and causes
    if re.search(r"alerta|explica|por que|causa|riesgo|preocup|excepci", q):
        alerts = alerts_mod.evaluate_for(repo, load, period) if repo else alerts_mod.evaluate(load, period)
        items = alerts["alerts"]
        n_a = sum(1 for a in items if a["severity"] == "ALERTA")
        lines = [
            f"Hay **{len(items)}** alertas de negocio ({n_a} ALERTA, {len(items) - n_a} REVISAR). Las más importantes:"
        ]
        for a in items[:5]:
            lines.append(
                f"- **{a['severity']}** · {a['label']}: {_pct(a['chg'])} frente a {_pct(a['goal'])} ({_pp(a['var_pp'])}); impacto {_kusd(a['mon_var_kusd'])}."
            )
        rows = [
            {
                "label": a["label"],
                "chg": a["chg"],
                "goal": a["goal"],
                "var_pp": a["var_pp"],
                "fte": a["fte"],
                "mon_var_kusd": a["mon_var_kusd"],
            }
            for a in items
        ]
        comps = [_table("t1", "Alertas de negocio", rows, limit=10)] if rows else []
        md = "\n".join(lines) if items else "No hay alertas de negocio en este corte."
        return _result(
            md=md,
            understood=f"alertas y sus causas · {scope}",
            components=comps,
            tools=[{"tool": "cargable.alerts", "args": {"period": period}}],
            steps=[
                "¿Qué servicios van peor frente al objetivo?",
                "¿Cómo ha evolucionado la chargeability por corte?",
            ],
        )

    # 2b) evolution of HOURS (one category, or the chargeable hours): the sum per cut and its share of the SAH
    measure = next(((col, name) for pat, col, name in HOURS_MEASURES if re.search(pat, q)), None)
    if measure and re.search(EVOLUTION_WORDS, q):
        col, name = measure
        ev = _hours_evolution(repo.get_all() if repo else [load], period, col, name)["rows"]
        label = f"Horas {name}"
        comp = {
            "id": "t1",
            "type": "table",
            "title": f"Horas {name} por corte ({period})",
            "columns": [label, "SAH", "% de las SAH", "vs corte anterior"],
            "rows": [
                {
                    "label": r["as_of"],
                    "values": {
                        label: _fact(r["hours"], "h", _num(r["hours"], 0)),
                        "SAH": _fact(r["sah"], "h", _num(r["sah"], 0)),
                        "% de las SAH": _fact(r["share"], "%", _pct(r["share"])),
                        "vs corte anterior": _fact(r["delta_pp"], "pp", _pp(r["delta_pp"]) if r["delta_pp"] is not None else "—"),
                    },
                }
                for r in ev
            ],
            "rows_total": len(ev),
        }
        a, b = ev[0], ev[-1]
        what = "cargables" if col == "chg_hrs" else name
        md = (
            f"Las horas {what} ({period}) pasan de **{_num(a['hours'], 0)} h** ({_pct(a['share'])} de las SAH) el {a['as_of']} "
            f"a **{_num(b['hours'], 0)} h** ({_pct(b['share'])}) el {b['as_of']}, en {len(ev)} cortes. "
            f"SAH son las horas disponibles estándar; "
            + ("en PTD cada corte cuenta solo las horas del periodo en curso." if period == "PTD" else "en QTD cada corte acumula el trimestre.")
        )
        other = "QTD" if period == "PTD" else "PTD"
        return _result(
            md=md,
            understood=f"evolución de las horas {what} (suma por corte y % de las SAH) · {ptxt}",
            components=[comp],
            tools=[{"tool": "cargable.facts.hours", "args": {"measure": col, "period": period}}],
            steps=[f"¿Cómo ha evolucionado las horas de {name} en {other}?", "¿Cómo ha evolucionado la chargeability por corte?", "¿Cómo vamos?"],
        )

    # 3) evolution by cut
    if re.search(r"evolu|tendencia|historic|cortes|corte a corte|mejora|empeora|sube|baja", q):
        ev = views.evolution(repo.get_all() if repo else [load], period)
        pts = ev["points"]
        rows = [
            {
                "label": p["as_of"],
                "chg": p["chg"],
                "goal": p["goal"],
                "var_pp": p["var_pp"],
                "fte": p["fte"],
                "mon_var_kusd": p["mon_var_kusd"],
            }
            for p in pts
        ]
        first, last = pts[0], pts[-1]
        md = (
            f"La chargeability pasa del **{_pct(first['chg'])}** ({first['as_of']}) al **{_pct(last['chg'])}** ({last['as_of']}), "
            f"{_pp((last['chg'] - first['chg']) * 100)} en {len(pts)} cortes; el objetivo del último corte es {_pct(last['goal'])}."
        )
        return _result(
            md=md,
            understood=f"evolución por corte · {ptxt}",
            components=[_table("t1", "Evolución por corte", rows, limit=20)],
            tools=[{"tool": "cargable.evolution", "args": {"period": period}}],
            steps=["¿Qué alertas hay y qué las explica?", "¿Cómo vamos?"],
        )

    # 4) a breakdown
    dims = [
        (r"pais|country|espana|portugal", "country", "país"),
        (r"management|gestion|mgmt", "mgmt_level", "management level"),
        (r"job family|familia|perfil", "job_family", "job family"),
        (r"industria|sector|industry", "industry", "industria"),
    ]
    for pat, dim, name in dims:
        if re.search(pat, q):
            v = views.by_dimension(load, period, dim)
            rows = _worst_first(v["rows"])
            md = _worst_sentence(name, rows)
            return _result(
                md=md,
                understood=f"chargeability por {name} · {scope}",
                components=[_table("t1", f"Por {name}", rows, v["node"])],
                tools=[{"tool": "cargable.views.dimension", "args": {"dim": dim, "period": period}}],
                steps=follow,
            )
    if re.search(r"servicio|service|oferta|unidad|peor|mejor|ranking", q):
        v = views.by_service(load, period)
        rows = _worst_first(v["rows"])
        md = _worst_sentence("servicio", rows)
        return _result(
            md=md,
            understood=f"chargeability por servicio · {scope}",
            components=[_table("t1", "Por servicio", rows)],
            tools=[{"tool": "cargable.views.service", "args": {"period": period}}],
            steps=["¿Y por país?", "¿Qué alertas hay y qué las explica?"],
        )
    if re.search(r"nivel|level|analyst|consultant|manager|senior", q):
        v = views.by_level(load, period)
        rows = _worst_first(v["rows"])
        md = _worst_sentence("nivel", rows)
        return _result(
            md=md,
            understood=f"chargeability por nivel · {scope}",
            components=[_table("t1", "Por nivel", rows)],
            tools=[{"tool": "cargable.views.level", "args": {"period": period}}],
            steps=follow,
        )

    # 5) how the hours are spent (non-chargeable categories)
    if re.search(r"categoria|horas no|no cargable|bench|s&u|\bm&o\b|\bmd&i\b|\bpd&r\b|\bbd\b|sin asignar|formacion|vacaciones", q):
        s = views.summary(load, period)
        cats = s["categories"]
        biggest = max(cats.items(), key=lambda kv: kv[1]["pct"])
        asked = measure[1] if measure and measure[1] in cats else None  # the question named one category: answer about THAT one
        if asked:
            md = (
                f"Las horas de **{asked}** ({period}) son **{_num(cats[asked]['hours'], 0)} h**, el {_pct(cats[asked]['pct'])} de las SAH "
                f"(horas disponibles estándar). La tabla muestra todas las categorías no cargables."
            )
        else:
            md = (
                f"De las horas estándar, la categoría no cargable más grande es **{CATEGORY_NAMES.get(biggest[0], biggest[0])}** con el {_pct(biggest[1]['pct'])} "
                f"({_num(biggest[1]['hours'], 0)} h)."
            )
        comp = {
            "id": "t1",
            "type": "table",
            "title": "Horas no cargables (% de las horas estándar)",
            "columns": ["% horas", "Horas"],
            "rows": [
                {
                    "label": CATEGORY_NAMES.get(k, k),
                    "values": {
                        "% horas": _fact(v["pct"], "%", _pct(v["pct"])),
                        "Horas": _fact(v["hours"], "h", _num(v["hours"], 0)),
                    },
                }
                for k, v in cats.items()
            ],
        }
        return _result(
            md=md,
            understood=f"horas no cargables · {scope}",
            components=[comp],
            tools=[{"tool": "cargable.views.summary", "args": {"period": period}}],
            steps=follow,
        )

    # 6) data quality
    if re.search(r"calidad|dato|aviso|fiable|confian|error", q):
        s = views.summary(load, period)
        dq = s["dq"]
        md = f"Los controles de calidad de este corte: **{dq['ok']}** correctos, **{dq['warn']}** con aviso y **{dq['fail']}** fallidos. El detalle está en la pestaña Calidad."
        return _result(
            md=md,
            understood=f"calidad de datos · {scope}",
            components=[],
            tools=[{"tool": "cargable.views.summary", "args": {"period": period}}],
            steps=follow,
            outcome="verified",
        )

    # 7) overall (also the default for "como vamos")
    if re.search(
        r"como vamos|resumen|chargeab|cargab|vamos|estamos|total|iberia|global|general|fte|ocupacion|utilizacion",
        q,
    ):
        s = views.summary(load, period)
        t = s["total"]
        md = (
            f"En **Iberia** la chargeability del {ptxt} es del **{_pct(t['chg'])}**, frente a un objetivo del {_pct(t['goal'])} "
            f"({_pp(t['var_pp'])}). Impacto monetizado: {_kusd(t['mon_var_kusd'])}, con {_num(t['fte'], 0)} FTE."
        )
        return _result(
            md=md,
            understood=f"cómo va la chargeability · {scope}",
            components=[_kpi("k1", "Chargeability Iberia", t)],
            tools=[{"tool": "cargable.views.summary", "args": {"period": period}}],
            steps=["¿Qué servicios van peor frente al objetivo?", *follow[:2]],
        )

    return _result(
        md=(
            "No sé responder esa pregunta todavía: de momento contesto sobre la **chargeability**, sus objetivos, "
            "servicios, niveles, países, alertas y evolución por corte. Prueba con una de estas."
        ),
        understood="no he podido relacionar la pregunta con un dato de chargeability",
        components=[],
        tools=[],
        steps=SUGGESTIONS,
        outcome="clarify",
    )
