# -*- coding: utf-8 -*-
"""Monta el documento que EXPLICA el portal, en CUATRO páginas: qué es y hasta dónde llega, lo que hemos cambiado,
hasta dónde se puede llevar y lo que conviene saber antes de opinar.

Es el complementario de demo.mjs, que monta la réplica navegable: ese se toca, este se lee. Los dos salen de
notas.json, así que el texto no se duplica ni se desvía.

Cuatro páginas y no dieciocho a propósito: esto se lee de pie, antes de una reunión. Lo que no cabe en cuatro páginas
se enseña en la demo, que es donde se mira pantalla a pantalla. La paginación la enciende el guion de la propia
página, así que **sin JavaScript se lee entero y se imprime entero**, que es lo que tiene que pasar en un visor raro
o en un PDF.

Autocontenido de verdad: las imágenes van en base64 y no hay ni una referencia a la red (ni fuentes, ni guiones, ni
hojas de estilo), porque viaja por correo y tiene que abrirse en una máquina sin salida a internet.

Uso (desde la raíz del repositorio, después de node tools/revision/capturas.mjs):
    python tools/revision/montar.py
    python tools/revision/montar.py --capturas ../revision-capturas --salida "C:\\ruta\\Revision.html"

TRACE: ADR-0048 (los dos ficheros), tools/revision/LEEME.md
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import sys
from datetime import date
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent.parent  # cargable-monitor/
FUERA = RAIZ.parent  # la carpeta con los extractos: fuera de git, que es donde va la salida

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]
CORTO = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]

# Los tokens del portal, para que el documento y el producto sean la misma cosa (ADR-0047).
CSS = """
:root{
  --canvas:#FAFAF9; --surface:#FFFFFF; --sunken:#F1F1EF; --hairline:#ECECEA; --border:#D4D4D0;
  --ink:#1A1A1A; --muted:#66666F; --faint:#86868E;
  --accent:#A100FF; --accent-tint:#EDD6FF; --accent-deep:#460073; --on-deep:#FFFFFF;
}
*{box-sizing:border-box}
body{margin:0;background:var(--canvas);color:var(--ink);line-height:1.55;
  font-family:"Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif;
  font-size:15px;-webkit-font-smoothing:antialiased}
.banda{background:var(--accent-deep);color:var(--on-deep);padding:18px 32px}
.banda .marca{display:flex;align-items:center;gap:12px;max-width:980px;margin:0 auto}
.banda .cuadro{width:30px;height:30px;border-radius:7px;background:#fff;color:var(--accent);
  display:grid;place-items:center;flex:none}
.banda b{display:block;font-size:16px;font-weight:600;letter-spacing:-0.01em}
.banda .sub{display:block;font-size:12.5px;color:rgba(255,255,255,.72)}
.hoja{max-width:980px;margin:0 auto;padding:0 32px 96px}
h1{font-size:28px;line-height:1.22;letter-spacing:-0.02em;margin:34px 0 10px}
h2{font-size:22px;letter-spacing:-0.015em;margin:0}
h3{font-size:17.5px;letter-spacing:-0.01em;margin:0}
.eyebrow{font-size:11px;font-weight:600;letter-spacing:.09em;text-transform:uppercase;color:var(--accent-deep);margin:0 0 6px}
p{margin:0 0 12px;max-width:72ch}
.lede{font-size:16.5px;color:#3a3a40;max-width:70ch}
.aviso{border-left:3px solid var(--accent);background:var(--accent-tint);border-radius:0 8px 8px 0;
  padding:14px 18px;margin:22px 0}
.aviso p{margin:0;max-width:none}
.aviso p + p{margin-top:8px}
.caja{background:var(--surface);border:1px solid var(--hairline);border-radius:14px;padding:20px 24px;margin:22px 0}
.indice{margin:4px 0 0;padding:0;list-style:none}
.indice > li{margin:0 0 7px}
.indice a{color:var(--ink);text-decoration:none;border-bottom:1px solid var(--border);padding-bottom:2px}
.indice a:hover{border-color:var(--accent);color:var(--accent-deep)}
.indice .num{color:var(--faint);font-variant-numeric:tabular-nums;margin-right:8px}
.indice .de{display:block;font-size:13px;color:var(--muted);margin:2px 0 0 26px;max-width:62ch}
.cabecera{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;margin-bottom:14px}
.ruta{font-size:12.5px;color:var(--muted);background:var(--sunken);border-radius:4px;padding:2px 8px;
  font-family:ui-monospace,"Cascadia Mono",Consolas,monospace}
.antes{border-left:3px solid var(--border);padding-left:14px;margin:12px 0;color:#3a3a40}
.nuevo{border-left:3px solid var(--accent);padding-left:14px;margin:12px 0}
.eti{font-size:11px;font-weight:600;letter-spacing:.09em;text-transform:uppercase;color:var(--accent-deep);
  display:block;margin-bottom:3px}
.antes .eti{color:var(--muted)}
.importa{margin:12px 0 0;font-weight:600;max-width:72ch}
.pregunta{background:var(--sunken);border-radius:10px;padding:11px 15px;margin:14px 0 0}
.pregunta p{margin:0;max-width:none;font-size:14.5px}
figure{margin:18px 0 0}
/* Las capturas son ilustraciones de un documento ejecutivo, no la pantalla: quien quiera mirarlas de cerca tiene
   la demo navegable. A 820 px se lee de qué va cada pantalla sin comerse la página entera. */
figure img{display:block;width:100%;max-width:820px;height:auto;border:1px solid var(--border);border-radius:10px;
  background:#fff}
figcaption{font-size:12.5px;color:var(--faint);margin-top:7px;font-variant-numeric:tabular-nums}
figure.movil img{max-width:265px}
figure.lateral img{max-width:245px}
.pareja{display:grid;grid-template-columns:1fr 1fr;gap:0 28px;align-items:start}
dl{margin:8px 0 0}
dt{font-weight:600;margin-top:14px}
dd{margin:3px 0 0;color:#3a3a40;max-width:72ch}
.dos{display:grid;grid-template-columns:1fr 1fr;gap:0 28px;margin-top:18px}
.dos > div{min-width:0}
.dos h4{font-size:12px;text-transform:uppercase;letter-spacing:.09em;margin:0;padding-bottom:8px;
  border-bottom:1px solid var(--hairline)}
.dos .si h4{color:#1f7a4d}
.dos .no h4{color:#b3261e}
.dos dd{max-width:none}
/* Un bloque = el texto a la izquierda y su captura a la derecha, para que cada cambio ocupe una franja y no una
   pantalla entera. Los bloques sin captura, o con dos estrechas, van a todo el ancho. */
.bloque{padding-top:24px;margin-top:24px;border-top:1px solid var(--hairline)}
.bloque:first-of-type{border-top:0;margin-top:14px;padding-top:0}
.bloque.con-foto{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:0 28px;align-items:start}
.bloque .cabecera{grid-column:1/-1}
.bloque.con-foto p{max-width:none}
.bloque.con-foto figure{margin:4px 0 0}
.bloque .antes:first-child,.bloque.con-foto .antes{margin-top:0}
.grupo{margin-top:26px}
.grupo > p.nota{color:var(--muted);font-size:14px}
footer{margin-top:40px;padding-top:22px;border-top:1px solid var(--hairline);font-size:13px;color:var(--muted)}

/* === Las cuatro paginas =========================================================================================
   Sin JavaScript esto es un documento largo y correcto: todas las paginas visibles, separadas por una linea. El
   guion anade .paginado al <html> y entonces se ve una cada vez. Al imprimir vuelven todas, cada una en su hoja. */
.pagina{padding-top:30px;margin-top:40px;border-top:2px solid var(--accent-deep)}
.pagina:first-of-type{border-top:0;margin-top:0;padding-top:0}
.paginado .pagina{display:none;padding-top:0;margin-top:0;border-top:0}
.paginado .pagina.activa{display:block;padding-bottom:58px}
.paginado footer{display:none}
.paginado .pagina.activa footer{display:block}
.nav{display:none;position:fixed;left:50%;transform:translateX(-50%);bottom:16px;z-index:50;align-items:center;
  gap:4px;background:var(--accent-deep);color:var(--on-deep);border-radius:999px;padding:6px 8px;
  box-shadow:0 6px 24px rgba(0,0,0,.28);font-size:13.5px;white-space:nowrap}
.paginado .nav{display:flex}
.nav button{font:inherit;cursor:pointer;border:0;border-radius:999px;padding:5px 13px;
  background:rgba(255,255,255,.16);color:#fff}
.nav button:hover:not(:disabled){background:rgba(255,255,255,.3)}
.nav button:disabled{opacity:.35;cursor:default}
.nav .pos{padding:0 10px;font-variant-numeric:tabular-nums;opacity:.85}
.nav .sec{max-width:34ch;overflow:hidden;text-overflow:ellipsis;padding-right:6px;opacity:.85}
.capa{position:fixed;inset:0;z-index:60;background:rgba(26,26,26,.55);display:none;overflow:auto;padding:40px 20px}
.capa.abierta{display:block}
.capa .caja{max-width:760px;margin:0 auto;box-shadow:0 20px 60px rgba(0,0,0,.3)}
.cerrar{float:right;border:0;background:var(--sunken);border-radius:8px;padding:6px 12px;cursor:pointer;font:inherit}
@media (max-width:760px){
  .dos,.pareja,.bloque.con-foto{grid-template-columns:1fr;gap:26px}
  .bloque.con-foto{gap:0}
  .hoja{padding:0 18px 90px}
  .nav .sec{display:none}
}
@media print{
  body{background:#fff}
  .paginado .pagina{display:block!important;break-before:page;padding-bottom:0}
  .paginado .pagina:first-of-type{break-before:auto}
  .paginado footer{display:block}
  .nav,.capa{display:none!important}
  figure img{border-color:#ccc}
  .bloque{break-inside:avoid}
}
"""

MARCA_SVG = (
    '<svg width="17" height="17" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round"><path d="M2 12l3.5-4 3 2.5L14 4"/>'
    '<path d="M10 4h4v4"/></svg>'
)

# El navegador y el indice. Lo unico que hace el guion es encender la paginacion y moverse por ella.
JS = """
document.documentElement.classList.add("paginado");
const paginas = [...document.querySelectorAll(".pagina")];
const pos = document.querySelector(".nav .pos");
const sec = document.querySelector(".nav .sec");
const ant = document.getElementById("ant");
const sig = document.getElementById("sig");
const capa = document.getElementById("indice");
let actual = -1;

function ir(i, empujar){
  i = Math.max(0, Math.min(paginas.length - 1, i));
  if (i === actual) return;
  paginas.forEach((p, n) => p.classList.toggle("activa", n === i));
  actual = i;
  pos.textContent = (i + 1) + " / " + paginas.length;
  sec.textContent = paginas[i].dataset.seccion || "";
  ant.disabled = i === 0;
  sig.disabled = i === paginas.length - 1;
  if (empujar !== false) history.replaceState(null, "", "#" + paginas[i].id);
  window.scrollTo(0, 0);
}
const porHash = () => paginas.findIndex((p) => p.id === decodeURIComponent(location.hash.slice(1)));

addEventListener("hashchange", () => { const i = porHash(); if (i >= 0) ir(i, false); });
ant.onclick = () => ir(actual - 1);
sig.onclick = () => ir(actual + 1);
document.getElementById("btn-indice").onclick = () => capa.classList.add("abierta");
for (const b of document.querySelectorAll(".cerrar")) b.onclick = () => capa.classList.remove("abierta");
capa.addEventListener("click", (ev) => { if (ev.target === capa) capa.classList.remove("abierta"); });
addEventListener("click", (ev) => {
  const a = ev.target.closest && ev.target.closest('a[href^="#"]');
  if (!a) return;
  const i = paginas.findIndex((p) => p.id === decodeURIComponent(a.getAttribute("href").slice(1)));
  if (i >= 0) { ev.preventDefault(); ir(i); capa.classList.remove("abierta"); }
});
addEventListener("keydown", (ev) => {
  if (ev.altKey || ev.ctrlKey || ev.metaKey || /^(INPUT|TEXTAREA|SELECT)$/.test(ev.target.tagName)) return;
  if (ev.key === "ArrowRight" || ev.key === "PageDown") { ev.preventDefault(); ir(actual + 1); }
  else if (ev.key === "ArrowLeft" || ev.key === "PageUp") { ev.preventDefault(); ir(actual - 1); }
  else if (ev.key === "Home") { ev.preventDefault(); ir(0); }
  else if (ev.key === "End") { ev.preventDefault(); ir(paginas.length - 1); }
  else if (ev.key === "Escape") capa.classList.remove("abierta");
});

ir(Math.max(0, porHash()), false);
"""

FOOTER = """<footer>
  <p>Chargeability Monitor &middot; corte del {corte} &middot; documento generado el {generado}.
  Los umbrales de alerta son provisionales. Fichero autocontenido: no carga nada de la red.</p>
</footer>"""


def e(texto: str) -> str:
    """Escapa, y deja pasar el único marcado que ponemos a mano: <b> para lo que de verdad importa."""
    return html.escape(str(texto)).replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>")


def imagen(capturas: Path, nombre: str) -> str:
    fichero = capturas / (nombre + ".png")
    if not fichero.exists():
        sys.exit(f"Falta la captura {fichero}. Lánzala con: node tools/revision/capturas.mjs")
    return "data:image/png;base64," + base64.b64encode(fichero.read_bytes()).decode("ascii")


def definiciones(pares) -> str:
    return "".join(f"<dt>{e(t)}</dt><dd>{e(d)}</dd>" for t, d in pares)


def figuras(tomas, titulo: str, capturas: Path) -> str:
    """Las capturas de un bloque. Dos tomas estrechas (el lateral y el móvil) van una al lado de la otra."""
    if not tomas:
        return ""
    salida = []
    for t in tomas:
        if t.startswith("09"):
            clase, pie = ' class="movil"', "En un teléfono, 390 &times; 844 px"
        elif t.startswith("10"):
            clase, pie = ' class="lateral"', "El lateral, de arriba abajo"
        elif t.startswith("11"):
            clase, pie = "", "De dónde sale una cifra, abierto en la pantalla"
        else:
            clase, pie = "", "1.440 &times; 900 px, lo que se ve sin desplazar"
        salida.append(
            '<figure{}><img alt="{}" src="{}"><figcaption>{}</figcaption></figure>'.format(
                clase, e(titulo), imagen(capturas, t), pie
            )
        )
    if len(salida) > 1:
        return '<div class="pareja">' + "".join(salida) + "</div>"
    return salida[0]


def main() -> None:
    hoy = date.today()
    por_defecto = FUERA / f"Revision-Chargeability-Monitor-{hoy.day}{CORTO[hoy.month - 1]}.html"
    cli = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    cli.add_argument("--capturas", default=str(FUERA / "revision-capturas"), help="carpeta con los PNG")
    cli.add_argument("--salida", default=str(por_defecto), help="el HTML que se escribe (fuera del repositorio)")
    cli.add_argument("--corte", default=None, help="por defecto, el de notas.json")
    opciones = cli.parse_args()

    salida = Path(opciones.salida).resolve()
    # La salida lleva cifras reales del corte: nunca dentro del repositorio.
    if RAIZ in salida.parents:
        sys.exit("La salida no puede estar dentro del repositorio (lleva cifras reales). Elige otra con --salida.")

    notas = json.loads((AQUI / "notas.json").read_text(encoding="utf-8"))
    corte = opciones.corte or notas["corte"]
    capturas = Path(opciones.capturas)
    proyecto, alcance, cambios = notas["proyecto"], notas["alcance"], notas["cambios"]
    generado = f"{hoy.day} de {MESES[hoy.month - 1]} de {hoy.year}"

    # === El índice: cuatro entradas, una por página ==============================================================
    entradas = [
        ("portada", "Qué es y hasta dónde llega", "Qué contesta y qué no permite el extracto."),
        ("cambios", "Lo que hemos cambiado y mejorado", "Siete cosas, con su antes y su ahora."),
        ("potencial", "Hasta dónde se puede llevar", "Lo que sale con los datos de hoy, lo que necesita otro extracto y lo que solo es decidir."),
        ("saber", "Lo que conviene saber antes de opinar", "Las decisiones que no son errores, y lo que sigue sin decidir."),
    ]
    indice = "".join(
        f'<li><a href="#{ident}"><span class="num">{n}</span>{e(titulo)}</a><span class="de">{e(de)}</span></li>'
        for n, (ident, titulo, de) in enumerate(entradas, 1)
    )

    # === Página 2: lo que hemos cambiado =========================================================================
    bloques = []
    for i, b in enumerate(cambios["bloques"], 1):
        # Con UNA captura, el texto y la foto van en dos columnas: así cada cambio es una franja, no una pantalla.
        # Sin captura, o con las dos estrechas (el lateral y el móvil), el bloque ocupa todo el ancho.
        dos_columnas = len(b["tomas"]) == 1
        texto = f"""<div class="antes"><span class="eti">Antes</span><p>{e(b['antes'])}</p></div>
    <div class="nuevo"><span class="eti">Ahora</span><p>{e(b['ahora'])}</p></div>
    <p class="importa">{e(b['importa'])}</p>
    <div class="pregunta"><p>{e(b['pregunta'])}</p></div>"""
        foto = figuras(b["tomas"], b["titulo"], capturas)
        dentro = f"<div>{texto}</div><div>{foto}</div>" if dos_columnas else texto + foto
        bloques.append(f"""
  <div class="bloque{' con-foto' if dos_columnas else ''}">
    <div class="cabecera"><h3>{i}. {e(b['titulo'])}</h3><span class="ruta">{e(b['donde'])}</span></div>
    {dentro}
  </div>""")

    # === Página 3: hasta dónde se puede llevar ===================================================================
    mejoras = "".join(
        f'<div class="grupo"><h3>{e(g["grupo"])}</h3><p class="nota">{e(g["nota"])}</p>'
        f'<dl>{definiciones(g["items"])}</dl></div>'
        for g in notas["mejoras"]
    )

    paginas = [
        ("cambios", "Lo que hemos cambiado", f"""
  <p class="eyebrow">Página 2 de 4</p>
  <div class="cabecera"><h2>Lo que hemos cambiado y mejorado</h2></div>
  <p>{e(cambios['nota'])}</p>
  {''.join(bloques)}
  <div class="caja">
    <p class="eyebrow">Y además</p>
    <dl>{definiciones(cambios['ademas'])}</dl>
  </div>"""),
        ("potencial", "Hasta dónde se puede llevar", f"""
  <p class="eyebrow">Página 3 de 4</p>
  <div class="cabecera"><h2>Hasta dónde se puede llevar</h2></div>
  <p>Ordenado por lo que hace falta para hacerlo, no por lo que apetece construir: media hoja de ruta de estas
  herramientas se cae porque el dato no existe, no por desarrollo.</p>
  {mejoras}"""),
        ("saber", "Lo que conviene saber", f"""
  <p class="eyebrow">Página 4 de 4</p>
  <div class="cabecera"><h2>Lo que conviene saber antes de opinar</h2></div>
  <p>Está decidido a propósito y se puede discutir, pero no es un descuido ni un fallo del portal.</p>
  <dl>{definiciones(notas['decisiones'])}</dl>
  <div class="caja">
    <p class="eyebrow">Y lo que sigue sin decidir</p>
    <p>Ninguna es un fallo: son decisiones que no me tocan a mí, y donde tu criterio vale más que el mío.</p>
    <dl>{definiciones(notas['dudas'])}</dl>
  </div>"""),
    ]

    cuerpo = "".join(
        f'<section class="pagina" id="{ident}" data-seccion="{e(seccion)}">{contenido}\n'
        + (FOOTER.format(corte=corte, generado=generado) if ident == "saber" else "")
        + "</section>\n"
        for ident, seccion, contenido in paginas
    )

    doc = f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Chargeability Monitor · explicado en cuatro páginas</title>
<meta name="description" content="Qué es el Chargeability Monitor, qué ha cambiado y hasta dónde se puede llevar, en cuatro páginas. Corte del {corte}.">
<style>{CSS}</style>
</head>
<body>
<div class="banda"><div class="marca">
  <span class="cuadro" aria-hidden="true">{MARCA_SVG}</span>
  <span><b>Chargeability Monitor</b><span class="sub">&gt; Accenture &middot; Iberia</span></span>
</div></div>

<div class="hoja">
<section class="pagina" id="portada" data-seccion="Qué es y hasta dónde llega">
<p class="eyebrow">Página 1 de 4</p>
<h1>Qué es, qué ha cambiado y hasta dónde se puede llevar</h1>
<p class="lede">{e(proyecto['lede'])}</p>

<div class="aviso">
  <p><b>Son dos ficheros y se complementan.</b> Este <b>explica</b>, en cuatro páginas. El otro,
  <b>Demo-Chargeability-Monitor</b>, <b>se toca</b>: lleva las pantallas de verdad, navegables, con el menú y los
  «Ver cálculo» funcionando.</p>
  <p><b>Son cifras reales</b> del corte del {corte}. Este fichero no sale de Accenture: por Teams, SharePoint o correo
  interno, y nada más.</p>
</div>

<dl>{definiciones(proyecto['parrafos'])}</dl>
<p style="margin-top:18px;color:var(--muted);font-size:14px">{e(proyecto['estado'])}</p>

<div class="cabecera" style="margin-top:34px"><h2>El alcance: qué contesta y qué no</h2></div>
<p>{e(alcance['nota'])}</p>
<div class="dos">
  <div class="si"><h4>Lo que contesta hoy</h4><dl>{definiciones(alcance['contesta'])}</dl></div>
  <div class="no"><h4>Lo que el extracto no permite</h4><dl>{definiciones(alcance['no_contesta'])}</dl></div>
</div>

<div class="caja">
  <p class="eyebrow">Las cuatro páginas</p>
  <p>Se pasan con los botones de abajo, con las <b>flechas del teclado</b> o desde aquí. Lo que más me sirve no es si
  está bonito, sino <b>dónde te pierdes</b> y qué te falta para usarlo en la reunión.</p>
  <ul class="indice">{indice}</ul>
</div>
</section>

{cuerpo}
</div>

<nav class="nav" aria-label="Páginas">
  <button id="ant" type="button">&lsaquo; Anterior</button>
  <span class="pos"></span>
  <button id="sig" type="button">Siguiente &rsaquo;</button>
  <span class="sec"></span>
  <button id="btn-indice" type="button">Índice</button>
</nav>

<div class="capa" id="indice" role="dialog" aria-label="Índice">
  <div class="caja">
    <button class="cerrar" type="button">Cerrar</button>
    <p class="eyebrow">Índice</p>
    <ul class="indice">{indice}</ul>
  </div>
</div>

<script>{JS}</script>
</body>
</html>
"""

    salida.write_text(doc, encoding="utf-8")
    print(f"{salida}  ({salida.stat().st_size / 1_048_576:.2f} MB) · {len(paginas) + 1} páginas")


if __name__ == "__main__":
    main()
