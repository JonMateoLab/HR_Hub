---
type: moc
title: "MOC decisions"
slug: 00-decisions-MOC
status: active
last_updated: 2026-10-30
tags: [moc, decisions]
---
# MOC decisions

POR QUÉ: un ADR por decisión relevante.

## Notas

- [[adr-0001-local-first-stack-bigdealhunter]] — ADR-0001 Stack local-first alineado con BigDealHunter
- [[adr-0002-views-generated-from-pivot-definitions]] — ADR-0002 Vistas generadas desde las definiciones de dinámicas
- [[adr-0003-bw-variant-replicate-per-sheet]] — ADR-0003 B/(W): replicar cada hoja y alertar la incoherencia
- [[adr-0004-consulta-claude-code-cli-aggregates-only]] — ADR-0004 Consulta vía Claude Code CLI, solo agregados
- [[adr-0005-project-in-documents-not-desktop]] — ADR-0005 Proyecto en Documents, no en Desktop
- [[adr-0006-llm-never-computes-numbers]] — ADR-0006 El LLM nunca calcula cifras
- [[adr-0007-consulta-markdown-and-engine-charts]] — ADR-0007 Consulta: Markdown renderizado y gráficos generados por el motor
- [[adr-0008-house-design-system-not-deck-mock]] — ADR-0008 Portal con el sistema de diseño de la casa, no con la estética de la maqueta
- [[adr-0009-consulta-history-per-user]] — ADR-0009 Historial de Consulta por usuario, identidad en un único punto
- [[adr-0010-consulta-semantic-layer-and-engine-components]] — ADR-0010 Consulta: capa semántica única y componentes generados por el motor (estilo A2UI)
- [[adr-0011-ingest-keeps-na-label]] — ADR-0011 Ingesta conserva "N/A" como etiqueta
- [[adr-0012-raw-label-matching-like-excel]] — ADR-0012 Vistas: coincidir etiquetas raw como las dinámicas de Excel
- [[adr-0013-row-order-pivot-sort-or-first-appearance]] — ADR-0013 Orden de filas: sortType de la dinámica o primera aparición
- [[adr-0014-zero-eps-snapping-excel-parity]] — ADR-0014 ZERO_EPS = 1e-9: suma flotante residual se trata como cero
- [[adr-0015-mm-cluster-label-0-and-prd-cache-diagnosis]] — ADR-0015 Etiqueta "0" → "Consumer " en MM y diagnóstico con la caché del PRD
- [[adr-0016-summary-alias-of-sg-ytd]] — ADR-0016 Summary es un alias de sg-ytd
- [[adr-0017-bd-plan-restated-k-eur-assumption]] — ADR-0017 BD Plan y BD Actual restated se declaran en k€ (SUPUESTO)
- [[adr-0018-diagnostico-design-choices]] — ADR-0018 Agente Diagnóstico: reglas, supresiones y unidades
- [[adr-0019-entra-id-vs-github-oauth]] — ADR-0019 Identidad en Azure: Entra ID, no GitHub OAuth (superseded por ADR-0030)
- [[adr-0020-postgres-wide-fact-vs-parquet-blob]] — ADR-0020 Tabla fact ancha en Postgres frente a Parquet en Blob (proposed, decide M2)
- [[adr-0021-consulta-on-azure-openai]] — ADR-0021 Consulta en Azure con Azure OpenAI (amplía ADR-0004; proposed)
- [[adr-0022-user-key-upn-vs-entra-oid]] — ADR-0022 Clave de usuario: oid de Entra, UPN para mostrar (superseded por ADR-0030)
- [[adr-0023-history-retention-policy]] — ADR-0023 Política de retención del historial (proposed; cierra ADR-0009)
- [[adr-0024-sqlite-local-store-semantic-compiler]] — ADR-0024 Almacén local SQLite y compilador de la capa semántica a SQL
- [[adr-0025-consulta-v2-code-orchestrated-pipeline]] — ADR-0025 Consulta v2: pipeline orquestado por código (Planner, Data, Analyzer, Visualizer, Writer, Verifier)
- [[adr-0026-one-page-per-persona-lens]] — ADR-0026 Una página distinta por lente/persona
- [[adr-0027-configuration-panel-overrides-and-roles]] — ADR-0027 Panel de configuración: overrides auditados sobre el YAML y rol de administrador
- [[adr-0028-lens-specific-filters]] — ADR-0028 Filtros propios de cada lente: perímetro y dato
- [[adr-0029-alert-emails-acs-email]] — ADR-0029 Correo de alertas: Azure Communication Services Email, solo alertas, solo enlace por defecto
- [[adr-0030-github-sso-authentication]] — ADR-0030 Autenticación en Azure con GitHub SSO (Accenture GitHub Enterprise EMU; accepted)
- [[adr-0031-project-back-in-desktop-solutions]] — ADR-0031 Proyecto de vuelta en Desktop/Song/Solutions (sustituye a ADR-0005)
- [[adr-0033-inbox-primary-email-opt-in]] — ADR-0033 Buzón de avisos en el portal como canal principal; correo opt-in (enmienda ADR-0029)
- [[adr-0032-close-commentary-draft]] — ADR-0032 Borrador del comentario de cierre (generador determinista, huecos visibles, prosa verificada opcional)
- [[adr-0035-alert-coherence-owners-and-bands]] — ADR-0035 Coherencia de alertas: severidad por banda, dueños por bloque Responsable, cumplimiento MM por banda, GILC |100 %|
- [[adr-0036-user-and-block-management]] — ADR-0036 Gestión de usuarios y bloques (SQLite local, Postgres en Azure; login de GitHub como clave; solo admin; auditoría)
- [[adr-0037-portal-as-showcase-ideas-on-whiteboard]] — ADR-0037 Portal como escaparate de capacidades; ideas en pizarra (retira /ideas)
- [[adr-0038-consulta-v3-composable-query-plans]] — ADR-0038 Consulta v3: planes componibles, estado de conversación y verificador semántico (accepted 2026-10-29)
- [[adr-0039-api-first-agent-operable-modular-monolith]] — ADR-0039 API primero y operable por agentes sobre un monolito modular; motor de orquestación solo con un proceso que lo exija
- [[adr-0040-semantic-layer-v2]] — ADR-0040 Capa semántica v2: negocio gobernado (versión + aprobación del controller) separado del vocabulario de Consulta; jerarquías, tiempo, maestro de entidades y diccionario de métricas (proposed)
- [[adr-0041-consulta-v4-single-version]] — ADR-0041 Consulta v4: una sola versión; núcleo v3, v2 congelado como respaldo medido hasta absorberlo
- [[adr-0042-mi-panel]] — ADR-0042 Mi panel: tarjetas ancladas como definición (plan de Consulta o lente + filtros), recalculadas en cada carga sin LLM, por usuario
- [[adr-0043-consulta-presentation-preference]] — ADR-0043 Consulta: la forma del gráfico pedida (barras, tarta, línea, tabla) es una preferencia de presentación; el motor decide si es honesta
- [[adr-0044-cargable-analysis-between-cuts]] — ADR-0044 Análisis entre cortes: subárbol, identidad mix/tasa con residuo declarado y ruido sin umbrales nuevos
- [[adr-0045-cargable-ladder-and-sidebar]] — ADR-0045 La dimensión se llama Management Level Group y el escalafón manda en el orden (el CL sale del propio dato)
- [[adr-0046-cargable-hours-split]] — ADR-0046 Dónde están esas horas: dos medidas por fila (volumen y peso) y la industria como última parada
- [[adr-0049-portal-como-area-de-un-hub]] — ADR-0049 El portal es un área de un hub: la raíz es un menú de áreas y las pantallas cuelgan de /chargeability
- [[adr-0051-integracion-paquete-hr-hub]] — ADR-0051 La línea principal pasa a ser el paquete del equipo (HR Hub): una base, no una fusión
- [[adr-0052-ytd-encadenado]] — ADR-0052 El ejercicio (YTD) no viene en el extracto: se encadena con los cortes guardados y se dice en pantalla
- [[adr-0053-la-pantalla-dice-que-estas-mirando]] — ADR-0053 La pantalla dice qué estás mirando: perímetro arriba, escalafón con salida, barra a su escala, conclusiones en puntos
- [[adr-0054-el-career-level-tambien-filtra]] — ADR-0054 El career level también filtra: dos escalafones, uno dentro del otro, y las opciones de uno salen del otro
- [[adr-0055-el-hub-va-en-la-columna]] — ADR-0055 El hub va en la columna: la marca y el área viajan con el scroll, y cada escalafón del perfil es una puerta
- [[adr-0056-una-sola-cascada-de-filtros]] — ADR-0056 Una sola cascada para los filtros de las cinco áreas: la regla se declara al lado de las claves, no se recuerda en cada select
- [[adr-0057-impacto-con-denominador-fijo]] — ADR-0057 El impacto se mide contra el corte entero: una cifra por fila que sí se suma, y el resto que dejan los objetivos se publica
- [[adr-0058-del-fichero-a-la-cifra-publicada]] — ADR-0058 Del fichero a la cifra publicada: el recuento va antes de las exclusiones y cada exclusión dice qué quita
- [[adr-0059-ask-transversal-hr-hub]] — ADR-0059 Ask transversal del HR Hub: el modelo encamina, el motor calcula y el código escribe las cifras (accepted; etapa 0 hecha)
- [[adr-0060-la-copia-congelada-pide-sus-ficheros-en-relativo]] — ADR-0060 La copia congelada pide sus ficheros en relativo: servida bajo un prefijo, lo que Next lleva dentro de su payload salía a la raíz y tiraba la pantalla

## Up

[[00-index]]
