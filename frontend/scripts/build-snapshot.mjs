/**
 * Compila la copia congelada del portal y la deja lista para un host que la sirve BAJO UN PREFIJO
 * (Tile la pone en /view/<slug>/ y mete un <base href> ahí).
 *
 * Por qué hace falta un comando y no basta `next build`:
 *
 *  1. Las direcciones tienen que ser relativas, no absolutas de raíz. Las absolutas que van escritas en
 *     el HTML las reescribe el host; las que Next lleva dentro de su propio payload son cadenas de
 *     JavaScript y no las puede reescribir nadie: salen a la raíz, no hay nada allí, y cuando la que
 *     falla es el código de la pantalla React sustituye la página por «Application error» (ADR-0060).
 *     De eso se encarga `assetPrefix: "."` en next.config.mjs.
 *
 *  2. Pero una dirección relativa dentro de un CSS NO se resuelve contra el <base>, sino contra el
 *     propio CSS. Next escribe ahí `url(_next/static/media/…)`, que desde `_next/static/css/` apunta a
 *     `_next/static/css/_next/static/media/…` y no existe: la tipografía de la casa se cae y el portal
 *     sale con la fuente del sistema. Aquí se corrige a `url(../media/…)`, que es lo que el navegador
 *     resuelve bien esté la copia donde esté.
 *
 *  3. Y se comprueba, porque los dos fallos de arriba no se ven al abrirla en la raíz: ahí las rutas
 *     absolutas aciertan por casualidad. Si algo vuelve a escaparse, este comando falla.
 *
 * Uso:  node scripts/build-snapshot.mjs [--dist .next-snapshot]
 * Deja la copia dentro de esa carpeta. Las respuestas grabadas del motor (`public/snapshot/`, las
 * escribe `backend/scripts/snapshot.py`) se copian solas al compilar.
 */
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import process from "node:process";

const root = path.resolve(import.meta.dirname, "..");
const argDist = process.argv.indexOf("--dist");
const dist = argDist > -1 ? process.argv[argDist + 1] : ".next-snapshot";
const out = path.join(root, dist);

// Nunca .next: un `next start` levantado se queda con los manifiestos del build anterior en memoria y
// renovarle la carpeta por debajo le rompe las pantallas que cargan su código bajo demanda (ADR-0060).
if (dist === ".next") {
  throw new Error("La copia congelada no se compila en .next: elige otra carpeta (--dist .next-snapshot).");
}

fs.rmSync(out, { recursive: true, force: true });
console.log(`compilando la copia congelada en ${dist}/ …`);
// se llama al binario de Next directamente (no `npx`) para no depender del shell del sistema
execFileSync(process.execPath, [path.join(root, "node_modules", "next", "dist", "bin", "next"), "build"], {
  cwd: root,
  stdio: "inherit",
  env: { ...process.env, NEXT_PUBLIC_SNAPSHOT: "1", NEXT_DIST_DIR: dist },
});

// --- 2. las tipografías del CSS, relativas al propio CSS ---------------------------------------
const cssDir = path.join(out, "_next", "static", "css");
let arregladas = 0;
for (const name of fs.readdirSync(cssDir).filter((f) => f.endsWith(".css"))) {
  const file = path.join(cssDir, name);
  const before = fs.readFileSync(file, "utf8");
  const after = before.replaceAll("url(_next/static/media/", "url(../media/");
  if (after !== before) {
    fs.writeFileSync(file, after);
    arregladas += 1;
  }
}
console.log(`tipografías: ${arregladas} hoja(s) de estilo corregida(s)`);

// --- 2b. el icono de la pestaña --------------------------------------------------------------
// Next lo escribe como `/icon.svg?<hash>` dentro del payload, o sea en una cadena de JavaScript que el
// host no puede reescribir. No tira ninguna pantalla —es el icono de la pestaña—, pero se ve.
const htmls = [];
(function recorrer(dir) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) recorrer(p);
    else if (e.name.endsWith(".html")) htmls.push(p);
  }
})(out);

let iconos = 0;
for (const file of htmls) {
  const before = fs.readFileSync(file, "utf8");
  const after = before.replaceAll('"/icon.svg', '"./icon.svg').replaceAll('\\"/icon.svg', '\\"./icon.svg');
  if (after !== before) {
    fs.writeFileSync(file, after);
    iconos += 1;
  }
}
console.log(`icono de la pestaña: ${iconos} página(s) corregida(s)`);

// --- 3. comprobaciones: nada puede apuntar a la raíz del host -----------------------------------
const problemas = [];

for (const name of fs.readdirSync(cssDir).filter((f) => f.endsWith(".css"))) {
  const css = fs.readFileSync(path.join(cssDir, name), "utf8");
  for (const [, url] of css.matchAll(/url\(([^)]*)\)/g)) {
    const limpia = url.replace(/^["']|["']$/g, "");
    if (limpia.startsWith("data:") || limpia.startsWith("../media/")) continue;
    problemas.push(`${name}: url(${limpia}) no se resuelve contra el propio CSS`);
  }
}

// un fichero es cualquier dirección de raíz con extensión (/_next/…, /icon.svg, /algo.png): es lo que
// el navegador va a pedir por su cuenta. Las rutas del portal («/», «/chargeability») no: esas son
// enlaces, los intercepta `SnapshotNav` y además el host las reescribe en el HTML.
const FICHERO_RAIZ = /(?:src|href)=\\?"(\/[^"\\?]*\.[a-z0-9]{2,5}(?:\?[^"\\]*)?)/gi;
const FICHERO_PAYLOAD = /\\"(?:href|src)\\":\\"(\/[^\\?]*\.[a-z0-9]{2,5}(?:\?[^\\]*)?)/gi;

for (const file of htmls) {
  const html = fs.readFileSync(file, "utf8");
  const rel = path.relative(out, file);
  for (const [, url] of html.matchAll(FICHERO_RAIZ)) {
    problemas.push(`${rel}: ${url} apunta a la raíz del host`);
  }
  for (const [, url] of html.matchAll(FICHERO_PAYLOAD)) {
    problemas.push(`${rel}: ${url} apunta a la raíz del host (dentro del payload)`);
  }
}

if (problemas.length) {
  console.error(`\n${problemas.length} dirección(es) saldrían a la raíz del host:`);
  for (const p of problemas.slice(0, 20)) console.error("  " + p);
  console.error("\nServida bajo un prefijo, la copia se caería con «Application error». Ver ADR-0060.");
  process.exit(1);
}

console.log(`\n${htmls.length} páginas revisadas: ninguna dirección sale a la raíz del host.`);
console.log(`la copia está en ${out}`);
