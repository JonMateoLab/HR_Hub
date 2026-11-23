"""Alert email (design-only package), SYNTHETIC: allow-list, "solo enlace" carries no figures, template with units and
escaping, valid .eml, ACS stub. Nothing is ever sent: LocalFileProvider writes into tmp_path.

TRACE: REQ FR-15; NN-5; ADR-0029
"""

from __future__ import annotations

import copy
import email
from email import policy

import pytest

from app.notify.config import NotifyConfig, load_config
from app.notify.mailer import AlertMailer, RecipientNotAllowed, build_mail
from app.notify.models import AlertEmail, AlertLine
from app.notify.providers import AcsEmailProvider, LocalFileProvider


def cfg(*, approved: bool = False) -> NotifyConfig:
    raw = copy.deepcopy(load_config().raw)
    raw["data_owner_approval"]["figures_by_email"] = approved
    return NotifyConfig(raw)


def alert(**kw) -> AlertEmail:
    base = dict(
        recipient="ana.demo@accenture.com", period_label="Sep FY27", lens_title="Mi cartera", block="NS",
        alerts=[AlertLine(rule="Revenue B/(W) Plan < -5 % del plan", location="NS › CLIENTE-A", detail="Revisar el gap de 1.234,50 k$ vs plan (−12,0 % del plan).")],
        mode_requested="resumen", link_url="https://portal.test/lens/responsable?block=NS",
        prefs_url="https://portal.test/settings/notifications", dedupe_key="alert_new:ana.demo:load1:immediate",
    )  # fmt: skip
    return AlertEmail(**{**base, **kw})


FIGURES = ("1.234,50", "k$", "−12,0", "CLIENTE-A", "Revenue B/(W)")


# ---------------------------------------------------------------- config
def test_yaml_off_is_a_string_not_a_boolean():
    ev = load_config().raw["events"]["alert_new"]
    assert ev["frequencies"] == ["immediate", "daily", "off"] and ev["default_frequency"] == "off"


def test_only_alerts_are_built_the_rest_is_future():
    raw = load_config().raw
    assert list(raw["events"]) == ["alert_new"]
    assert raw["future"] == ["close_loaded", "missing_rev_reminder", "config_changed"]
    assert raw["status"] == "design-only" and raw["data_owner_approval"]["figures_by_email"] is False


# ---------------------------------------------------------------- allow-list
@pytest.mark.parametrize(
    "addr,ok",
    [
        ("ana@accenture.com", True),
        ("ANA@Accenture.COM", True),
        ("ana@gmail.com", False),
        ("ana@accenture.com.evil.io", False),
        ("ana@sub.accenture.com", False),
        ("ana@accenture.com, bob@gmail.com", False),
        ("ana@accenture.com\r\nBcc: x@evil.io", False),
        ("a@b@accenture.com", False),
        ("@accenture.com", False),
        ("", False),
        (None, False),
    ],
)
def test_allow_list_is_exact(addr, ok):
    assert cfg().is_allowed(addr) is ok


def test_foreign_recipient_is_refused_before_anything_is_rendered_or_written(tmp_path):
    mailer = AlertMailer(LocalFileProvider(tmp_path, ("SPP", "s@accenture.com")), cfg(approved=True))
    with pytest.raises(RecipientNotAllowed):
        mailer.send(alert(recipient="ana@gmail.com"))
    assert list(tmp_path.glob("*.eml")) == []


# ---------------------------------------------------------------- solo enlace vs resumen
def test_solo_enlace_has_no_figures_even_if_resumen_was_requested():
    mail = build_mail(alert(mode_requested="resumen"), cfg(approved=False))  # data owner has NOT approved
    assert mail.mode == "solo_enlace"
    for text in (mail.subject, mail.text, mail.html):
        assert not any(tok in text for tok in FIGURES)
    assert "https://portal.test/lens/responsable?block=NS" in mail.text and "ALERTA" in mail.text
    assert "%" not in mail.text and "%" not in mail.subject  # (the HTML has width="100%" in its layout CSS)


def test_resumen_needs_both_the_request_and_the_approval():
    assert build_mail(alert(mode_requested="solo_enlace"), cfg(approved=True)).mode == "solo_enlace"
    mail = build_mail(alert(), cfg(approved=True))
    assert mail.mode == "resumen"
    assert "1.234,50 k$" in mail.text and "1.234,50 k$" in mail.html and "CLIENTE-A" in mail.text
    assert not any(tok in mail.subject for tok in FIGURES)  # the subject never carries figures


def test_template_is_accessible_escaped_and_complete():
    mail = build_mail(alert(alerts=[AlertLine(rule="<script>x()</script>", detail="d")]), cfg(approved=True))
    assert "<script>" not in mail.html and "&lt;script&gt;" in mail.html
    assert (
        'lang="es"' in mail.html
        and "<title>" in mail.html
        and mail.html.count("https://portal.test/lens/responsable?block=NS") >= 2
    )
    assert "/settings/notifications" in mail.html and "/settings/notifications" in mail.text
    assert "Información confidencial de Accenture" in mail.text
    assert "bloque NS" in mail.text and "inmediata" in mail.text


def test_daily_digest_wording():
    mail = build_mail(alert(frequency="daily"), cfg())
    assert "Resumen diario" in mail.subject and "diaria" in mail.text


def test_dedupe_key_travels_with_the_mail():
    assert build_mail(alert(), cfg()).dedupe_key == "alert_new:ana.demo:load1:immediate"


# ---------------------------------------------------------------- transports
def test_local_provider_writes_a_valid_eml(tmp_path):
    mailer = AlertMailer(
        LocalFileProvider(tmp_path, ("SPP Monitor", "spp-monitor@accenture.com")), cfg(approved=True)
    )
    res = mailer.send(alert(), mail_id=7)
    assert res.provider == "local" and res.detail.startswith("sent (local)")
    (path,) = list(tmp_path.glob("*.eml"))
    assert path.name == "000007-alert_new.eml"
    m = email.message_from_bytes(path.read_bytes(), policy=policy.default)
    assert m["To"] == "ana.demo@accenture.com" and m["From"] == "SPP Monitor <spp-monitor@accenture.com>"
    assert m["Subject"].startswith("SPP Monitor · Nueva alerta grave") and m["X-SPP-Mode"] == "resumen"
    assert m["Message-ID"] and m["Date"] and m["X-SPP-Dedupe-Key"] == "alert_new:ana.demo:load1:immediate"
    assert "1.234,50 k$" in m.get_body(preferencelist=("plain",)).get_content()
    assert "<h1" in m.get_body(preferencelist=("html",)).get_content()


def test_acs_provider_is_a_stub_that_never_sends():
    prov = AcsEmailProvider(
        endpoint="https://x.communication.azure.com", sender_address="DoNotReply@x.azurecomm.net"
    )
    mail = build_mail(alert(), cfg(approved=True))
    payload = prov.payload(mail)
    assert payload["senderAddress"] == "DoNotReply@x.azurecomm.net"
    assert payload["recipients"] == {"to": [{"address": "ana.demo@accenture.com"}]}
    assert set(payload["content"]) == {"subject", "plainText", "html"}
    with pytest.raises(NotImplementedError, match="solo en Azure"):
        prov.send(mail)
    with pytest.raises(NotImplementedError, match="solo en Azure"):
        AlertMailer(prov, cfg(approved=True)).send(alert())


def test_package_is_not_wired_into_the_app():
    """Design only: nothing in app/ outside app/notify imports the package (no hook, endpoint or scheduler)."""
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parents[2] / "app"
    pat = re.compile(r"\b(from|import)\s+app\.notify|from\s+app\s+import\s+notify")
    offenders = [
        str(p)
        for p in root.rglob("*.py")
        if "notify" not in p.parts and pat.search(p.read_text(encoding="utf-8"))
    ]
    assert offenders == []
