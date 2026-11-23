"""Typo folding against the compiled lexicon (the `TypoVocabulary` the Lexicon implements).

TRACE: design 18 §4.2
"""

from __future__ import annotations

from app.agents.consulta.v4.ingress.normalize import normalize
from tests.consulta.v4.resolve._fakes import build_lexicon


def test_top_clients_survives_with_a_lexicon_vocabulary():
    lexicon = build_lexicon()
    nq = normalize("Top Clients: Revenue contra plan", lexicon)
    assert nq.text == "Top Clients: Revenue contra plan" and not nq.typo_folds


def test_words_of_the_lexicon_are_never_folded():
    lexicon = build_lexicon()
    """A word that is itself in the lexicon is not a typo of another one."""
    assert "cuentas" in lexicon.known_words
    nq = normalize("el cluster de cuentas", lexicon)
    assert not nq.typo_folds


def test_the_lexicon_offers_targets_for_its_own_words():
    lexicon = build_lexicon()
    assert "backlog" in lexicon.fold_targets and "composicion" in lexicon.fold_targets
    assert normalize("la composiicon del backlog", lexicon).text == "la composicion del backlog"
