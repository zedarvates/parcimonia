from hashlib import sha256

import pytest

from tiberium_ai.discussion_review import evaluate_discussion_review


CATALOG = {"river": {"aliases": ["Atlas Rivière"], "terms": ["écluse", "bassin"]},
           "forest": {"aliases": ["ForgeBois"], "terms": ["semis", "canopée"]}}
TEXT = "Mesure du déversoir amont. Consigner le débit nominal."


def card(ident, text):
    return {"id": ident, "path": ident + ".md", "text": text,
            "content_sha256": sha256(text.encode()).hexdigest()}


DOCUMENTS = [card("river", TEXT), card("forest", "Déversoir du sentier ouest.")]


def test_literal_review_attaches_exact_span_and_source():
    quote = " déversoir amont"
    result = evaluate_discussion_review("Rejouer le déversoir", CATALOG, DOCUMENTS,
                                        {"id": "river", "quote": quote, "missing": None})
    assert result["status"] == "needs_review"
    assert result["auto_act_allowed"] is False
    source = result["source"]
    assert TEXT[source["start"]:source["end"]] == quote
    assert source["id"] == "river"
    assert source["content_sha256"] == DOCUMENTS[0]["content_sha256"]


@pytest.mark.parametrize(("query", "reply", "reason"), [
    ("Déversoir", {"id": "forest", "quote": "déversoir amont", "missing": None}, "quotation_not_found"),
    ("Déversoir", {"id": "river", "quote": "deversoir amont", "missing": None}, "quotation_not_found"),
    ("Déversoir", {"id": "elsewhere", "quote": "déversoir amont", "missing": None}, "source_not_shortlisted"),
    ("Déversoir", {"id": None, "quote": None, "missing": "Quel tronçon ?"}, "missing_information"),
    ("Déversoir", {"id": None, "quote": "déversoir", "missing": "Quel tronçon ?"}, "invalid_reply"),
    ("Déversoir", {"id": "river", "quote": "", "missing": None}, "invalid_reply"),
    ("Ne transmets rien sur le déversoir", {"id": "river", "quote": "déversoir", "missing": None},
     "review_suppressed"),
    ("Dans la citation « Atlas Rivière », lire le déversoir",
     {"id": "river", "quote": "déversoir", "missing": None}, "review_suppressed"),
])
def test_rejected_reply_preserves_abstention(query, reply, reason):
    result = evaluate_discussion_review(query, CATALOG, DOCUMENTS, reply)
    assert result["status"] == "abstain"
    assert result["reason"] == reason
    assert result["source"] is None
    assert result["auto_act_allowed"] is False


def test_stale_source_hash_is_rejected_after_review():
    changed = {**DOCUMENTS[0], "text": TEXT + " Suite."}
    with pytest.raises(ValueError, match="hash mismatch"):
        evaluate_discussion_review("Déversoir", CATALOG, [changed],
                                   {"id": "river", "quote": "déversoir", "missing": None})


def test_available_card_outside_shortlist_is_not_evidence():
    documents = [DOCUMENTS[0], card("forest", "Inventaire des essences.")]
    result = evaluate_discussion_review("Déversoir", CATALOG, documents,
                                        {"id": "forest", "quote": "Inventaire des essences", "missing": None})
    assert result["reason"] == "source_not_shortlisted"
    assert result["source"] is None


def test_literal_but_unrelated_quote_remains_for_human_review():
    result = evaluate_discussion_review("Déversoir", CATALOG, DOCUMENTS,
                                        {"id": "river", "quote": "Consigner le débit nominal", "missing": None})
    assert result["status"] == "needs_review"
    assert result["auto_act_allowed"] is False
