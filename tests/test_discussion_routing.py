from hashlib import sha256

import pytest

from tiberium_ai.discussion_routing import advise_discussion


CATALOG = {
    "river": {"aliases": ["Atlas Rivière"], "terms": ["écluse", "bassin", "éditeur"]},
    "forest": {"aliases": ["ForgeBois"], "terms": ["canopée", "semis", "éditeur"]},
    "archive": {"aliases": ["Silo"], "terms": ["manifeste", "empreinte"]},
    "city": {"aliases": ["Atelier Urbain"], "terms": ["parcelle", "fondation"]},
}


def _document(ident, text):
    return {"id": ident, "path": ident + ".md", "text": text,
            "content_sha256": sha256(text.encode("utf-8")).hexdigest()}


def test_review_returns_references_without_changing_an_abstention():
    docs = [_document("river", "Étanchéité du déversoir amont"),
            _document("forest", "Densité du sous-bois")]
    result = advise_discussion("Reprendre le déversoir", CATALOG, review_documents=docs)
    expected = advise_discussion("Reprendre le déversoir", CATALOG)
    review = result.pop("review")
    assert result == expected
    assert result["id"] is None and result["auto_act_allowed"] is False
    assert review["status"] == "sources_for_review"
    source, = review["sources"]
    assert set(source) == {"id", "path", "content_sha256", "score"}
    assert source["id"] == "river"
    assert source["content_sha256"] == docs[0]["content_sha256"]


@pytest.mark.parametrize(("query", "status"), [
    ("Exemple « déversoir »", "no_evidence"),
    ("Ne transmets rien sur le déversoir", "suppressed"),
    ("Rejouer Atlas Rivière", "suppressed"),
    ("Comparer Atlas Rivière et ForgeBois", "suppressed"),
    ("Dans l’exemple « Atlas Rivière », regarder le déversoir", "suppressed"),
])
def test_review_excludes_quoted_text_and_respects_decision_guards(query, status):
    result = advise_discussion(query, CATALOG, review_documents=[_document("river", "déversoir")])
    assert result["review"] == {"status": status, "sources": []}


def test_review_validates_eligibility_and_content_hash():
    with pytest.raises(ValueError, match="eligible"):
        advise_discussion("Déversoir", CATALOG, review_documents=[_document("unknown", "déversoir")])
    changed = {**_document("river", "original"), "text": "déversoir"}
    with pytest.raises(ValueError, match="hash mismatch"):
        advise_discussion("Déversoir", CATALOG, review_documents=[changed])


@pytest.mark.parametrize(("query", "expected", "reason"), [
    ("Réouvrir ATLAS RIVIERE", "river", "unique_match"),
    ("Peaufiner le plan FORGEBOIS", "forest", "unique_match"),
    ("Rejouer le bassin et l'écluse", "river", "unique_match"),
    ("Vérifier le manifeste et son empreinte", "archive", "unique_match"),
    ("Refaire la fondation sur la parcelle", "city", "unique_match"),
    ("Continuer le travail sur l'éditeur", None, "insufficient_evidence"),
    ("L'éditeur et le bassin sont-ils prêts ?", None, "insufficient_evidence"),
    ("Bassin, bassin, bassin", None, "insufficient_evidence"),
    ("Réviser les silos", None, "insufficient_evidence"),
    ("Comparer Atlas Rivière et Atelier Urbain", None, "multiple_matches"),
    ("Vérifier Atlas Rivière, puis le semis sous canopée", None, "multiple_matches"),
    ("L’exemple dit « Atlas Rivière ». Sujet réel à préciser.", None, "quote_dependent_match"),
    ("Le titre “Atlas Rivière” figure dans la citation.", None, "quote_dependent_match"),
    ('Le nom "ForgeBois" est seulement cité.', None, "quote_dependent_match"),
    ("Exemple de titre avec `Silo`.", None, "quote_dependent_match"),
    ("Exemple de titre avec ``Silo``.", None, "quote_dependent_match"),
    ("Extrait :\n> Reprendre Atlas Rivière.", None, "quote_dependent_match"),
    ("Extrait :\n```text\nReprendre ForgeBois.\n```", None, "quote_dependent_match"),
    ("Extrait :\n~~~text\nRelire Silo.", None, "quote_dependent_match"),
    ("Extrait :\n````text\n```\nRelire Silo.\n````", None, "quote_dependent_match"),
    ("Rejouer le bassin ; l’exemple dit « écluse ».", None, "quote_dependent_match"),
    ("Rejouer Atlas « exemple » Rivière", None, "insufficient_evidence"),
    ("Rejouer Atlas « » Rivière", None, "quote_dependent_match"),
    ("Rejouer Atlas Rivière. Exemple de titre « rivière ».", "river", "unique_match"),
    ("Rejouer Atlas Rivière. Exemple « ForgeBois ».", None, "multiple_matches"),
    ("Ne transmets rien à Atelier Urbain.", None, "explicit_relay_refusal"),
    ("N’envoie pas cette note à Atlas Rivière.", None, "explicit_relay_refusal"),
    ("Merci de ne pas transmettre à ForgeBois.", None, "explicit_relay_refusal"),
    ("Relire Silo sans rien envoyer.", None, "explicit_relay_refusal"),
    ("Don't forward this to Silo.", None, "explicit_relay_refusal"),
    ("Ne redémarre pas le serveur. Reprends Atelier Urbain.", "city", "unique_match"),
    ("Rejouer ForgeBois. Citation « ne transmets rien ».", "forest", "unique_match"),
    ("Extrait :\n> Ne transmets rien.\n\nRelire Silo.", "archive", "unique_match"),
    ("Extrait :\n```text\nNe transmets rien.\n```\n\nRelire Silo.", "archive", "unique_match"),
])
def test_discussion_advice(query, expected, reason):
    result = advise_discussion(query, CATALOG)
    assert result["id"] == expected
    assert result["status"] == ("abstain" if expected is None else "proposed")
    assert result["reason"] == reason
    assert result["auto_act_allowed"] is False


def test_shared_alias_produces_repeatable_ambiguity():
    catalog = {
        "z": {"aliases": ["Îlot Central"], "terms": []},
        "a": {"aliases": ["Ilot central"], "terms": []},
    }
    result = advise_discussion("Reprendre l’îlot central", catalog)
    assert result["id"] is None
    assert result["matches"] == [
        {"id": ident, "aliases": ["ilot central"], "terms": []} for ident in ("a", "z")
    ]
    assert result == advise_discussion("Reprendre l’îlot central", dict(reversed(catalog.items())))


@pytest.mark.parametrize(("query", "catalog"), [
    ("", CATALOG),
    ("é" * 8001, CATALOG),
    ("query", {"": {"aliases": [], "terms": []}}),
    ("query", {"id": {"aliases": "nom", "terms": []}}),
    ("query", {"id": {"aliases": [], "terms": ["deux mots"]}}),
    ("query", {"id": {"aliases": ["..."], "terms": []}}),
])
def test_invalid_inputs(query, catalog):
    with pytest.raises(ValueError):
        advise_discussion(query, catalog)
