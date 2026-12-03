/**
 * Capturas del portal tal y como se ve en un portatil (1440x900), para el documento de fotos (montar.py).
 * La demo navegable (demo.mjs) no las necesita: esa lleva el DOM de verdad.
 *
 * Uso (con el portal arrancado en :3001):
 *     node tools/revision/capturas.mjs
 *     node tools/revision/capturas.mjs --base http://localhost:3001 --salida "C:\\ruta\\capturas"
 *
 * Las capturas llevan cifras reales: por defecto van FUERA del repositorio, a ../revision-capturas/.
 */
import { mkdir } from "node:fs/promises";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const AQUI = path.dirname(fileURLToPath(import.meta.url));
const RAIZ = path.resolve(AQUI, "..", "..");

const args = new Map();
for (let i = 2; i < process.argv.length; i += 2) args.set(process.argv[i].replace(/^--/, ""), process.argv[i + 1]);
const BASE = args.get("base") ?? "http://localhost:3001";
const SALIDA = path.resolve(args.get("salida") ?? path.join(RAIZ, "..", "revision-capturas"));
if (!path.relative(RAIZ, SALIDA).startsWith("..")) {
  console.error("Las capturas no pueden ir dentro del repositorio (llevan cifras reales). Elige otra con --salida.");
  process.exit(1);
}
await mkdir(SALIDA, { recursive: true });

// cada toma: fichero, url y donde mirar (null = arriba del todo, un numero = pixeles, un texto = ese bloque)
// Son las que usa el documento de cuatro paginas: una por bloque y ninguna de relleno. Las pantallas que no salen
// aqui se miran en la demo navegable, que las lleva todas.
// El portal es un area del hub (ADR-0049): sus rutas cuelgan de /chargeability.
const AREA = "/chargeability";
const c = (p = "") => AREA + p;

const TOMAS = [
  ["01-resumen-a", c(), null],
  ["02-foco-a", c("/foco"), null],
  ["04-horas-a", c("/horas?cat=S%26U"), null],
  ["05-analisis-a", c("/analisis"), null],
];

const { chromium } = await import(pathToFileURL(path.join(RAIZ, "frontend", "node_modules", "playwright", "index.mjs")).href);
const navegador = await chromium.launch();
const pagina = await navegador.newPage({ viewport: { width: 1440, height: 900 } });
const fallos = [];
pagina.on("pageerror", (e) => fallos.push(String(e)));

for (const [nombre, url, donde] of TOMAS) {
  await pagina.goto(BASE + url, { waitUntil: "networkidle" });
  if (typeof donde === "number") await pagina.evaluate((y) => window.scrollTo(0, y), donde);
  else if (typeof donde === "string") {
    const hay = await pagina.evaluate((txt) => {
      const h = [...document.querySelectorAll("main h2")].find((e) => e.textContent.toLowerCase().includes(txt));
      if (!h) return false;
      window.scrollTo(0, h.getBoundingClientRect().top + window.scrollY - 90);
      return true;
    }, donde);
    if (!hay) console.log(`  !! no encuentro «${donde}» en ${url}`);
  }
  await pagina.waitForTimeout(250);
  await pagina.screenshot({ path: path.join(SALIDA, nombre + ".png") });
  console.log(nombre.padEnd(22), url);
}

// el lateral entero: la banda de marca, el perimetro y las cuatro familias de pildora (ADR-0047)
await pagina.goto(BASE + c("/foco?path=Supply+Chain+and+Engineering&country=Spain"), { waitUntil: "networkidle" });
await pagina.waitForTimeout(250);
await pagina.locator('aside[aria-label="Navegación"]').screenshot({ path: path.join(SALIDA, "10-lateral.png") });
console.log("10-lateral".padEnd(22), "el lateral, de arriba abajo");

// un «Ver calculo» abierto: la evidencia de una cifra, que es la mitad del producto
await pagina.goto(BASE + c("/foco"), { waitUntil: "networkidle" });
const detalle = pagina.locator("main details").first();
await detalle.locator("summary").click();
await pagina.waitForTimeout(250);
await detalle.scrollIntoViewIfNeeded();
await pagina.waitForTimeout(150);
const caja = await detalle.boundingBox();
await pagina.screenshot({
  path: path.join(SALIDA, "11-calculo.png"),
  clip: {
    x: Math.max(0, caja.x - 20), y: Math.max(0, caja.y - 20),
    width: Math.min(1440 - Math.max(0, caja.x - 20), caja.width + 40),
    height: Math.min(900 - Math.max(0, caja.y - 20), caja.height + 40),
  },
});
console.log("11-calculo".padEnd(22), "de donde sale una cifra");

// el movil, para enseñar que el panel va detras de las cifras (ADR-0047 §7)
await pagina.setViewportSize({ width: 390, height: 844 });
await pagina.goto(BASE + c("/foco"), { waitUntil: "networkidle" });
await pagina.waitForTimeout(400);
await pagina.screenshot({ path: path.join(SALIDA, "09-movil.png") });
console.log("09-movil".padEnd(22), "/foco @390");

console.log(fallos.length ? "ERRORES: " + fallos.join(" | ") : "sin errores de pagina");
console.log(SALIDA);
await navegador.close();
