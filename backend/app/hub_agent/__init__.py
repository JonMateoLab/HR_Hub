"""The cross-area agent of the HR Hub (ADR-0059): the plan, the executor, the facts and the answer envelope.

Nothing here talks to a model. The model's only job, when it arrives in etapa 2, is to WRITE a `Plan` and later to
write prose with holes; everything that produces a figure lives in this package and is deterministic.
"""
