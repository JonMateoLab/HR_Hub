"""Meta sources of Consulta v3 (design 18 §3, §5.4 `meta`): the product's own facts (alerts, rules, reconciliation, data
quality, provenance, the load, Missing Rev tracking, owners) read from the SAME engine functions the portal pages call.

`model` is the neutral shape every source returns, `scope` turns a bound perimeter into what the engine functions take,
`sources` reads the engine. `outputs/meta.py` turns a `MetaData` into the `OutputDoc` of facts with request provenance.
"""
