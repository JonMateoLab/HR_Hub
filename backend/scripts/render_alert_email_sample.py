"""Render the alert email sample(s) of docs/design/assets/ from SYNTHETIC data (invented labels and figures).

  PYTHONPATH=. uv run python scripts/render_alert_email_sample.py

TRACE: REQ FR-15; ADR-0029
"""

from __future__ import annotations

from pathlib import Path

from app.notify.config import NotifyConfig, load_config
from app.notify.mailer import build_mail
from app.notify.models import AlertEmail, AlertLine

OUT = Path(__file__).resolve().parents[2] / "docs" / "design" / "assets"

SYNTHETIC = [
    AlertLine(rule="Revenue B/(W) Plan < -5 % del plan", location="Responsables › NS › CLIENTE-A", detail="Revisar con el responsable de CLIENTE-A el gap de 1.234,50 k$ vs plan (−12,0 % del plan de Revenue)."),
    AlertLine(rule="Missing Rev > 100 k$", location="Responsables › NS", detail="Reclamar a CLIENTE-B los 640,00 k$ de Missing Rev y fijar fecha de facturación en el seguimiento."),
]  # fmt: skip


def alert(frequency: str = "immediate") -> AlertEmail:
    return AlertEmail(
        recipient="nombre.apellido@accenture.com", frequency=frequency, period_label="Sep FY27", lens_title="Mi cartera",
        block="NS", alerts=SYNTHETIC, mode_requested="resumen", link_url="https://spp-monitor.example/lens/responsable?block=NS",
        prefs_url="https://spp-monitor.example/settings/notifications", dedupe_key="alert_new:nombre.apellido:abc123:immediate",
    )  # fmt: skip


def banner(html: str, note: str) -> str:
    box = f'<div style="background:#FFF7E6;border-bottom:1px solid #B45309;color:#7A3A06;padding:8px 12px;font:14px sans-serif;text-align:center;">{note}</div>'
    return html.replace('<div style="display:none', box + '<div style="display:none', 1)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    approved = NotifyConfig({**load_config().raw, "data_owner_approval": {"figures_by_email": True}})
    note = (
        "EJEMPLO CON DATOS SINTÉTICOS (cuentas y cifras inventadas). Este banner no forma parte del correo."
    )
    for name, cfg in (
        ("alert-email-sample.html", approved),
        ("alert-email-sample-solo-enlace.html", load_config()),
    ):
        mail = build_mail(alert(), cfg)
        (OUT / name).write_text(banner(mail.html, note), encoding="utf-8")
        print(name, mail.mode, "->", mail.subject)


if __name__ == "__main__":
    main()
