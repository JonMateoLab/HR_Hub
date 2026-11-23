---
type: product
title: "Visión general y North Star"
slug: product-overview
status: active
last_updated: 2026-10-26
tags: [north-star]
---
# Visión general y North Star

**Fuente:** PRD §0, §1, §2 · Frame · K-040.

## North Star
**El cierre PRD de SPP sin Excel manual.** Se carga el Book1 del mes y en menos de un minuto cada líder ve su cierre reconciliado con el PRD oficial, las desviaciones que importan y su causa, y puede preguntar en lenguaje natural.

- *Duda que elimina:* "¿esto del gobierno agéntico es real o es una presentación?".
- *En qué se convierte:* la Fase 1 del Modelo de Gobierno Agéntico (K-040). Con la migración a Azure (K-043) pasa a ser el portal `spp…/governance` alimentado por MMS/MMB/MME.

## Lema: superficie simple, motor potente
- **Un botón:** "Cargar Book1" (o el fichero ya en `data/inbox/`).
- **Por defecto:** último mes cargado y lente del usuario; cero configuración.
- **La máquina a un clic:** cada cifra abre su desglose (grupo, cliente, contrato, filas de Book1) y la fórmula.
- **El LLM explica, el motor calcula** (ver `../decisions/adr-0006-llm-never-computes-numbers.md`).

## Problema
- Para SPP: el cierre es un Excel cifrado de 12 hojas enviado por email; las desviaciones no llegan priorizadas (K-040).
- Para nuestro equipo: demostrar con datos reales de septiembre que el gobierno agéntico funciona antes de pedir conectores e inversión.

## No negociables (PRD §4)
Trazabilidad · determinismo · reconciliación como puerta · unidades honestas (k$/k€) · local y confidencial · sin cifras inventadas ("Sin fuente") · portabilidad a Azure.

## Up

[[00-product-MOC]]
