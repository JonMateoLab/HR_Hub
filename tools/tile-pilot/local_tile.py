"""Banco de pruebas: sirve el piloto como lo serviría Tile, con la base de datos de verdad detrás.

Para qué: en Tile la página habla con `window.tile.sqlite`. Aquí se le da ese mismo objeto, pero
respaldado por el `pilot.sqlite` local, y se sirve bajo un prefijo con su `<base href>`, como hace
Tile. Así se puede abrir la página real —no una maqueta— y comprobar las cifras contra el motor
antes de subir nada.

NO es parte del producto y NO se publica: es una herramienta de prueba.

Uso:  python -I local_tile.py [puerto] [slug]
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8078
SLUG = sys.argv[2] if len(sys.argv) > 2 else "hr-hub-cargable"
PREFIX = f"/view/{SLUG}/"
DB = HERE / "pilot.sqlite"

HEAD = re.compile(rb"<head([^>]*)>", re.I)

# El SDK de Tile, solo lo que esta pagina usa. En Tile de verdad esto lo sirve la plataforma.
TILE_JS = """
(function () {
  function execute(sql, args) {
    return fetch("/__sql", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sql: sql, args: args || [] })
    }).then(function (res) {
      return res.json().then(function (body) {
        if (!res.ok) {
          var err = new Error(body.error || "error");
          err.status = res.status;
          throw err;
        }
        return body;
      });
    });
  }
  window.tile = {
    sqlite: { execute: execute },
    role: function () {
      return Promise.resolve({ email: "prueba@local", isPageAdmin: true, isAppAdmin: false,
                               canWriteSqlite: false, sqliteAccess: "read-only" });
    }
  };
})();
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code: int, ctype: str, body: bytes):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != "/__sql":
            self._send(404, "text/plain", b"no")
            return
        n = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(n) or b"{}")
            con = sqlite3.connect(DB)
            con.row_factory = sqlite3.Row
            cur = con.execute(payload.get("sql", ""), payload.get("args") or [])
            rows = [dict(r) for r in cur.fetchall()]
            cols = [d[0] for d in (cur.description or [])]
            con.close()
            self._send(200, "application/json", json.dumps({"columns": cols, "rows": rows, "rev": 1}).encode())
        except Exception as exc:  # una consulta mala tiene que verse como la vería Tile: 400 con su texto
            self._send(400, "application/json", json.dumps({"error": str(exc)}).encode())

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/vendor/tile.js":
            self._send(200, "application/javascript", TILE_JS.encode())
            return
        if path in ("/", ""):
            self.send_response(302)
            self.send_header("Location", PREFIX)
            self.end_headers()
            return
        if not path.startswith(PREFIX):
            self._send(404, "text/plain", b"fuera del prefijo del tile")
            return
        rel = path[len(PREFIX):] or "index.html"
        full = HERE / rel
        if not full.is_file():
            self._send(404, "text/plain", b"no esta en el paquete")
            return
        body = full.read_bytes()
        if full.suffix == ".html":
            # Tile mete un <base href> con el prefijo: sin esto, las rutas relativas no se resuelven igual.
            body = HEAD.sub(lambda m: b"<head" + m.group(1) + b'><base href="' + PREFIX.encode() + b'">', body, count=1)
            self._send(200, "text/html; charset=utf-8", body)
            return
        self._send(200, "application/octet-stream", body)


if __name__ == "__main__":
    if not DB.exists():
        print(f"falta {DB}: ejecuta antes build_db.py", file=sys.stderr)
        raise SystemExit(2)
    print(f"piloto en http://localhost:{PORT}{PREFIX}  (base de datos: {DB})", flush=True)
    HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
