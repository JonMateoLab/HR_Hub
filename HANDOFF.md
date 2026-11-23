# HANDOFF — Specsmith → deliver (Shipwright)

## 1 · Qué construir
**North Star (PRD §0):** el cierre PRD de SPP sin Excel manual. Se carga Book1 y en menos de 60 s cada líder ve su cierre reconciliado, las desviaciones con su causa y un agente al que preguntar.

**v1 (TDS §14):**
- ingesta + calidad;
- las 12 vistas del PRD Close + reconciliación;
- exportación `.xlsx`;
- portal con 5 lentes (CG Lead, Top Clients, Clusters, Mid Market, Responsable) + desglose;
- Diagnóstico por reglas;
- Missing Rev editable;
- Consulta vía Claude Code CLI (MCP sobre el motor).

## 2 · Definition of done (PRD §16)
- [ ] `make verify` en verde.
- [ ] Reconciliación ≥98 % en las 12 hojas, con diferencias explicadas (`reports/reconciliation.md`).
- [ ] `make dev` arranca y muestra las 5 lentes con F1.
- [ ] Alertas de F1 entre 3 y 10 por lente, con causa y desglose.
- [ ] Golden set de Consulta ≥8/10 y 0 cifras inventadas.
- [ ] La exportación `.xlsx` abre en Excel y cuadra con el motor.
- [ ] Ningún dato en git (test).
- [ ] Nota de migración + Bicep v0 (sin desplegar).
- [ ] `knowledge/` auditado = 0 y `known-issues.md` al día.

## 3 · Orden de build (TDS §13)
- **T1 Motor:** ingesta → kpis → extractor de dinámicas → vistas → reconciliación.
- **T2:** API + exportación + Diagnóstico.
- **T3:** portal (en paralelo desde T2 con datos reales del motor; nunca con mock).
- **T4:** Consulta.
- **T5:** endurecimiento + migración.

Primero el motor y después una superficie simple.

## 4 · Experto de dominio para las puertas
No existe. Generar `accenture-mgmt-reporting-expert` (deliver/references/skill-generation.md), destilado de `docs/design/15-KNOWLEDGE-LEDGER.md` §B-C y del brain `offerings/_reference/accenture-management-reporting-metrics.md` + `spp-prd-close-reporting.md`. Modo ADVISE: "¿usaría un controller de SPP esto para cerrar el mes?".

## 5 · Decisiones abiertas (PRD §15) con valor por defecto
- **D1** email ilegible: se construye sin él.
- **D5** umbrales: los provisionales de PRD §15.
- **D6** nombres de líderes: se muestran los códigos.
- **Decididas:** D2 (replicar B/(W) por hoja), D3 (agregados a Claude), D4 (`~/Desktop/Song/Solutions/SPPMonitor` desde el 2026-10-27, ADR-0031).
- **D6 actualizado:** ahora es carga de datos por un admin en Usuarios y bloques; faltan los nombres reales.

## 6 · Destino de despliegue
- **Local** (`make dev`, solo `127.0.0.1`).
- **Azure:** T5 diseño hecho (2026-10-26): `docs/design/09-AZURE-ARCHITECTURE.md` + Bicep v0 en `infra/azure/` validado con `az bicep build`, **nunca desplegado; no desplegar**. ADRs propuestos 0019-0023; requiere aprobación del data owner de SPP antes de M0.

**Estado de build (2026-10-26):** exportación Excel hecha (`62089a3`); historial por usuario hecho (`3fffcad`); rediseño del chat hecho (`8a90b11`..`2deba54`); Consulta cableada a `/api/ask` (`0014a79`, T4 en curso, golden set sin medir); email del controller leído (`206b264`, K-070..K-077: Sub-CG 0 = cartera de pequeñas cuentas).

## 7 · Primer output
`knowledge/plans/plan-first-output.md`: Book1 → kpis → vista Sub CG → informe de reconciliación 215/215 impreso por CLI (`python -m app.engine.reconcile --sheet "Sub CG"`).

## 8 · Ahora no
`knowledge/plans/plan-not-now.md`: Previsión, Simulación, Estrategia, Talento, Seguimiento, pipeline, utilización, multimes, SSO, emails y conectores.

## 9 · Estado al 2026-10-27
- **v1 completa en local:** todo lo del §1, más bandeja de avisos, borrador de cierre, Usuarios y bloques, configuración (`/ideas` retirado: el portal es un escaparate, las ideas van en pizarra; ADR-0037).
- **Gates:** `make verify` en verde (620 unitarios + 92 con datos reales), Playwright 127/127 y build de producción OK.
- **Definition of done (§2):**
  - Cumplidos: verify; reconciliación (10 de 12 hojas al 100 %; MM 90,4 % y Cluster 98,36 %, ambas con todas las diferencias explicadas); lentes; golden set; exportación; Bicep v0; vault.
  - Abierto: "3–10 alertas por lente". Hoy hay 36 en total y 11 en CG Lead; depende de validar los umbrales (D5).
- **Siguiente:** sesión de Castellana. Guion en `docs/session/castellana-demo-guion.md`; versión congelada con el tag `castellana-demo-v1`.
- **Después:** decisiones de negocio y datos (ver `.claude/sessions.md`), retirar Consulta v1 y migrar a Azure solo con la aprobación del data owner (M0).

