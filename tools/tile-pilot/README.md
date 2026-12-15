# Piloto de Cargable sobre la base de datos de Tile

Una pantalla de Chargeability que **consulta y suma al vuelo** en lugar de llevar las cifras grabadas
dentro. Responde a cualquier combinación de filtros y a cualquiera de los cortes, porque lo que se
publica son los **datos**, no las respuestas.

Es un piloto: existe para contestar una pregunta —¿puede el navegador dar exactamente la misma cifra
que el motor?— con una medida, no con una opinión. La respuesta, hoy: **sí, en 230 selecciones, cero
diferencias**.

## Por qué, frente a la copia congelada

La copia congelada (`frontend/scripts/build-snapshot.mjs`) graba **respuestas**: una por cada petición
que alguien previó. Funciona, pero solo contesta lo previsto, y las combinaciones de filtros son el
producto de las columnas: no caben. De ahí el «Not in this frozen copy» cada vez que se cruzan dos
filtros o se cambia de corte.

Aquí se publican las **hojas del fact** —55.000 filas, 23 MB— y la página las agrega con SQL. El
límite de la base de datos de un tile son 100 MB, así que sobra sitio.

| | Copia congelada | Este piloto |
|---|---|---|
| Combinar dos o tres filtros | No | Sí |
| Cambiar de corte | No (uno solo) | Sí (los cinco) |
| Preguntar (Ask) | No | No |
| Dónde se calcula | En el motor, antes de publicar | En el navegador, al vuelo |

## El riesgo, dicho claro

Los cálculos pasan al navegador, así que hay **dos implementaciones** de la misma métrica. El proyecto
tiene una regla de fondo —un solo punto de cálculo por cantidad mostrada— y esto la tensa. La defensa
es `check.py`: compara el piloto con el motor en cientos de selecciones y falla si algo se separa más
de 1e-9. **No se publica nada con `check.py` en rojo.**

Las fórmulas trasladadas están señaladas en el código con el nombre de su original: `kpis._round1`,
`kpis.display_var_pp`, `kpis._weighted_dynamic_goal`, `report._scope`, `report._but`,
`views.drop_empty`, `ingest.value_rank`.

## Qué necesita de un administrador del tile

1. Un tile **privado** (los servicios no existen en los públicos).
2. **Manage → Services → Database (SQLite)**: encenderla. Viene apagada; mientras lo esté, la página lo
   dice con todas las letras en lugar de enseñar una pantalla vacía.
3. **Manage → Services → Database (SQLite) → Upload**: subir `pilot.sqlite`.
4. Publicar `index.html` como contenido del tile.
5. **Acceso por lista de correos.** Importante: en un tile, **quien puede abrirlo puede leer todas las
   filas** de la base de datos. No hay permisos por fila.

La página **no escribe nunca**: solo hace `SELECT`. No hace falta dar permiso de escritura a nadie.

## Qué sale de tu máquina

Las hojas del fact de los cinco cortes: una fila por nodo × periodo con FTE, horas disponibles, horas
cargadas, horas por categoría, objetivo dinámico y variación monetizada, con su país, su Org Unit (L3
a L7), su Management Level Group y su Management Level. **Más detalle del que lleva la copia
congelada.** Eso es una decisión del propietario del dato, no del código.

Las unidades de `hidden_units.yaml` siguen sin listarse y sin ofrecerse como filtro, pero —igual que en
el portal— siguen contando en los totales, que es lo que hace que reconcilien con el informe oficial.

## Cómo se rehace

```powershell
# 1. La base de datos, desde los cortes guardados del motor
python build_db.py --data ..\..\data\cargable\loads

# 2. La puerta: el piloto contra el motor, cientos de selecciones
python check.py --data ..\..\data\cargable\loads

# 3. Verlo como lo serviría Tile (bajo su prefijo, con su <base href>)
python -I local_tile.py 8078 hr-hub-cargable
#    -> http://localhost:8078/view/hr-hub-cargable/
```

`local_tile.py` sirve un `window.tile.sqlite` de mentira respaldado por el `pilot.sqlite` local: la
página que se prueba es **la misma** que se publica, sin maqueta de por medio.

## Qué NO está en el piloto

- **Ask**: preguntar necesita el motor.
- **YTD**: el ejercicio se encadena a partir de los cortes (`ytd.chain`) y aquí solo están los dos
  periodos que trae el extracto, PTD y QTD.
- Las hojas **Focus**, **Hours** y **Analysis**.
- Los filtros **Org Unit L5 y L6** y las dos excepciones finas del portal (un nodo sin hijos se lista
  entre sus hermanos). `check.py` salta esas selecciones en lugar de fingir que las cubre.

## Ficheros

| | |
|---|---|
| `index.html` | La página. Es lo que se publica en Tile. |
| `build_db.py` | Escribe `pilot.sqlite` desde los cortes guardados. |
| `check.py` | La puerta: piloto contra motor. Sale 1 si algo no cuadra. |
| `local_tile.py` | Banco de pruebas local. No se publica. |
| `pilot.sqlite` | La base de datos. No va a git. |
