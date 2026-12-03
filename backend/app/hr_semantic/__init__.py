"""Semantic layer of the HR Hub: one typed catalogue per area (metrics, dimensions, vocabulary, rules)."""

from app.hr_semantic.catalog import Catalog, load

__all__ = ["Catalog", "load"]
