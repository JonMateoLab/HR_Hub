/**
 * Comprueba un fichero ya montado: que se abre solo, que no pide NADA a la red y que lo que promete funciona.
 * Vale para los dos: la demo navegable (demo.mjs) y el documento de fotos (montar.py).
 *
 * Uso:  node tools/revision/comprobar.mjs "C:\\...\\Demo-Chargeability-Monitor-25nov.html"
 */
import { stat } from "node:fs/promises";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const AQUI = path.dirname(fileURLToPath(import.meta.url));
const RAIZ = path.resolve(AQUI, "..", "..");
const FICHERO = process.argv[2];
if (!FICHERO) {
  console.error('Falta el fichero: node tools/revision/comprobar.mjs "C:\\ruta\\Demo-....html"');
  process.exit(1);
}
const tamano = (await stat(FICHERO)).size;

const { chromium } = await import(pathToFileURL(path.join(RAIZ, "frontend", "node_modules", "playwright", "index.mjs")).href);
const navegador = await chromium.launch();
const pagina = await navegador.newPage({ viewport: { width: 1440, height: 980 } });
const red = [];
const errores = [];
pagina.on("request", (r) => { if (!/^(file|data|about|blob):/.test(r.url())) red.push(r.url()); });
pagina.on("pageerror", (e) => errores.push(String(e)));
pagina.on("console", (m) => { if (m.type() === "error") errores.push(m.text()); });

await pagina.goto(pathToFileURL(FICHERO).href, { waitUntil: "networkidle" });
console.log(`${path.basename(FICHERO)} · ${(tamano / 1048576).toFixed(2)} MB`);
console.log("peticiones a la red:", red.length ? red.join(", ") : "ninguna (autocontenido)");
console.log("titulo:", await pagina.title());

const esDemo = (await pagina.locator(".demo-pantalla").count()) > 0;

if (esDemo) {
  await pagina.locator(".demo-capa.demo-abierta .demo-cerrar").click();
  const pantallas = await pagina.locator(".demo-pantalla").count();
  console.log("pantallas:", pantallas, "· visibles a la vez:", await pagina.locator(".demo-pantalla.demo-activa").count());
  console.log("fuentes incrustadas:", await pagina.evaluate(() => document.fonts.size),
    "· imagenes (deberian ser 0):", await pagina.evaluate(() => document.images.length));

  // el menu del portal navega de verdad (las secciones son dos bloques desde ADR-0049)
  await pagina.evaluate(() => { location.hash = "/chargeability"; });
  await pagina.waitForTimeout(200);
  const antes = await pagina.locator(".demo-activa").getAttribute("data-k");
  await pagina.locator('.demo-activa aside[aria-label="Navegacion"] a, .demo-activa aside[aria-label="Navegación"] a',
    { hasText: "Alertas" }).first().click();
  const despues = await pagina.locator(".demo-activa").getAttribute("data-k");
  console.log(`menu: ${antes} -> ${despues}`, despues === "/chargeability/alertas" ? "(navega)" : "(NO navega)");

  // y desde el area se vuelve al hub: la raiz tiene que estar capturada
  await pagina.evaluate(() => { location.hash = "/chargeability"; });
  await pagina.waitForTimeout(200);
  await pagina.locator('.demo-activa header a[href="/"]').first().click();
  const enHub = await pagina.locator(".demo-activa").getAttribute("data-k");
  console.log("vuelta al hub:", enHub, enHub === "/" ? "(el menu inicial)" : "(NO llega al hub)");

  // una fila de una tabla lleva a su pantalla
  await pagina.evaluate(() => { location.hash = "/chargeability/foco"; });
  await pagina.waitForTimeout(200);
  const fila = pagina.locator('.demo-activa a[href*="path="]').first();
  const destino = await fila.getAttribute("href");
  await fila.click();
  console.log("fila de tabla:", destino, "->", await pagina.locator(".demo-activa").getAttribute("data-k"));

  // «Ver calculo»: son <details> nativos, tienen que abrirse sin servidor
  await pagina.evaluate(() => { location.hash = "/chargeability/foco"; });
  await pagina.waitForTimeout(200);
  const calculos = await pagina.locator('.demo-activa details').count();
  const resumen = pagina.locator(".demo-activa details > summary").first();
  await resumen.click();
  const abierto = await pagina.locator(".demo-activa details").first().evaluate((d) => d.open && d.innerText.length);
  console.log("«Ver calculo» en esta pantalla:", calculos, "· se abre:", Boolean(abierto), "· con", abierto, "caracteres dentro");

  // lo que no puede funcionar, lo dice
  await pagina.locator(".demo-activa select").first().click({ force: true });
  await pagina.waitForTimeout(150);
  console.log("al tocar un filtro:", (await pagina.locator("#demo-aviso").innerText()).slice(0, 80));

  // el indice
  await pagina.locator("#demo-boton-indice").click();
  console.log("indice:", await pagina.locator("#demo-indice li a").count(), "entradas en",
    await pagina.locator("#demo-indice .demo-grupo").count(), "grupos");
  await pagina.locator("#demo-indice .demo-cerrar").click();

  const fuente = await pagina.evaluate(() => document.documentElement.innerHTML);

  // ninguna unidad oculta, en ningun sitio
  for (const oculta of ["Commercial", "Strategy & Consulting", "Strategy &amp; Consulting"]) {
    if (fuente.includes(oculta)) console.log(`  !! APARECE «${oculta}»`);
  }
  console.log("unidades que no se publican: no aparecen");

  // la demo es SOLO la demo: el marco de la revision (preguntas, dudas, como comentarlo) vive en el otro fichero
  const marco = ["Qué te pregunto", "Lo que te pregunto", "qué está mal", "Cómo comentarlo", "sin decidir"]
    .filter((t) => fuente.includes(t));
  console.log("marco de revision en la demo:", marco.length ? "APARECE: " + marco.join(", ") : "ninguno");
} else {
  const imgs = await pagina.evaluate(() => [...document.images].map((i) => i.complete && i.naturalWidth > 0));
  console.log("imagenes:", imgs.length, "· todas cargadas:", imgs.every(Boolean));

  // tampoco aqui se nombra una unidad que no se publica (el texto lo escribimos a mano: es donde puede colarse)
  const fuente = await pagina.evaluate(() => document.documentElement.innerHTML);
  for (const oculta of ["Commercial", "Strategy & Consulting", "Strategy &amp; Consulting"]) {
    if (fuente.includes(oculta)) console.log(`  !! APARECE «${oculta}»`);
  }
  console.log("unidades que no se publican: no aparecen");
  // el documento es ejecutivo: cuatro paginas como mucho (ADR-0048 §7). Si crece, se resume, no se parte en mas.
  const total = await pagina.locator("section.pagina").count();
  console.log("paginas:", total, total > 4 ? "DEMASIADAS: el documento es ejecutivo, 4 como mucho" : "(el tope son 4)",
    "· visibles a la vez:", await pagina.locator("section.pagina:visible").count(),
    "· preguntas:", await pagina.locator(".pregunta").count());

  // el navegador: boton, teclado e indice
  console.log("empieza en:", await pagina.locator(".nav .pos").innerText(),
    "· anterior deshabilitado:", await pagina.locator("#ant").isDisabled());
  await pagina.locator("#sig").click();
  console.log("tras «Siguiente»:", await pagina.locator(".nav .pos").innerText(),
    "·", await pagina.locator(".nav .sec").innerText());
  await pagina.keyboard.press("ArrowRight");
  console.log("tras la flecha derecha:", await pagina.locator(".nav .pos").innerText(),
    "·", await pagina.locator(".nav .sec").innerText());
  await pagina.locator("#btn-indice").click();
  console.log("indice:", await pagina.locator("#indice li a").count(), "entradas");
  await pagina.locator('#indice a[href="#portada"]').click();
  console.log("salto desde el indice a la primera:", await pagina.locator(".nav .pos").innerText(),
    "· la pagina activa es", await pagina.locator("section.pagina.activa").getAttribute("id"));
  await pagina.keyboard.press("End");
  console.log("tras «End»:", await pagina.locator(".nav .pos").innerText(),
    "· siguiente deshabilitado:", await pagina.locator("#sig").isDisabled());

  // sin JavaScript tiene que seguir siendo un documento entero (visores raros, imprimir a PDF)
  const crudo = await navegador.newContext({ javaScriptEnabled: false });
  const sinJs = await crudo.newPage();
  await sinJs.goto(pathToFileURL(FICHERO).href, { waitUntil: "load" });
  console.log("sin JavaScript: paginas visibles",
    await sinJs.locator("section.pagina:visible").count(), "de", await sinJs.locator("section.pagina").count(),
    "· navegador oculto:", !(await sinJs.locator(".nav").isVisible()));
  await crudo.close();
}

console.log("alto de la pagina:", await pagina.evaluate(() => Math.round(document.body.scrollHeight)), "px");
console.log(errores.length ? "ERRORES: " + errores.slice(0, 5).join(" | ") : "sin errores de consola");
await navegador.close();
