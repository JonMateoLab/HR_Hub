---
type: concept
title: "Estructura de Book1: columnas derivadas, no aditivas y jerarquías"
slug: concept-book1-structure
status: active
last_updated: 2026-10-26
tags: [domain, book1, mmb, structure]
---

# Estructura de Book1

Book1 tiene columnas que son **descomposición de otras** y dimensiones que **parecen jerárquicas pero no lo son**. Esto lo que el motor (y el agente Consulta) debe respetar para no contar dos veces. Todo medido en Sep FY27 y fijado por `backend/tests/test_data_book1_structure.py`.

## Derivadas (no sumar con sus componentes)
- `X B/(W) Plan` = `X` − `X Plan` (K-050).
- `Current FY Backlog` = Q1..Q4 (K-051). `Total Backlog` = Current FY + Next FY + años posteriores (K-052).
- `Market Unit Controllable Income` = CCI − BD − Overhead (K-053).

## Columnas que NO son lo que parecen
- `Book to Bill` ≠ B2B del PRD (Sales/Revenue) (K-054).
- `Sales GILC` / `Revenue GILC` ≠ Restated − PY (K-055).
- `* CCI % Backlog` son porcentajes: **nunca se agregan** (K-056).

## Jerarquías
- Estrictas: Sub-Ind → Sub-CG; Customer → Master Client; Parent WBS → Contract (K-057).
- Transversales: Cluster (cruza Sub-Ind), Sub-CG respecto a Industry (K-058). MM-Cluster solo en MM-PRD (K-059).
- El tipo de fila `B` separa familias de medidas (K-060).

## Book1 frente al PRD
Mismas filas y medidas; el PRD re-etiqueta a mano 5 columnas de clasificación (K-061). Es la causa del 90,4 % de MM.

## Up
- [[00-domain-MOC]]
