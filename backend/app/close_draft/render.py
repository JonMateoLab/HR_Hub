"""Download formats of the draft: Markdown, HTML (placeholders highlighted) and an unsent .eml draft.

Local only: the .eml carries `X-Unsent: 1` (Outlook opens it as an editable draft) and no recipients; nothing here
sends mail (ADR-0032).

TRACE: REQ FR-15; ADR-0029 (no sending), ADR-0032
"""

from __future__ import annotations

import html
import re
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import format_datetime
from typing import Any

from app.close_draft.models import CloseDraft

PLACEHOLDER_RE = re.compile(r"\[(?:requiere dato externo|causa)[^\]]*\]")
SUBJECT = "PRD SPP {period} Close — borrador del comentario"
INTRO = (
    "Borrador generado por SPP Monitor con las cifras del motor (Book1). Los textos entre corchetes "
    "son datos o causas que hay que completar; no se han inventado."
)


def _table_rows(c: dict[str, Any]) -> tuple[list[str], list[list[str]]]:
    head = ["Concepto", *[col["label"] for col in c["columns"]]]
    rows = [[r["label"], *[r["values"][col["key"]]["display"] for col in c["columns"]]] for r in c["rows"]]
    if c.get("total"):
        rows.append(["Total", *[c["total"][col["key"]]["display"] for col in c["columns"]]])
    return head, rows


def _md_table(c: dict[str, Any]) -> str:
    head, rows = _table_rows(c)
    esc = lambda s: s.replace("|", "\\|")  # noqa: E731
    lines = [
        "| " + " | ".join(esc(h) for h in head) + " |",
        "|" + "|".join(["---"] + ["---:"] * (len(head) - 1)) + "|",
    ]
    lines += ["| " + " | ".join(esc(x) for x in r) + " |" for r in rows]
    return "\n".join(lines)


def _md_kpi(c: dict[str, Any]) -> str:
    vp = c.get("vs_plan")
    extra = f" · vs plan {vp['abs']['display']}" if vp else ""
    return f"- {c['label']}: {c['value']['display']}{extra}"


def _md_component(c: dict[str, Any]) -> str:
    if c["type"] == "table":
        return f"**{c['title']}**\n\n{_md_table(c)}"
    return _md_kpi(c) if c["type"] == "kpi" else ""


def render_md(draft: CloseDraft, *, tables: bool = True) -> str:
    out = [f"# Borrador del comentario de cierre — {draft.period} (MTD)", "", f"_{INTRO}_", ""]
    for s in draft.sections:
        out += [f"## {s.title}", ""]
        out += [p + "\n" for p in s.paragraphs]
        if tables:
            kpis = [c for c in s.components if c["type"] == "kpi"]
            if kpis:
                out += ["\n".join(_md_kpi(c) for c in kpis), ""]
            out += [_md_component(c) + "\n" for c in s.components if c["type"] == "table"]
    out += ["---", f"_Unidades: {draft.unit_note}_", ""]
    return "\n".join(out)


def _hl(text: str) -> str:
    """Escaped paragraph with each placeholder wrapped in a highlight (survives pasting into Outlook)."""
    parts, last = [], 0
    for m in PLACEHOLDER_RE.finditer(text):
        parts.append(html.escape(text[last : m.start()]))
        parts.append(f'<mark style="background:#fff3b0;color:#1a1a1a">{html.escape(m.group(0))}</mark>')
        last = m.end()
    parts.append(html.escape(text[last:]))
    return "".join(parts)


_TD = "border:1px solid #d0d0d0;padding:3px 6px;text-align:right;font-size:11px;white-space:nowrap"
_TH = "border:1px solid #d0d0d0;padding:3px 6px;background:#5e46b4;color:#fff;font-size:11px"


def _html_table(c: dict[str, Any]) -> str:
    head, rows = _table_rows(c)
    th = "".join(f'<th style="{_TH}">{html.escape(h)}</th>' for h in head)
    body = "".join(
        "<tr>"
        + f'<td style="{_TD};text-align:left">{html.escape(r[0])}</td>'
        + "".join(f'<td style="{_TD}">{html.escape(x)}</td>' for x in r[1:])
        + "</tr>"
        for r in rows
    )
    return (
        f'<p style="margin:10px 0 3px"><b>{html.escape(c["title"])}</b></p>'
        f'<table style="border-collapse:collapse"><tr>{th}</tr>{body}</table>'
    )


def render_html(draft: CloseDraft, *, tables: bool = True) -> str:
    out = [
        '<div style="font-family:Calibri,Arial,sans-serif;font-size:14px;color:#1a1a1a">',
        f'<h1 style="font-size:18px">Borrador del comentario de cierre — {html.escape(draft.period)} (MTD)</h1>',
        f"<p><i>{html.escape(INTRO)}</i></p>",
    ]
    for s in draft.sections:
        out.append(f'<h2 style="font-size:15px;margin:16px 0 4px">{html.escape(s.title)}</h2>')
        out += [f'<p style="margin:4px 0">{_hl(p)}</p>' for p in s.paragraphs]
        if tables:
            out += [_html_table(c) for c in s.components if c["type"] == "table"]
    out += [f'<p style="font-size:11px;color:#555">Unidades: {html.escape(draft.unit_note)}</p>', "</div>"]
    return "\n".join(out)


def render_eml(draft: CloseDraft) -> bytes:
    """Unsent draft: plain + HTML alternatives, no To/Cc, `X-Unsent: 1`. Never delivered by this app."""
    msg = EmailMessage()
    msg["Subject"] = SUBJECT.format(period=draft.period)
    msg["X-Unsent"] = "1"
    msg["X-SPP-Draft"] = "borrador generado por SPP Monitor; no enviado"
    msg["Date"] = format_datetime(datetime.now(UTC))
    msg.set_content(render_md(draft))
    msg.add_alternative(render_html(draft), subtype="html")
    return msg.as_bytes()
