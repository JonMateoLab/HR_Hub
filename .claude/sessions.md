# Sessions

## 2026-10-26 — Specsmith (spec) · Equipo + Claude
- **Fuentes:** obtenidas de la caché de adjuntos de Outlook, porque `Desktop/Song/Solutions/SPPMonitor` está bloqueado para lectura. El usuario generó la copia desbloqueada del PRD.
- **Medido:**
  - Book1 = la hoja `database` del PRD;
  - las 21 dinámicas y los campos calculados están extraídos;
  - Sub CG reconcilia 215/215.
- **Semántica k$/k€ y GILC:** recuperada del flujo n8n "Conversational Q&A Agent v0.1", exportado a `../sources/n8n/`.
- **Escrito:** frame (aprobado), ledger, viabilidad, PRD, TDS, evaluación, CLAUDE.md y HANDOFF. El vault `knowledge/` se ha sembrado.
- **Brain global (Batch AAE):** 2 notas nuevas en `offerings/_reference/` y 2 integradas en notas existentes. Pendiente ejecutar `build_registry.py` + `audit.py` desde una terminal con acceso al Escritorio.
- **Backup de todos los flujos n8n:** `~/Downloads/n8n-backup-20261026-1546/` (32 workflows).
- **Incidencia:** la automatización de Excel con AppleScript cerró un libro "Book1" sin guardar y dejó Book7–10 abiertos. Lección: no automatizar Excel.
- **Siguiente:** deliver, T1 (motor).

## 2026-10-26 — Docs + vault + revisión experta/adversarial · Claude
- **ADRs:** ADR-0010 (capa semántica de Consulta + componentes del motor, pedido por el coordinador) y ADR-0011..0018 (decisiones del motor T1/T2: N/A, raw, orden, ZERO_EPS, MM + caché del PRD, Summary alias, BD k€ supuesto A-005, Diagnóstico). TDS, PRD FR-11/13 y ledger enmendados.
- **Vault:** engines con estado real y commits, master plan, status board; audit = 0.
- **Revisión:** `knowledge/reviews/review-2026-10-26-expert-and-adversarial.md` (CLOSEABLE WITH FIXES; 7 P1 → ISSUE-013..019; ISSUE-012 = A-005).
- **Medido:** 94 % del Revenue B/(W) del CG Lead es plan sin asignar; GILC absurdos sin marca; BD B/(W) = 0,0 en todo.

## 2026-10-26/27 — Build v1 + revisión con personas + ronda de mejoras · Equipo + Claude (coordinador con agentes en paralelo)
- **Construido:**
  - Consulta conectada a `/api/ask`. v2 orquestada por código (ADR-0025) promovida a default: golden set 10/10 original, latencia p50 11 s / p95 17 s.
  - SQLite con compilador semántico (ADR-0024).
  - Una página por persona (ADR-0026) y filtros por lente (ADR-0028).
  - Panel de configuración solo para admins con roles (ADR-0027).
  - Usuarios y bloques (ADR-0036) y cuentas paralelas a los portfolios (K-078).
  - Missing Rev editable.
  - Bandeja de avisos en el portal; "cero emails": el correo queda opcional y apagado (ADR-0033).
  - Borrador del comentario de cierre (ADR-0032), que detectó 4 erratas en el correo real.
  - Kit para la sesión de Castellana: guion (escaparate; `/ideas` retirado el 2026-10-27, ADR-0037) y diseño del agente de evidencia.
  - Diseño para Azure (sin desplegar): GitHub SSO (ADR-0030) y ACS Email (ADR-0029).
- **Revisiones:**
  - 6 personas sintéticas y un experto (`knowledge/reviews/review-2026-10-27-synthetic-personas.md`), resueltas con 9 agentes en paralelo.
  - Auditoría visual: nota 7/10; 10 correcciones aplicadas y un solo formato de cifras (2 decimales).
- **Entorno:**
  - El proyecto se movió a `~/Desktop/Song/Solutions/SPPMonitor` (ADR-0031; `~/Documents/SPPMonitor` es un symlink).
  - Next/PostCSS parcheado con `overrides` (SEC-001; npm audit 0).
- **Incidencias:**
  - Los tests en vivo borraron conversaciones reales. Solución: borrado a papelera y API de test aislada (ISSUE-023).
  - Hubo un servidor de test huérfano de 1,8 GB y un servidor MCP v1 huérfano de 16 h.
  - Los agentes en paralelo comparten el índice de git: hubo commits "barridos" ajenos, sin pérdida de trabajo.
- **Gates finales:**
  - backend: 620 tests unitarios y 92 con datos reales;
  - Playwright: 127 de 127;
  - build de producción en verde;
  - vault audit 0.
- **Pendiente:**
  - de negocio: nombres de bloques y cuentas paralelas, umbrales (D5), B/(W) oficial (D2), plan y objetivo de TOW/S&C y BD %, BAU de Missing Rev;
  - datos: varios meses, MME y MMS;
  - técnico: retirar Consulta v1 y ejecutar Playwright sobre build de producción.


## 2026-12-03 — Benchmark EMEA + impacto con denominador fijo + trazabilidad · Jon + Claude (rama `evolucion-followup`)
- **Punto de partida:** rama de pruebas `evolucion-followup` sobre `hub-hr`, con `hub-hr` y el tag `hub-hr-estable-20261203` intactos como vuelta atrás y un `git bundle` fuera del proyecto (no hay remoto).
- **Benchmark de la herramienta EMEA «Chargeability Employee Follow-up»** (Tile, leída de la copia local; los ficheros se quedan en `~/Downloads`): `docs/design-cargable/01-BENCHMARK-EMEA-FOLLOWUP.md`. Mide por empleado, nosotros por unidad: son complementarias. Su núcleo (reglas 1-7) **no es reproducible** con el dato de Iberia, comprobado contra el pivot del Detalle, el `.xlsb` de ATP y `supply/source.py`. **Lo primero no es construir: es preguntar al dueño si existe o puede existir una instancia SPP** — su propia metodología nombra «SPP MU deployed».
- **Mejora 1 (ADR-0057):** `impact_pp`, el desvío de cada fila en puntos de la chargeability del corte entero, con denominador fijo leído del fact sin filtrar. Las filas se pueden sumar; el resto que dejan los objetivos distintos se publica (`residual_pp`) en vez de taparse. Columna **Impact** junto a Monetized, a petición de Jon tras ver que tres columnas de pp seguidas confundían.
- **Mejora 2 (ADR-0058):** la cadena **del fichero a la cifra publicada** en el manifiesto y en la página de metodología: recuento antes de las exclusiones, qué quita cada una, y el FTE publicado contra la fila de total que trae la propia hoja. Reingestados los cinco cortes para que la lleven.
- **Aspecto:** «HR Hub» pasa a ser lo más grande de la portada, y los títulos de sección (`ui/PageHeader.tsx` → `Section`, un solo sitio para las cinco áreas) llevan el morado de la casa con una barrita; el `h1` y las cifras siguen en tinta.
- **Verificación:** suite de backend sin datos, `test_cargable_ingest.py` (4 tests nuevos), ruff (queda un error de ordenación de imports **anterior**, de `8d39de1`, en `tests/consulta/test_v2_round6_denials.py`), tsc y eslint en verde, vault audit 0, y las tres pantallas vistas en un servidor de pruebas aparte (3005 / 8101, borrado después).
- **Pendiente de la lista del benchmark:** umbral *Affordable LTA* 1,5 % (necesita pantallas en Supply, que está en pausa), puntuación de prioridad para `alerts.yaml`, y el resto del estado de la vista en la URL (orden, búsqueda, pestaña, «copiar enlace de esta vista»).
