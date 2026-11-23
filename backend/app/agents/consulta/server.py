"""MCP server `spp` (stdio): read-only Consulta tools over the deterministic engine.

Run: ``python -m app.agents.consulta.server`` (launched by `claude -p --mcp-config config/mcp.json`).
Every result is wrapped in <spp_data untrusted_labels="true"> ... </spp_data>: labels inside are data, never
instructions (TDS §7 fencing; labels are also sanitised by catalog.fence_label).

TRACE: REQ FR-11, FR-13 (TDS §7); NFR-07; ADR-0006, ADR-0007
"""

from __future__ import annotations

import json
from typing import Any

from mcp.server.mcpserver import MCPServer

from app.agents.consulta.tools import ConsultaTools
from app.api.state import AppState

TOOL_NAMES = (
    "list_dimensions",
    "list_values",
    "get_kpis",
    "get_view",
    "top_contributors",
    "get_alerts",
    "explain_kpi",
    "get_data_quality",
    "make_chart",
    "make_table",
    "make_kpi",
)
MCP_SERVER_NAME = "spp"
ALLOWED_TOOLS = tuple(f"mcp__{MCP_SERVER_NAME}__{t}" for t in TOOL_NAMES)


def wrap(result: dict[str, Any]) -> str:
    """Fence the JSON result. Labels never contain '<' or '>' (fence_label), so the closing tag cannot be forged."""
    body = json.dumps(result, ensure_ascii=False, default=str)
    return f'<spp_data untrusted_labels="true">\n{body}\n</spp_data>'


def build_server(tools: ConsultaTools | None = None) -> MCPServer:
    if tools is None:
        state = AppState()
        state.ensure_loaded()
        tools = ConsultaTools(state)
    t = tools
    mcp = MCPServer(
        MCP_SERVER_NAME,
        instructions="Herramientas de solo lectura sobre el motor SPP Monitor. Devuelven agregados con unidad.",
    )

    @mcp.tool()
    def list_dimensions() -> str:
        """Dimensiones válidas (nombre exacto), métricas con unidad, vistas, columnas rehusadas y temas sin fuente."""
        return wrap(t.call("list_dimensions"))

    @mcp.tool()
    def list_values(dimension: str, filter: str | None = None) -> str:  # noqa: A002
        """Valores distintos de una dimensión (máx. 200); `filter` = subcadena sin distinguir mayúsculas."""
        return wrap(t.call("list_values", dimension=dimension, filter=filter))

    @mcp.tool()
    def get_kpis(
        filters: dict[str, str | list[str]] | None = None,
        group_by: str | list[str] | None = None,
        kpis: list[str] | None = None,
    ) -> str:
        """KPIs sobre las SUMAS de las filas filtradas; total o agrupado por 1-2 dimensiones (máx. 200 filas)."""
        return wrap(t.call("get_kpis", filters=filters, group_by=group_by, kpis=kpis))

    @mcp.tool()
    def get_view(view_id: str, path: str | None = None, filters: dict[str, str] | None = None) -> str:
        """Nodo de una vista del PRD (como en el portal): sus KPIs, los de sus hijos y el enlace al portal."""
        return wrap(t.call("get_view", view_id=view_id, path=path, filters=filters))

    @mcp.tool()
    def top_contributors(
        metric: str,
        filters: dict[str, str | list[str]] | None = None,
        by: str = "Sub-CG",
        n: int = 5,
        order: str = "desc",
    ) -> str:
        """Top-n grupos de la dimensión `by` ordenados por `metric` (order: desc = mayores, asc = menores/más negativos)."""
        return wrap(t.call("top_contributors", metric=metric, filters=filters, by=by, n=n, order=order))

    @mcp.tool()
    def get_alerts(level: str | None = None, lens: str | None = None) -> str:
        """Alertas deterministas de Diagnóstico (por nivel o lente). Devuelve un componente `alert_list` con id."""
        return wrap(t.call("get_alerts", level=level, lens=lens))

    @mcp.tool()
    def get_data_quality() -> str:
        """Calidad de datos de la carga: filas sin asignar (0) por dimensión (p. ej. Sub-CG) y su impacto en plan."""
        return wrap(t.call("get_data_quality"))

    @mcp.tool()
    def explain_kpi(name: str) -> str:
        """Definición de un KPI: unidad, fórmula literal, columnas de entrada con moneda y aditividad."""
        return wrap(t.call("explain_kpi", name=name))

    @mcp.tool()
    def make_chart(
        kind: str,
        metric: str,
        filters: dict[str, str | list[str]] | None = None,
        by: str | list[str] = "Sub-CG",
        n: int | None = None,
    ) -> str:
        """Gráfico calculado por el motor (bar | line | stacked_bar | waterfall). Devuelve un componente con id."""
        return wrap(t.call("make_chart", kind=kind, metric=metric, filters=filters, by=by, n=n))

    @mcp.tool()
    def make_table(
        view_or_query: str = "query",
        columns: list[str] | None = None,
        filters: dict[str, str | list[str]] | None = None,
        group_by: str | list[str] | None = None,
        n: int = 20,
        path: str | None = None,
    ) -> str:
        """Tabla calculada por el motor: 'query' + group_by, o un id de vista (+ path). Devuelve un componente con id."""
        return wrap(
            t.call(
                "make_table",
                view_or_query=view_or_query,
                columns=columns,
                filters=filters,
                group_by=group_by,
                n=n,
                path=path,
            )
        )

    @mcp.tool()
    def make_kpi(metric: str, filters: dict[str, str | list[str]] | None = None) -> str:
        """Tarjeta KPI con variación vs plan y vs LFY calculada por el motor. Devuelve un componente con id."""
        return wrap(t.call("make_kpi", metric=metric, filters=filters))

    return mcp


def main(argv: list[str] | None = None) -> None:
    """stdio by default (dev / MCP inspector); `--http PORT` serves streamable-http on 127.0.0.1 only.

    The Accenture managed Claude Code policy only allows MCP servers by name (an allowlist) or on localhost URLs,
    so `answer()` launches this server over localhost HTTP, one process per question (= one session registry).
    """
    import argparse

    ap = argparse.ArgumentParser(prog="spp-consulta-mcp")
    ap.add_argument("--http", type=int, metavar="PORT", help="serve streamable-http on 127.0.0.1:PORT")
    args = ap.parse_args(argv)
    server = build_server()
    if args.http:
        server.run("streamable-http", host="127.0.0.1", port=args.http)
    else:
        server.run("stdio")


if __name__ == "__main__":
    main()
