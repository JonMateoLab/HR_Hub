/**
 * Sirve la copia congelada COMO LA SIRVE TILE, para poder probarla antes de publicarla.
 *
 * Existe porque un servidor de pruebas normal es más amable que Tile y tapa justo los fallos que importan:
 *
 *  1. La sirve bajo un prefijo (`/view/<slug>/`) y le mete el `<base href>`, como hace Tile. Servirla en la
 *     raíz no vale: ahí las rutas absolutas aciertan por casualidad (ADR-0060).
 *
 *  2. Y **no resuelve el índice de un directorio**. Tile sirve FICHEROS: pedirle `/view/<slug>/chargeability/`
 *     devuelve «Not Found» aunque el paquete lleve dentro `chargeability/index.html`. La portada no lo delata,
 *     porque el index.html de la raíz sí lo sirve solo; se cae en el primer clic. Pasó en el tile real el
 *     2026-12-15, con un simulador que sí resolvía directorios y por eso dio todo por bueno.
 *     La única excepción es la raíz del prefijo, que es la que Tile sí resuelve.
 *
 * Uso:  node scripts/serve-snapshot.mjs [--dist .next-snapshot] [--port 8077] [--slug hr-hub]
 */
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import process from "node:process";

const arg = (name, fallback) => {
  const i = process.argv.indexOf(`--${name}`);
  return i > -1 ? process.argv[i + 1] : fallback;
};

const root = path.resolve(import.meta.dirname, "..");
const dist = path.join(root, arg("dist", ".next-snapshot"));
const port = Number(arg("port", "8077"));
const slug = arg("slug", "hr-hub");
const prefix = `/view/${slug}/`;

if (!fs.existsSync(path.join(dist, "index.html"))) {
  throw new Error(`No hay copia congelada en ${dist} (compílala con build-snapshot.mjs).`);
}

const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".txt": "text/plain; charset=utf-8",
  ".woff2": "font/woff2",
  ".png": "image/png",
  ".ico": "image/x-icon",
};

const notFound = (res, why) => {
  res.writeHead(404, { "content-type": "text/plain; charset=utf-8" });
  res.end(`Not Found\n(${why})\n`);
};

http
  .createServer((req, res) => {
    const url = new URL(req.url, `http://localhost:${port}`);
    if (!url.pathname.startsWith(prefix)) return notFound(res, "fuera del prefijo del tile");

    const rest = url.pathname.slice(prefix.length);
    // la ÚNICA carpeta que Tile resuelve por su cuenta es la raíz del tile
    const rel = rest === "" ? "index.html" : decodeURIComponent(rest);
    if (rel.includes("..")) return notFound(res, "ruta fuera del paquete");

    const file = path.join(dist, rel);
    if (!fs.existsSync(file) || !fs.statSync(file).isFile()) {
      const asDir = fs.existsSync(file) ? " — Tile no sirve carpetas, pide el index.html por su nombre" : "";
      return notFound(res, `no existe ${rel}${asDir}`);
    }

    const ext = path.extname(file).toLowerCase();
    if (ext !== ".html") {
      res.writeHead(200, { "content-type": TYPES[ext] ?? "application/octet-stream", "cache-control": "no-cache" });
      return res.end(fs.readFileSync(file));
    }
    // Tile mete el <base> en el HTML que entrega
    const html = fs.readFileSync(file, "utf8").replace(/<head(\s[^>]*)?>/i, (m) => `${m}<base href="${prefix}">`);
    res.writeHead(200, { "content-type": TYPES[".html"], "cache-control": "no-cache" });
    res.end(html);
  })
  .listen(port, () => {
    console.log(`copia congelada de ${path.basename(dist)} en http://localhost:${port}${prefix}`);
    console.log("sin índices de directorio, como Tile: cada pantalla se pide por su index.html");
  });
