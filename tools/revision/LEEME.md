# Enseñar el portal a alguien que no lo tiene instalado

Dos ficheros, los dos de un solo HTML que se abre con doble clic y **no pide nada a la red**. Se hacen desde aquí,
con el portal arrancado, y salen **fuera del repositorio** a propósito: llevan cifras reales del corte.

**Uno enseña la herramienta y el otro la explica.** Son complementarios a propósito:

| | Qué es | Para qué |
|---|---|---|
| `demo.mjs` → `Demo-Chargeability-Monitor-<fecha>.html` | La **réplica navegable**: el DOM de verdad de 50 pantallas (el hub y las 49 del área), con la hoja de estilos y las fuentes del portal dentro. ~4 MB. | Para que lo **toque**, y nada más: van el menú, el índice, los enlaces de las tablas y los 269 «Ver cálculo» (son `<details>` nativos, no necesitan servidor). |
| `capturas.mjs` + `montar.py` → `Revision-Chargeability-Monitor-<fecha>.html` | El **documento que explica**, en **cuatro páginas**: (1) qué es y el alcance, (2) lo que hemos cambiado y mejorado —siete bloques con su *antes* y su *ahora*—, (3) hasta dónde se puede llevar, (4) lo que conviene saber antes de opinar. 7 capturas, ~1 MB. | Para **opinar sobre el rumbo** en diez minutos. Aquí vive todo el marco de la revisión: las preguntas, las dudas y las decisiones. Es el único que enseña el móvil, el lateral de cerca y un «Ver cálculo» abierto. |

**La demo no pide opinión**: no lleva preguntas, ni dudas, ni «qué está mal». Eso es del documento, y `comprobar.mjs`
lo verifica. Si un día vuelve a aparecer ahí, es un error.

**El documento son cuatro páginas y punto**, no un scroll interminable ni una página por pantalla: navegador abajo,
flechas del teclado e índice. La paginación la enciende su propio guion, así que **sin JavaScript se lee y se imprime
entero**, cada página en su hoja. Si en un corte hace falta contar algo más, **se resume dentro de las cuatro**: el
detalle pantalla a pantalla es el trabajo de la demo, que las lleva todas. `comprobar.mjs` avisa si pasan de cuatro.

Los dos leen `notas.json`, que es **lo único que hay que tocar en cada corte**: la fecha del corte, qué es el proyecto,
el alcance, los bloques de `cambios` (`antes`, `ahora`, `importa`, `pregunta`, `tomas`), las decisiones, las mejoras y
las dudas abiertas. La demo solo usa `corte`; el documento lo usa entero. **Ninguna cifra se escribe ahí** que no se
pueda ver en una captura o que no esté medida en el repositorio: todas salen del portal.

## Rehacerlo en un corte nuevo

```powershell
# 1. el portal, compilado y arrancado (el front no recarga solo)
.\arrancar-cargable.ps1 -Recompilar

# 2. la fecha del corte y los textos
#    editar cargable-monitor\tools\revision\notas.json

# 3. la réplica navegable
node tools\revision\demo.mjs

# 4. el documento de fotos (capturas primero)
node tools\revision\capturas.mjs
python tools\revision\montar.py

# 5. comprobar antes de mandar nada
node tools\revision\comprobar.mjs "..\Demo-Chargeability-Monitor-25nov.html"
node tools\revision\comprobar.mjs "..\Revision-Chargeability-Monitor-25nov.html"
```

`comprobar.mjs` es la única garantía que importa: abre el fichero por `file://` y dice si pidió **algo** a la red. En la
demo, además, si el menú navega, si se abren los «Ver cálculo», si sale el aviso al tocar un filtro, si se ha colado
alguna unidad de las que no se publican y si ha vuelto a entrar el marco de la revisión. En el documento, si sigue
teniendo **cuatro páginas como mucho**, si la paginación se mueve con el botón, con el teclado y desde el índice, y si
**sin JavaScript** siguen viéndose todas.

## Reglas que no se tocan

- **La salida va fuera del repositorio.** Los dos guiones se niegan a escribir dentro y lo dicen. `.gitignore` tiene
  además `tools/revision/*.html` y `revision-capturas/` por si alguien fuerza la ruta.
- **Nada de esto sale de Accenture.** Son cifras reales: Teams, SharePoint o correo interno, y nada más. Los dos
  ficheros lo dicen en su primera caja.
- **La demo no calcula nada.** Es el DOM que produjo el motor en ese corte, congelado. No hay un segundo sitio donde se
  sumen horas, y por eso no puede desviarse del portal.
- **Lleva la fecha del corte** en la barra, en la portada y en el pie: dentro de dos semanas tiene que saberse que ya
  no es lo último.
- **Las unidades que no se publican tampoco salen aquí**: las pantallas se capturan del portal, que ya las excluye, y
  `comprobar.mjs` lo verifica sobre el HTML montado.

## Lo que la demo no puede hacer

Sin servidor no hay filtros (los desplegables), ni escribir una pregunta en Consulta, ni cargar un corte. Al tocarlos
sale un aviso abajo que lo explica, en vez de parecer que está roto. Si alguien quiere probarlo de verdad, hay que
arrancárselo en su máquina (`preparar-entorno.ps1` y `arrancar-cargable.ps1`).

TRACE: ADR-0047 (el armazón, la marca y el panel del móvil), `docs/design-cargable/01-diagnostico-y-plan.md` §15.
