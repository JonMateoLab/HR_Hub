---
title: 17 — Agente de evidencia (solo lectura)
status: diseño v0.1 · 2026-10-27 · sin código
sources: ../sources/meetings/2026-10-26-modelo-agentico-comites-product.md; 15-KNOWLEDGE-LEDGER.md (K-004, K-060, K-074); 03-TECHNICAL-DESIGN.md
---

# 17 — Agente de evidencia

**Qué pidió la reunión del 2026-10-26:** "que un agente liste todo lo que hay que hacer en MMS, MME y MMB para medir el tiempo real y justificarlo ante global." Es la **estrategia de evidencia** para pedir acceso de edición (o un equipo de administradores) sin que suene a "dejadnos tocar los sistemas": primero se demuestra con datos cuánto trabajo manual hay y de qué tipo.

**Qué es:** un agente **de solo lectura** que recorre los datos disponibles, detecta lo que está mal o sin mantener, lo agrupa en un inventario y estima las horas que cuesta corregirlo a mano. No escribe nada, en ningún sistema. Propone; el responsable valida.

**Qué no es:** no corrige, no calcula cifras con el LLM (no negociable 2), no envía correos (el grupo pidió cero emails) y no sustituye al controller.

## 1. Principios

1. **Cada hallazgo apunta a sus filas.** Un hallazgo sin enlace a las filas de Book1 (o del sistema de origen) no se muestra (no negociable 1).
2. **Las horas son una estimación declarada.** Se calculan como `nº de elementos × minutos por elemento`, y los minutos por elemento son un **parámetro editable**, marcado "supuesto a calibrar" hasta que el responsable de cada nivel lo confirme. Nunca se presentan como medidas.
3. **Lo que no se puede calcular se dice.** Book1 es una extracción de MMS/MMB/MME (K-079): los ítems cuyos campos ese extracto no incluye se muestran como **"Sin fuente"** con el conector que falta (regla del portal), nunca con una cifra aproximada en silencio.
4. **Sin escritura.** No hay ningún endpoint ni herramienta de escritura. Cualquier acción que el agente "propone" es un texto y un enlace; la ejecuta una persona en la herramienta.
5. **Determinista primero.** Las comprobaciones son reglas (SQL/pandas sobre el repositorio); el LLM, si interviene, solo redacta el resumen a partir de los resultados ya calculados.

## 2. Inventario de ítems

Leyenda de disponibilidad: **Hoy** = calculable con Book1 ya cargado; **Parcial** = una aproximación con Book1 y la versión completa necesita el conector; **Conector** = necesita MMS/MME/MMB (Tony).

Las horas por ítem y los minutos por elemento son **supuestos iniciales** para empezar la conversación; se sustituyen por la medición real (ver 5).

| # | Qué hay que arreglar | Sistema | Cómo se detecta | Disponibilidad | Unidad de conteo | Min./elemento (supuesto) | Horas/mes estimadas (supuesto) |
|---|---|---|---|---|---|---|---|
| E1 | **Missing Rev sin seguimiento** (sin marca de recuperable ni fecha ni comentario) | Book1 + seguimiento local | Filas "Missing Revenues" (K-004: 36 en Sep FY27) cruzadas con `data/missing_rev_tracking.sqlite`; sin entrada, o entrada sin fecha | **Hoy** | filas Missing Rev sin seguimiento | 20 | nº filas × 20 min ÷ 60 |
| E2 | **EAC/CTD incoherentes**: CTD > EAC, EAC con Revenue y CI de signo contrario, CTD sin EAC, CCI% de EAC fuera de rango | MMB (filas EAC) | Reglas sobre `CTD Rev`, `CTD Contract CI`, `EAC Rev`, `EAC Contract CI` en filas de tipo EAC (K-004, K-060); nunca se suman tipos distintos | **Hoy** | contratos incoherentes | 30 | nº × 30 min ÷ 60 |
| E3 | **Backlog sin Revenue**: `Total Backlog` > 0 con Revenue = 0 y sin backlog del FY corriente, o backlog del FY corriente > 0 con Revenue Plan = 0 | MMB / MMS | Reglas sobre `Total Backlog`, `Current FY Backlog`, `Revenue`, `Revenue Plan` | **Hoy** (indicio) | contratos | 25 | nº × 25 min ÷ 60 |
| E4 | **Backlog sin mantener**: sin actualizar desde X días, fechas de fin vencidas con backlog | MMS | Fechas de última modificación y de fin de contrato; este extracto (Book1, de MMS/MMB/MME) no las incluye | **Conector** (MMS). Indicio parcial: E3 | contratos | 25 | nº × 25 min ÷ 60 |
| E5 | **Contratos frente a MMS que no cuadran** (importe, fechas, cliente, tipo) | MMS vs contrato firmado / MME | Comparar la ficha de MMS con el contrato y con MME | **Conector** (MMS + MME + contratos). Lo único calculable hoy: `Contract review` y filas sin mapear | contratos | 45 | nº × 45 min ÷ 60 |
| E6 | **Oportunidades obsoletas** (sin movimiento, fecha de cierre pasada, probabilidad sin actualizar) | MME | Fechas de última actualización y de cierre estimada | **Conector** (MME) | oportunidades | 10 | nº × 10 min ÷ 60 |
| E7 | **Filas sin mapear** (Cliente, Sub-CG, Responsable sin asignar; "Not Assigned") | Book1 | Calidad del dato existente (`app/ingest/dq.py`: dimensiones vacías, familias de alias) | **Hoy** | filas / clientes | 15 | nº clientes × 15 min ÷ 60 |
| E8 | **Alta de oportunidad** (media hora por alta, dicho en la reunión) | MME / MMS | No es un defecto: es trabajo recurrente. Se estima desde el nº de altas | **Conector** (MME) | altas al mes | 30 (dato de la reunión) | altas × 30 min ÷ 60 |
| E9 | **Billing plan, proformas, documentos** | MMS / otros | Billing plan ausente o sin actualizar | **Conector** (MMS) | contratos con facturación | 20 | nº × 20 min ÷ 60 |

Notas:
- E1 es el ejemplo más limpio: la pieza ya existe (`/missing-rev` y su tabla de seguimiento). Falta solo cruzar y contar.
- E7 reutiliza lo que ya hace `/quality`; en la salida del agente se enlaza, no se duplica el cálculo (una función, un punto de cálculo).
- E2 y E3 son reglas nuevas sobre columnas que ya están en Book1 (`CTD Rev`, `EAC Rev`, `Total Backlog`…); se añaden como comprobaciones en el módulo de calidad y el agente las consume.
- Ítems que no son defecto sino trabajo recurrente (E8, E9) se separan en la salida como "trabajo recurrente" para no mezclar "arreglar una vez" con "esfuerzo cada mes".

## 3. Qué se puede hacer hoy y qué espera a los conectores

| Estado | Ítems | Resultado en la primera versión |
|---|---|---|
| Calculable hoy desde Book1 | E1, E2, E3, E7 | Inventario con recuento, enlace a filas y horas estimadas |
| Indicio hoy, versión completa con conector | E4, E5 | Se muestra el indicio etiquetado "aproximación con Book1" y la parte completa como "Sin fuente: MMS" |
| Solo con conector | E6, E8, E9 | "Sin fuente: MME" o "Sin fuente: MMS", con la lista de campos que hacen falta (fechas de actualización, fecha de cierre, billing plan) |

Los campos que hay que pedir a Tony para cada conector: MMS (última modificación, fecha fin, importe, billing plan, estado), MME (fecha de alta, última actualización, fecha de cierre estimada, probabilidad, importe), MMB (nada nuevo: ya llega vía Book1).

## 4. Formato de salida

Tres capas, de lo que lee el CG Lead a lo que usa el responsable:

1. **Resumen (una frase por ítem).** Ejemplo de forma, sin cifras reales: "E1 · Missing Rev sin seguimiento: *n* filas · *x* h/mes estimadas (supuesto 20 min/fila)". Total en horas/mes con el rango bajo-alto cuando el supuesto tenga rango.
2. **Tabla de hallazgos** (una fila por elemento) con: ítem, nivel y responsable (código D6), contrato/cliente, motivo en una línea, enlace a las filas de Book1 (`/explore/...`), y la **acción propuesta** ("completar fecha y marca de recuperable", "revisar EAC de este contrato").
3. **Exportación**: CSV y Markdown (la exportación de `/ideas`, ya retirado, era la referencia: ADR-0037), y una sección dentro del Excel del PRD Close solo si el controller lo pide. Cada exportación declara el cierre, la fecha de cálculo y los supuestos de minutos.

Cada hallazgo lleva `estado`: `propuesto` → `validado` / `descartado` (por el responsable) → `resuelto` (lo marca la propia lectura siguiente cuando el dato ya no aparece). `descartado` exige una razón, igual que la configuración de umbrales.

Presentación en el portal: una página de lectura bajo "Agentes" (cuando exista), con filtro por nivel como en Alertas. Sin email: los avisos viven en el portal.

## 5. Human in the loop

```
agente (lectura) ──► propone hallazgo + acción ──► responsable del nivel valida / descarta ──► persona corrige en MMS/MME/MMB
        ▲                                                                                           │
        └────────────── la siguiente carga confirma que el hallazgo ya no aparece ─────────────────┘
```

- El agente **nunca** pulsa nada en una herramienta. Valida y dispara el responsable de cada nivel (cuenta, portfolio, cluster, industria, CG Lead, controller).
- La validación se guarda con usuario y fecha (misma identidad que `/api/me`). El descarte pide razón.
- **Medición del tiempo real:** al validar, el responsable puede anotar los minutos reales que le costó. Con dos o tres cierres, los supuestos de la tabla se sustituyen por la mediana medida. Esa es la evidencia que se lleva a global.
- Las horas estimadas se presentan siempre como "estimación con supuesto de X min por elemento" hasta que haya mediciones.

## 6. De la evidencia al argumento ante global

La salida sirve para tres peticiones, de menos a más ambiciosa:

1. **Conectores de lectura** (ya en marcha con Tony): desbloquean E4-E6, E8, E9.
2. **Un equipo pequeño de administradores** con acceso de edición controlado, si el inventario muestra volumen concentrado en pocos tipos de ítem.
3. **Escritura por agente con validación humana** (o Agentforce dentro de las herramientas): solo si los ítems de mayor horas son mecánicos y la validación del responsable ya funciona sin incidencias.

Pregunta abierta de la reunión que este diseño no resuelve: hasta dónde dejará global actuar sobre MMS/MME/MMB, y agentes propios frente a Agentforce.

## 7. Plan mínimo (cuando se decida construir)

1. Reglas E2, E3 en el módulo de calidad (con tests sintéticos y una comprobación sobre datos reales).
2. Cruce E1 con la tabla de seguimiento de Missing Rev.
3. Endpoint de lectura `/api/evidence` y página; exportación CSV/Markdown.
4. Parámetros de minutos por elemento en configuración (con historial, como los umbrales).
5. Conectores MMS/MME cuando Tony los entregue.

Cualquier decisión de arquitectura (p. ej. dónde guardar `estado`) irá en su ADR al construirlo; este documento no decide nada irreversible.

## 8. Riesgos

- **Horas infladas:** si el supuesto de minutos es optimista para justificar el acceso, se pierde credibilidad. Por eso van como parámetro, con medición real y rango.
- **Ruido:** un inventario de cientos de filas se lee como reproche. Se agrupa por nivel y se prioriza por impacto (k$ afectados) y por horas.
- **Falsos positivos de E3:** backlog sin Revenue puede ser legítimo (contrato que arranca después). El agente lo marca "indicio", no "error".
