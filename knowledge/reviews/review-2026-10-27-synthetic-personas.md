---
type: review
title: "Revisión con personas sintéticas y experto (2026-10-27)"
slug: review-2026-10-27-synthetic-personas
status: open
last_updated: 2026-10-27
tags: [review, personas]
---
# Revisión con personas sintéticas y experto (2026-10-27)

**Revisores (solo lectura, portal en vivo con datos reales de Sep FY27):** P1 CG Lead, P2 Responsable NS, P2 Top Clients, P3 Cluster, P3 Mid Market, P4 Controller y un experto en reporting de gestión. Capturas en `$CLAUDE_JOB_DIR/tmp/review/<slug>/` (efímeras). También se usa la reunión del 2026-10-26 sobre el modelo agéntico (`../sources/meetings/2026-10-26-modelo-agentico-comites-product.md`).

**Veredicto:** las 7 revisiones dicen "con fricción" (el experto: "se puede cerrar con arreglos"). Las cifras base cuadran: 16 de 16 contrastadas con el API, y el Summary coincide con el correo real del controller.

## A. Errores de cifra o semántica (arreglar ya)
1. **Missing Rev "Reclamar a CON"** en todas las lentes: CON es el 59 %; el resto es de SC 215,85, SI 201,15, AMS, IMS y BPMS. Hay que poner el desglose por SG. (experto)
2. **Consulta interpreta "Life Sciences" como Industry** (10.089,51 k$), mientras la lente usa Sub-CG/Sub-Ind LS (9.321,82 k$). La respuesta no dice qué perímetro usó. (cluster; comprobado)
3. **Responsable: `cards`/`view` suman los 7 bloques solapados (45.655 k$)**, y el periodo no se etiqueta (mes Sep frente a YTD). (experto, NS)
4. **Severidades incoherentes:**
   - Missing Rev, con la misma regla, sale ALERTA o REVISAR.
   - El cumplimiento MM de Industrial Equipment (13,9 %) sale "OK".
   - ACCIONA está a −23,7 % frente al plan y aparece "Sin señales".
   - La significancia de GILC es demasiado laxa (|GILC| > 10 deja pasar +640 %).
   - Los peers de Responsable se calculan como media de ratios. (experto, MM, Top Clients)
5. **Timeouts de Consulta a los 20 s** en el planner: 4 preguntas de 3 personas. (NS, MM, cluster)

## B. Bloqueos de trabajo
6. **`/missing-rev` no se puede editar** (el PUT existe, la UI no lo usa). No tiene filtros por perímetro (bloque, segmento, MM-Cluster), ni total, ni comparación con el BAU, ni los bps de CCI%. (controller, MM, NS)
7. **Las acciones no tienen dueño:** "Revisar con el responsable de LS" o "Reclamar a CON" no son personas, y el CG Lead no ve a quién pedir cuentas. (CG Lead, NS)
8. **La pestaña Responsable de Alertas no hereda el bloque** de la lente: muestra 9 alertas de todos los bloques. (NS)

## C. Mejoras por persona
- **CG Lead:**
  - los 3 temas en la primera pantalla;
  - pequeñas cuentas como tema fijo, para que los temas sumen el gap;
  - Sales con el rendimiento primero;
  - menos REVISAR.
- **Top Clients:**
  - Sales y Sales vs plan, y backlog en k$;
  - ordenar por urgencia;
  - motivo de cada señal;
  - señales alineadas con las reglas de alerta.
- **Cluster:**
  - pequeñas cuentas fuera del gráfico de aportación;
  - la vista "Cluster" del Explorador agrupa por Sub-Ind;
  - drill a cliente por cluster;
  - matriz con 18 columnas casi vacías.
- **Mid Market:**
  - el titular debe decir los filtros activos ("ELE · Transportation");
  - drill a los 29 clientes bajo plan y a la cola larga;
  - nota en clusters con cumplimiento anómalo.
- **Controller:**
  - reconciliación expandible con las diferencias y su causa;
  - `/quality` con veredicto "listo para distribuir" y tarjetas deduplicadas;
  - el export debe declarar la variante B/(W) por hoja;
  - **borrador del comentario de cierre**.
- **Experto:**
  - B2B de un solo mes etiquetado como tal;
  - meses de backlog como cobertura del FY, sin "más es mejor" ilimitado;
  - unidad pp/ratio coherente en el API.

## D. Lo que la reunión del 2026-10-26 añade
- **"Cero emails" / "que no sea otro recordatorio más"** → los avisos van en el portal (bandeja por persona) y el correo queda como opción desactivada. Hay que revisar ADR-0029.
- **El portal se valida en la sesión de Castellana** → preparar un guion de demo y la recogida de la "lista de Reyes Magos" (qué quiere cada uno, qué datos y cómo).
- **Estrategia de evidencia:** un agente de lectura que liste lo que hay que corregir en MMS/MME/MMB (backlog sin mantener, contratos sin cuadrar, Missing Rev sin seguimiento) y estime horas, para justificarlo ante global.
- **Conectores de lectura MMS/MME/MMB (Tony):** desbloquean pipeline y forecast. Marta pidió forecast en lenguaje natural.
- **Workflow híbrido:** el agente propone y el responsable valida y dispara. Encaja con "Mis tareas" en Responsable, si se vuelve editable.

## E. Necesita datos o decisión
- Nombres detrás de los códigos de responsable (D6).
- B/(W) oficial (D2).
- Varios cierres cargados para ver tendencias.
- MME para pipeline.
- Datos de staffing para forecast.
- Validación de umbrales (D5).

## Up
- [[00-reviews-MOC]]
