---
type: decision
title: "ADR-0060 La copia congelada pide sus ficheros en relativo"
slug: adr-0060-la-copia-congelada-pide-sus-ficheros-en-relativo
status: accepted (2026-12-04)
last_updated: 2026-12-04
tags: [decision, snapshot, tile, despliegue, frontend]
---
# ADR-0060 La copia congelada pide sus ficheros en relativo

> **Aprobado por Jon el 4/12/2026**, tras comprobar el paquete servido como lo serviría Tile.

## Contexto

La copia congelada (`NEXT_PUBLIC_SNAPSHOT=1`) es el portal sin motor debajo: ficheros planos que un host
como Tile sirve. Tile **no sirve en la raíz**: pone el contenido bajo `/view/<slug>/`, mete un `<base href>`
y reescribe al prefijo las direcciones absolutas de raíz **escritas en el HTML y el CSS**. Lo que no puede
reescribir —y su documentación lo dice— es lo que va dentro de cadenas de JavaScript. Y ahí es justo donde
Next lleva las suyas, en el payload de cada página:

```
"href":"/_next/static/css/4459da4ceccb1f2f.css"
"href":"/icon.svg?070b095b8546ca9c"
/chargeability/index.txt?_rsc=…             (prefetch de las rutas)
```

Servido bajo prefijo, **entre 10 y 21 peticiones por página salían a la raíz del host** y allí no hay nada.
Casi siempre no se nota, porque el HTML ya viene pintado; pero cuando la que falla es la del código de la
pantalla salta `ChunkLoadError` y React sustituye la página entera por «Application error: a client-side
exception has occurred». Medido con un simulador del comportamiento documentado de Tile: **24 recorridos,
2 caídas**, y sin recuperación hasta que la persona recarga. Intermitente, que es lo peor: funciona al
probarlo y se cae delante de alguien.

`src/components/shell/SnapshotNav.tsx` ya fijaba `__webpack_public_path__`, pero lo hace en un `useEffect`,
o sea **después** de la hidratación: los trozos que React necesita antes ya han salido a la raíz.

## Decisión

**La copia congelada pide sus ficheros en relativo**, que es lo que la documentación de Tile pide
expresamente («use relative URLs for your own bundled assets, including paths assembled in JavaScript»).
En `next.config.mjs`, la rama de snapshot lleva `assetPrefix: "."`. Una dirección relativa se resuelve
contra el `<base>` que mete el host, así que vale en cualquier pantalla y **la copia no necesita saber su
dirección al compilarse**: el mismo paquete sirve para cualquier slug.

**La compilación normal del portal no cambia.** El switch solo actúa dentro de la rama de snapshot.

Se compila con un solo comando, `frontend/scripts/build-snapshot.mjs`, porque `next build` a secas deja
dos cosas rotas que hay que rematar:

```powershell
cd frontend
node scripts/build-snapshot.mjs --dist .next-snapshot
```

1. **Las tipografías del CSS.** Una dirección relativa dentro de un CSS **no** se resuelve contra el
   `<base>`, sino contra el propio CSS. Next escribe `url(_next/static/media/geist-…woff2)` en
   `_next/static/css/`, que apunta a `_next/static/css/_next/static/media/…` y no existe: el portal sale
   con la fuente del sistema. El comando lo corrige a `url(../media/…)`.
2. **El icono de la pestaña.** Next lo escribe como `/icon.svg?<hash>` dentro del payload. No tira ninguna
   pantalla, pero se ve. El comando lo pasa a `./icon.svg?<hash>`.
3. **Y lo comprueba**: recorre las 19 páginas y falla si alguna dirección de fichero vuelve a apuntar a la
   raíz del host. Los dos fallos de arriba no se ven abriendo la copia en la raíz —ahí las rutas absolutas
   aciertan por casualidad—, así que la comprobación es la única red.

## Consecuencias

- **El paquete no está atado a un nombre.** Si cambia el slug, o se sube a otro sitio, vale el mismo.
- Las **3.388 respuestas grabadas del motor** (`public/snapshot/`, las escribe `backend/scripts/snapshot.py`)
  no dependen de nada de esto: se conservan entre recompilaciones. Lo único que se rehace es el envoltorio.
- Quedan fuera del prefijo los **prefetch de rutas** (`/<área>/index.txt?_rsc=…`): el router los pide por
  su cuenta y fallan en silencio; la navegación sigue, porque los enlaces los intercepta `SnapshotNav`.
  Son ruido en la consola, no un fallo de pantalla.
- `snapshotnav.ts` y `SnapshotNav` **siguen haciendo falta** para la navegación por enlaces.
- Verificar la copia **sirviéndola en la raíz no vale**. Hay que servirla bajo su prefijo. El simulador
  está en `~/hrhub-video/tile-check/tile_sim.py` (fuera del repo, es una herramienta de prueba).

## Alternativa descartada

**Compilar con `basePath` + `assetPrefix` apuntando a `/view/<slug>`.** Era la primera decisión y se
deshizo el mismo día: deja el paquete atado al nombre, y sobre todo las direcciones siguen siendo
absolutas de raíz, que es justo lo que Tile reescribe. No hay forma de saber sin publicar si Tile las
dejaría quietas o las volvería a prefijar (`/view/hrhub/view/hrhub/…`). El camino relativo es el que su
documentación recomienda y no depende de adivinar eso.

## Medición

Con el paquete relativo, servido bajo `/view/hrhub/`: **12 recorridos de 13 pantallas cada uno, 0 caídas**,
tipografía cargada en todos, y ningún 404 de recursos. Frente a 2 caídas de 24 antes.

## Nota de entorno, de la misma tanda

**No se recompila el portal mientras está levantado.** El `next start` se queda con los manifiestos del
build anterior en memoria; si el `.next` del disco se renueva por debajo, el navegador pide ficheros que
ya no existen con ese nombre y las pantallas que cargan su código bajo demanda (HC Plan → Current, por
ejemplo) revientan con el mismo «Application error», sin que el producto tenga nada roto. Por eso
`build-snapshot.mjs` se niega a compilar en `.next` (ISSUE-188).

Y `export-marker.json` **no distingue nada**: lo escribe toda compilación de Next, también la normal.

## Lo que la medición no vio (2026-12-15)

Los 12 recorridos de arriba se hicieron con un simulador que **resuelve el índice de un directorio**. Tile no.
Tile sirve FICHEROS: a `/view/<slug>/chargeability/` contesta «Not Found» aunque el paquete lleve dentro
`chargeability/index.html`. Y como la copia congelada navega con cargas de página entera (`snapshotnav`), cada
clic pedía un directorio.

La portada tapó el fallo durante semanas: es el `index.html` de la raíz, **el único que Tile resuelve por su
cuenta**, así que el tile se veía entero y se caía en el primer clic. Se descubrió publicando, no probando.

Dos cosas, entonces:

- `snapshotnav.toFile()` pide el fichero por su nombre: `…/chargeability/index.html`. La raíz del prefijo se
  deja como está, que esa sí la sirve sola.
- `scripts/serve-snapshot.mjs` sustituye al simulador amable: **no resuelve directorios**, mete el `<base href>`
  y solo sirve bajo el prefijo. Con él, el fallo sale en el primer clic, en local, en un segundo.

La lección general es la misma de este ADR, una vuelta más: **un banco de pruebas más amable que el host no
prueba nada**. Primero fue servirla en la raíz; ahora, resolver directorios.

## Up

[[00-decisions-MOC]]
