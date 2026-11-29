from hashlib import sha256

from tiberium_ai.discussion_passages import review_discussion_passages


CATALOG = {"river": {"aliases": ["Atlas Rivière"], "terms": []}}


def document(text, path="river.md"):
    return {"id": "river", "path": path, "text": text,
            "content_sha256": sha256(text.encode("utf-8")).hexdigest()}


def test_passage_is_verbatim_and_uses_the_most_matching_terms():
    text = "Le débit est stable.\nMesure du débit au déversoir.\nProchaine intervention à définir."
    result = review_discussion_passages("Reprendre le débit du déversoir", CATALOG, [document(text)])
    passage, = result["passages"]
    assert passage["text"] == text[passage["start"]:passage["end"]] == "Mesure du débit au déversoir."
    assert passage["matched_terms"] == ["debit", "deversoir"]
    assert result["status"] == "needs_review" and result["auto_act_allowed"] is False


def test_long_sentence_extracts_a_bounded_window_after_the_start():
    text = "Préparation " * 40 + "le déversoir et son débit sont contrôlés " + "consigne " * 40
    result = review_discussion_passages("Débit du déversoir", CATALOG, [document(text)])
    passage, = result["passages"]
    assert 0 < passage["start"] < passage["end"]
    assert passage["text"] == text[passage["start"]:passage["end"]]
    assert len(passage["text"]) <= 240
    assert "déversoir et son débit" in passage["text"]


def test_path_match_alone_does_not_create_a_passage():
    result = review_discussion_passages("Déversoir", CATALOG, [document("Inventaire des arches.", "deversoir.md")])
    assert result["reason"] == "no_lexical_passage"
    assert result["passages"] == []


def test_adjacent_sentences_preserve_terms_and_never_cross_a_blank_line():
    text = "Le débit est stable. Le déversoir est fermé.\n\nMesure de pression à refaire."
    result = review_discussion_passages("Débit, déversoir et pression", CATALOG, [document(text)])
    passage, = result["passages"]
    assert passage["text"] == text[:text.index("\n\n")]
    assert passage["matched_terms"] == ["debit", "deversoir"]
    assert passage["text"] == text[passage["start"]:passage["end"]]


def test_refusal_and_quoted_terms_do_not_produce_passages():
    docs = [document("Mesure de débit au déversoir.")]
    assert review_discussion_passages("Ne transmets rien sur le débit", CATALOG, docs)["reason"] == "review_suppressed"
    assert review_discussion_passages("Exemple « déversoir »", CATALOG, docs)["passages"] == []
    assert review_discussion_passages("Exemple :\n> Mesure du déversoir", CATALOG, docs)["passages"] == []
