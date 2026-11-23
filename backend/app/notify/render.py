"""Jinja2 rendering of THE alert email (Spanish, HTML + plain text, house style, accessible). Templates only PRINT
what the builder passes: no arithmetic, no figure formatting, no data access. Figures come from the engine's alert
(`action` text, with units) and are absent altogether in "solo enlace".

Accessibility: lang="es", semantic list, contrast >= 4.5:1, no images, visible URL next to the button, text alternative.

TRACE: REQ FR-15; ADR-0029
"""

from __future__ import annotations

from functools import lru_cache

from jinja2 import Environment, PackageLoader, StrictUndefined
from pydantic import BaseModel, ConfigDict

from app.notify.models import AlertEmail, AlertLine, Mode

SUBJECT = "SPP Monitor · "
WHY = (
    "Recibes este correo porque pediste avisos de «Nueva alerta grave» para tu perímetro "
    "({scope}) con frecuencia {freq}."
)


class Content(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str
    heading: str
    preheader: str
    intro: list[str]
    alerts: list[AlertLine] | None
    cta_label: str
    cta_url: str
    why: str
    prefs_url: str


@lru_cache(maxsize=1)
def _env() -> Environment:
    return Environment(
        loader=PackageLoader("app.notify", "templates"),
        autoescape=lambda name: bool(name) and name.endswith(".html.j2"),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )


def build_content(a: AlertEmail, mode: Mode) -> Content:
    """AlertEmail + effective mode -> Content. In "solo_enlace" the alert lines are never copied (not even counted)."""
    scope = f"{a.lens_title}" + (f", bloque {a.block}" if a.block else "")
    daily = a.frequency == "daily"
    heading = "Resumen diario de alertas graves" if daily else "Nueva alerta grave en tu perímetro"
    return Content(
        subject=f"{SUBJECT}{heading} · {a.period_label}",
        heading=heading,
        preheader=f"Cierre {a.period_label}: revisa tus alertas en «{a.lens_title}»",
        intro=[f"Hay alertas de severidad ALERTA nuevas en «{scope}» (cierre {a.period_label})."]
        + (["Las cifras son las de la lente en el portal; ahí puedes ver su origen y bajar al detalle."] if mode == "resumen" else []),
        alerts=list(a.alerts) if mode == "resumen" else None,
        cta_label="Ver alertas",
        cta_url=a.link_url,
        why=WHY.format(scope=scope, freq="diaria" if daily else "inmediata"),
        prefs_url=a.prefs_url,
    )  # fmt: skip


def render(content: Content) -> tuple[str, str]:
    """(html, text)."""
    ctx = content.model_dump()
    html = _env().get_template("alert.html.j2").render(**ctx)
    text = _env().get_template("alert.txt.j2").render(**ctx).rstrip() + "\n"
    return html, text
