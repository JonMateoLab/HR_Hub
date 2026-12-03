/**
 * Monta una REPLICA NAVEGABLE del portal en un solo fichero HTML, para que un compañero lo abra con doble clic
 * y pueda clicar por las pantallas sin instalarse nada.
 *
 * No es una maqueta ni un dibujo: es el DOM real de cada pantalla, con la hoja de estilos del portal y las fuentes
 * incrustadas. Las cifras son las que calculó el motor en el corte, no hay ninguna escrita a mano aquí.
 * Lo que no puede funcionar sin servidor (filtros, «Ver cálculo», escribir una pregunta) se intercepta y lo dice.
 *
 * Uso (con el portal arrancado en :3001):
 *     node tools/revision/demo.mjs
 *     node tools/revision/demo.mjs --base http://localhost:3001 --salida "C:\\ruta\\Demo.html"
 *
 * TRACE: ADR-0047 (el armazón y la marca), tools/revision/LEEME.md
 */
import { readFile, writeFile } from "node:fs/promises";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const AQUI = path.dirname(fileURLToPath(import.meta.url));
const RAIZ = path.resolve(AQUI, "..", ".."); // cargable-monitor/
const FUERA = path.resolve(RAIZ, ".."); // la carpeta con los extractos: fuera de git, que es donde va la salida

const args = new Map();
for (let i = 2; i < process.argv.length; i += 2) args.set(process.argv[i].replace(/^--/, ""), process.argv[i + 1]);
const BASE = args.get("base") ?? "http://localhost:3001";
const MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
const hoy = new Date();
const SALIDA = args.get("salida")
  ?? path.join(FUERA, `Demo-Chargeability-Monitor-${hoy.getDate()}${MESES[hoy.getMonth()]}.html`);

// La salida lleva cifras reales del corte: nunca dentro del repositorio.
if (!path.relative(RAIZ, path.resolve(SALIDA)).startsWith("..")) {
  console.error("La salida no puede estar dentro del repositorio (lleva cifras reales). Elige otra con --salida.");
  process.exit(1);
}

const notas = JSON.parse(await readFile(path.join(AQUI, "notas.json"), "utf8"));

/**
 * Las pantallas que se capturan, agrupadas como en el menú del portal. La URL es tal y como la escribe el portal en
 * sus propios enlaces, para que al clicar coincida.
 * Las unidades son las que ofrece el portal: las que no se publican tampoco salen aquí.
 */
const UNIDADES = [
  "Digital+Core", "Industry+and+Enterprise", "Song", "Supply+Chain+and+Engineering", "Cybersecurity",
  "Finance", "Talent", "Client+Groups", "Leadership+%26+Operations",
];
const CATEGORIAS = [["BD", "Desarrollo de negocio"], ["MD%26I", "Formación e iniciativas"], ["M%26O", "Gestión"],
  ["S%26U", "Suspendido y sin asignar"], ["PD%26R", "Desarrollo profesional"], ["Ausencia", "Ausencia"]];

/**
 * El portal es un área del hub (ADR-0049): sus rutas cuelgan de `/chargeability`, y la raíz es el menú inicial. Las
 * claves de la demo son las rutas ABSOLUTAS, las mismas que el portal escribe en sus enlaces, para que al clicar
 * dentro de una pantalla congelada se encuentre su destino.
 */
const AREA = "/chargeability";
const c = (p = "") => AREA + p;

const GRUPOS = [
  ["El hub", [
    ["/", "El menú inicial: las áreas de RR. HH."],
  ]],
  ["Resumen", [
    [c(), "Iberia entera"],
    [c("/?country=Spain"), "Solo España"],
    [c("/?path=Supply+Chain+and+Engineering"), "Una unidad de servicio"],  // el perimetro compartido (ADR-0050)
    [c("/?path=Supply+Chain+and+Engineering&level=Manager"), "Una unidad y un nivel a la vez"],
  ]],
  ["Foco", [
    [c("/foco"), "El arranque: por unidad"],
    [c("/foco?by=level"), "Desglosado por nivel"],
    [c("/foco?by=country"), "Por país"],
    [c("/foco?by=mgmt_level"), "Por Management Level"],
    [c("/foco?by=job_family"), "Por job family"],
    [c("/foco?by=industry"), "Por industria"],
    ...UNIDADES.map((u) => [c(`/foco?path=${u}`), `Dentro de ${decodeURIComponent(u.replace(/\+/g, " "))}`]),
    [c("/foco?path=Supply+Chain+and+Engineering&country=Spain"), "Una unidad y un país a la vez"],
    [c("/foco?path=SPP+Global+Capability+Centers&by=level"), "Un centro de capacidad, por nivel"],
    [c("/foco?by=country&level=Manager"), "Solo Manager, por país"],
  ]],
  ["Dónde están esas horas", CATEGORIAS.map(([cat, t]) => [c(`/horas?cat=${cat}`), t])
    .concat([[c("/horas?cat=S%26U&path=Supply+Chain+and+Engineering"), "Suspendido dentro de una unidad"]])],
  ["Explorar", [
    [c("/explorar"), "El árbol de la organización"],
    ...UNIDADES.map((u) => [c(`/explorar?path=${u}`), `El árbol dentro de ${decodeURIComponent(u.replace(/\+/g, " "))}`]),
    [c("/explorar?view=level"), "Por nivel"],
    [c("/explorar?view=country"), "Por país"],
    [c("/explorar?view=mgmt_level"), "Por Management Level"],
    [c("/explorar?view=job_family"), "Por job family"],
    [c("/explorar?view=industry"), "Por industria"],
  ]],
  ["Las otras pantallas", [
    [c("/analisis"), "Análisis: los cinco cortes a la vez"],
    [c("/alertas"), "Alertas"],
    [c("/evolucion"), "Evolución"],
    [c("/ask"), "Consulta"],
    [c("/calidad"), "Calidad del fichero"],
    [c("/cargar"), "Cargar un corte"],
  ]],
];

/** La misma clave para dos URL que enseñan lo mismo: así un enlace del portal encuentra su pantalla capturada. */
const DEFECTOS = { period: "PTD", by: "org" };
function clave(href) {
  const u = new URL(href, "http://d");
  const pares = [...u.searchParams.entries()].filter(([k, v]) => DEFECTOS[k] !== v);
  pares.sort(([a], [b]) => (a < b ? -1 : 1));
  const q = pares.map(([k, v]) => `${k}=${v}`).join("&");
  return u.pathname.replace(/\/$/, "") + (q ? "?" + q : "") || "/";
}

const { chromium } = await import(pathToFileURL(path.join(RAIZ, "frontend", "node_modules", "playwright", "index.mjs")).href);
const navegador = await chromium.launch();
const pagina = await navegador.newPage({ viewport: { width: 1440, height: 980 } });
const fallos = [];
pagina.on("pageerror", (e) => fallos.push(String(e)));

// --- la hoja de estilos del portal, una sola vez, con las fuentes dentro ------------------------------------------
await pagina.goto(BASE + c("/foco"), { waitUntil: "networkidle" });
let css = await pagina.evaluate(async () => {
  const hojas = [...document.querySelectorAll('link[rel="stylesheet"]')].map((l) => l.href);
  const sueltos = [...document.querySelectorAll("style")].map((s) => s.textContent);
  const texto = [];
  for (const h of hojas) texto.push(await (await fetch(h)).text());
  return texto.concat(sueltos).join("\n");
});
const fuentes = [...new Set(css.match(/url\((\/_next\/static\/media\/[^)]+)\)/g) || [])];
for (const ref of fuentes) {
  const ruta = ref.slice(4, -1);
  const datos = await pagina.evaluate(async (r) => {
    const b = new Uint8Array(await (await fetch(r)).arrayBuffer());
    let s = "";
    for (const x of b) s += String.fromCharCode(x);
    return btoa(s);
  }, ruta);
  const tipo = ruta.endsWith(".woff2") ? "font/woff2" : "application/octet-stream";
  css = css.split(ref).join(`url(data:${tipo};base64,${datos})`);
}
console.log(`estilos: ${(css.length / 1024).toFixed(0)} KB con ${fuentes.length} fuente(s) incrustada(s)`);

// --- cada pantalla: el DOM real, sin los guiones ------------------------------------------------------------------
const SERIALIZAR = () => {
  // Lo que React guarda como propiedad y no como atributo no sobrevive al innerHTML: hay que fijarlo a mano.
  for (const s of document.querySelectorAll("select")) {
    for (const o of s.options) o.toggleAttribute("selected", o.selected);
  }
  for (const i of document.querySelectorAll("input")) {
    if (i.type === "checkbox" || i.type === "radio") i.toggleAttribute("checked", i.checked);
    else if (i.value) i.setAttribute("value", i.value);
  }
  for (const t of document.querySelectorAll("textarea")) t.textContent = t.value;
  const copia = document.body.cloneNode(true);
  for (const s of copia.querySelectorAll("script, template, link, noscript")) s.remove();
  return { html: copia.innerHTML, clase: document.body.className, titulo: document.title };
};

const pantallas = [];
let total = 0;
for (const [grupo, filas] of GRUPOS) {
  for (const [url, titulo] of filas) {
    await pagina.goto(BASE + url, { waitUntil: "networkidle" });
    const k = clave(url);
    await pagina.waitForTimeout(150);
    const { html, clase, titulo: tituloPagina } = await pagina.evaluate(SERIALIZAR);
    pantallas.push({ k, url, grupo, titulo, html, clase, tituloPagina });
    total += html.length;
    console.log(`  ${k.padEnd(58)} ${(html.length / 1024).toFixed(0).padStart(4)} KB  ${titulo}`);
  }
}
const claseCuerpo = pantallas[0].clase;
console.log(`${pantallas.length} pantallas · ${(total / 1024 / 1024).toFixed(2)} MB de HTML`);
await navegador.close();
if (fallos.length) console.log("ERRORES DE PÁGINA: " + fallos.slice(0, 5).join(" | "));

// --- el armazón de la demo -----------------------------------------------------------------------------------------
const esc = (t) => String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

const indice = GRUPOS.map(([grupo]) => {
  const filas = pantallas.filter((p) => p.grupo === grupo)
    .map((p) => `<li><a href="#${esc(p.k)}">${esc(p.titulo)}</a></li>`).join("");
  return `<div class="demo-grupo"><h3>${esc(grupo)}</h3><ul>${filas}</ul></div>`;
}).join("");

const CSS_DEMO = `
.demo-pantalla{display:none}
.demo-pantalla.demo-activa{display:block;padding-bottom:58px}
.demo-barra,.demo-capa,.demo-aviso{font-family:system-ui,"Segoe UI",sans-serif;font-size:13.5px;
  line-height:1.5;color:#1A1A1A;box-sizing:border-box}
/* Abajo a la derecha, donde es menos probable que tape una cifra; en un movil, centrada y con las palabras cortas. */
.demo-barra{position:fixed;right:16px;bottom:14px;z-index:2147483000;display:flex;white-space:nowrap;
  align-items:center;gap:10px;background:#460073;color:#fff;border-radius:999px;padding:7px 9px 7px 16px;
  box-shadow:0 6px 24px rgba(0,0,0,.28)}
.demo-corto{display:none}
@media (max-width:860px){
  .demo-barra{left:50%;right:auto;transform:translateX(-50%);gap:6px;padding:6px 7px 6px 12px}
  .demo-corte,.demo-sep,.demo-largo{display:none}
  .demo-corto{display:inline}
}
.demo-barra b{font-weight:600;letter-spacing:.04em;font-size:11.5px;text-transform:uppercase}
.demo-barra .demo-sep{opacity:.55}
.demo-barra button{font:inherit;font-size:12.5px;cursor:pointer;border:0;border-radius:999px;padding:5px 12px;
  background:rgba(255,255,255,.16);color:#fff}
.demo-barra button:hover{background:rgba(255,255,255,.3)}
.demo-barra button[aria-pressed="true"]{background:#fff;color:#460073;font-weight:600}
.demo-capa{position:fixed;inset:0;z-index:2147483001;background:rgba(26,26,26,.55);display:none;
  overflow:auto;padding:40px 20px}
.demo-capa.demo-abierta{display:block}
.demo-caja{background:#fff;border-radius:16px;max-width:760px;margin:0 auto;padding:26px 30px 30px;
  box-shadow:0 20px 60px rgba(0,0,0,.3)}
.demo-caja h2{font-size:21px;margin:0 0 4px;letter-spacing:-.01em}
.demo-caja h3{font-size:12px;text-transform:uppercase;letter-spacing:.09em;color:#460073;margin:18px 0 6px}
.demo-caja p{margin:0 0 10px;max-width:68ch}
.demo-caja ul{list-style:none;margin:0;padding:0;columns:2;column-gap:28px}
.demo-caja li{margin:0 0 4px;break-inside:avoid}
.demo-caja a{color:#1A1A1A;text-decoration:none;border-bottom:1px solid #D4D4D0}
.demo-caja a:hover{border-color:#A100FF;color:#460073}
.demo-caja dt{font-weight:600;margin-top:12px}
.demo-caja dd{margin:2px 0 0;color:#3a3a40;max-width:68ch}
.demo-cerrar{float:right;border:0;background:#F1F1EF;border-radius:8px;padding:6px 12px;cursor:pointer;font:inherit}
.demo-aviso{position:fixed;left:50%;transform:translateX(-50%);bottom:64px;z-index:2147483002;background:#1A1A1A;
  color:#fff;border-radius:10px;padding:10px 16px;max-width:460px;opacity:0;transition:opacity .18s;pointer-events:none}
.demo-aviso.demo-visible{opacity:1}
@media print{.demo-barra,.demo-capa,.demo-aviso{display:none!important}}
`;

const JS = `
const DEFECTOS = ${JSON.stringify(DEFECTOS)};
function clave(href){
  const u = new URL(href, "http://d");
  const p = [...u.searchParams.entries()].filter(([k,v]) => DEFECTOS[k] !== v);
  p.sort(([a],[b]) => a < b ? -1 : 1);
  const q = p.map(([k,v]) => k + "=" + v).join("&");
  return (u.pathname.replace(/\\/$/, "") + (q ? "?" + q : "")) || "/";
}
const pantallas = new Map([...document.querySelectorAll(".demo-pantalla")].map((e) => [e.dataset.k, e]));
const aviso = document.getElementById("demo-aviso");
let temporizador;
function decir(texto){
  aviso.textContent = texto;
  aviso.classList.add("demo-visible");
  clearTimeout(temporizador);
  temporizador = setTimeout(() => aviso.classList.remove("demo-visible"), 4200);
}
function ir(k, empujar){
  const destino = pantallas.get(k) || pantallas.get(clave(k));
  if (!destino) return false;
  for (const e of pantallas.values()) e.classList.remove("demo-activa");
  destino.classList.add("demo-activa");
  document.title = (destino.dataset.titulo || "Chargeability Monitor") + " · demo";
  colocarPanel(destino);
  if (empujar !== false) history.replaceState(null, "", "#" + destino.dataset.k);
  window.scrollTo(0, 0);
  return true;
}
// El portal muda el panel de la pagina segun el ancho: columna desde 64rem, detras de las cifras en un movil
// (ADR-0047 §7). Aqui no hay React que lo decida, asi que lo hacemos a mano sobre el mismo corte.
const ANCHO = matchMedia("(min-width: 64rem)");
function colocarPanel(pantalla){
  const columna = pantalla.querySelector("#panel-lateral");
  const movil = pantalla.querySelector("#panel-lateral-movil");
  if (!columna || !movil) return;
  const origen = ANCHO.matches ? movil : columna;
  const destino = ANCHO.matches ? columna : movil;
  while (origen.firstChild) destino.appendChild(origen.firstChild);
}
ANCHO.addEventListener("change", () => {
  const activa = document.querySelector(".demo-pantalla.demo-activa");
  if (activa) colocarPanel(activa);
});
addEventListener("hashchange", () => ir(decodeURIComponent(location.hash.slice(1)), false));
// Un clic en cualquier enlace del portal: si la pantalla está capturada, se abre; si no, lo decimos.
addEventListener("click", (ev) => {
  const a = ev.target.closest && ev.target.closest("a[href]");
  if (a) {
    const href = a.getAttribute("href");
    if (href.startsWith("#demo-") || a.closest(".demo-caja") || a.closest(".demo-barra")) return;
    if (href.startsWith("/")) {
      ev.preventDefault();
      if (!ir(clave(href), true)) decir("Esa pantalla no está en la demo. En «Índice» tienes las " + pantallas.size + " que sí.");
      cerrarCapas();
      return;
    }
    if (href.startsWith("#")) { ev.preventDefault(); decir("Los saltos dentro de la página no van en la demo: baja con la rueda."); }
    return;
  }
  const b = ev.target.closest && ev.target.closest("button, select, input, textarea, [role='button']");
  if (b && !b.closest(".demo-barra") && !b.closest(".demo-caja")) {
    ev.preventDefault();
    ev.stopPropagation();
    if (b.tagName === "SELECT") decir("Los filtros no se pueden cambiar sin el portal. Lo que sí hay: el menú, las tablas, el índice y «Ver cálculo».");
    else decir("Esto no funciona en la demo, no hay servidor detrás. Clica el menú, las filas de las tablas o «Ver cálculo».");
  }
}, true);
addEventListener("mousedown", (ev) => {
  const s = ev.target.closest && ev.target.closest("select, input, textarea");
  if (s && !s.closest(".demo-caja")) ev.preventDefault();
}, true);
addEventListener("keydown", (ev) => { if (ev.key === "Escape") cerrarCapas(); });

function cerrarCapas(){
  for (const id of ["demo-indice", "demo-portada"]) document.getElementById(id).classList.remove("demo-abierta");
}
function alternar(id, boton){
  const e = document.getElementById(id);
  const abierto = e.classList.toggle("demo-abierta");
  if (boton) boton.setAttribute("aria-pressed", String(abierto));
}
document.getElementById("demo-boton-indice").onclick = () => alternar("demo-indice");
document.getElementById("demo-boton-ayuda").onclick = () => alternar("demo-portada");
for (const e of document.querySelectorAll(".demo-capa")) {
  e.addEventListener("click", (ev) => { if (ev.target === e) cerrarCapas(); });
}
for (const b of document.querySelectorAll(".demo-cerrar")) b.onclick = cerrarCapas;

if (!ir(decodeURIComponent(location.hash.slice(1)), false)) ir("/", false);
if (!location.hash) document.getElementById("demo-portada").classList.add("demo-abierta");
`;

const cuerpo = pantallas.map((p) =>
  `<div class="demo-pantalla" data-k="${esc(p.k)}" data-titulo="${esc(p.tituloPagina)}">${p.html}</div>`).join("\n");

const doc = `<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Chargeability Monitor · demo navegable</title>
<meta name="description" content="Replica navegable del Chargeability Monitor, corte del ${esc(notas.corte)}. Un solo fichero, sin red.">
<style>${css}</style>
<style>${CSS_DEMO}</style>
</head>
<body class="${esc(claseCuerpo)}">
${cuerpo}

<div class="demo-barra">
  <b>Demo</b><span class="demo-sep">·</span><span class="demo-corte">corte del ${esc(notas.corte)}</span>
  <button id="demo-boton-indice" type="button">Índice</button>
  <button id="demo-boton-ayuda" type="button">
    <span class="demo-largo">Qué es esto</span><span class="demo-corto">Ayuda</span>
  </button>
</div>

<div class="demo-aviso" id="demo-aviso" role="status" aria-live="polite"></div>

<div class="demo-capa" id="demo-indice" role="dialog" aria-label="Índice de pantallas">
  <div class="demo-caja">
    <button class="demo-cerrar" type="button">Cerrar</button>
    <h2>Las ${pantallas.length} pantallas que hay aquí</h2>
    <p>También puedes clicar el menú del portal y las filas de las tablas: llevan donde llevarían de verdad.</p>
    ${indice}
  </div>
</div>

<div class="demo-capa" id="demo-portada" role="dialog" aria-label="Qué es esto">
  <div class="demo-caja">
    <button class="demo-cerrar" type="button">Empezar</button>
    <h2>Chargeability Monitor &middot; Iberia</h2>
    <p>Un portal local que lee el extracto quincenal de Detalle Cargable y contesta las preguntas de la reunión de
    cargabilidad: quién está por debajo, de qué está hecho ese déficit y dónde están esas horas. Todas las cifras las
    calcula un motor determinista y cada una enseña de dónde sale; <b>no hay ningún modelo de lenguaje detrás de ningún
    número</b>.</p>
    <h3>Qué es este fichero</h3>
    <p>Las pantallas de verdad del corte del ${esc(notas.corte)}, congeladas en un solo HTML: no hay servidor detrás.
    <b>Sí funciona</b> el menú, el índice, los enlaces de las tablas y —lo que más importa— <b>«Ver cálculo»</b>: cada
    cifra abre de dónde sale, con su fórmula, su numerador, su denominador y las filas del Excel que se han sumado.
    <b>No funciona</b> cambiar un filtro con los desplegables ni escribir una pregunta en Consulta: si lo intentas, te
    lo dirá abajo.</p>
    <h3>Por dónde empezar</h3>
    <p><b>Foco</b> es el recorrido de una reunión: eliges una unidad, bajas al nivel y de ahí al detalle, sin perder los
    filtros. En <b>«Índice»</b> están las ${pantallas.length} pantallas, agrupadas como el menú del portal.</p>
    <h3>Son cifras reales</h3>
    <p>Este fichero no sale de Accenture: por Teams, SharePoint o correo interno, y nada más.</p>
  </div>
</div>

<script>${JS}</script>
</body>
</html>
`;

await writeFile(SALIDA, doc, "utf8");
console.log(`\n${SALIDA}  (${(Buffer.byteLength(doc) / 1048576).toFixed(2)} MB)`);
