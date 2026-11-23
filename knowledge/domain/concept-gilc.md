---
type: concept
title: "GILC"
slug: concept-gilc
status: active
last_updated: 2026-10-26
tags: [concept]
---
# GILC

GILC = crecimiento en moneda local: `(Restated - PY) / PY`. Campo calculado del PRD: `Sales GILC% = IF(Sales PY=0, 0, Sales Restated / Sales PY - 1)`; ídem Revenue. Restated y PY están en k€ (ambos), por eso la división es limpia. Ver [[concept-k-usd-vs-k-eur]].

**Trampa:** con PY cercano a 0 el valor es absurdo (hasta -636.621). Regla DQ: |GILC| > 10 se marca "GILC no significativo" (ISSUE-006).

**Fuente:** PRD §8; TDS §4, §5.2 · **Ledger:** K-012, K-030, K-031

## Up

[[00-domain-MOC]]
