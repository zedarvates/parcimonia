import pytest

from tiberium_ai.agent_drift import assess_citations


SOURCE = [
    {"document": "ETAT.md", "line": 27, "text": "182 573 chaines ASCII extraites, aucune occurrence de"},
    {"document": "ETAT.md", "line": 28, "text": "CharacterMovement, MaxWalkSpeed, MountPoint"},
    {"document": "ETAT.md", "line": 29, "text": "NCSOFT ;"},
    {"document": "ETAT.md", "line": 30, "text": "aucune chaine zlib dans .ncg0"},
]


def test_flags_wrong_specific_line_using_other_available_line():
    result = assess_citations("**« zlib » :** aucune chaîne [ETAT.md:29].", SOURCE)
    assert result["status"] == "review"
    assert result["citations"][0]["other_lines"] == [30]
    assert not result["auto_act_allowed"]


def test_matching_line_and_range_never_certify_semantics():
    assert assess_citations("**« zlib » :** aucune chaîne [ETAT.md:30].", SOURCE)["status"] == "abstained"
    assert assess_citations("`MaxWalkSpeed` absent [ETAT.md:27-28]", SOURCE)["status"] == "abstained"


def test_missing_excerpt_and_unmarked_paraphrase_abstain():
    assert assess_citations("`zlib` [ETAT.md:31]", SOURCE)["citations"][0]["reason"] == "source_line_missing"
    assert assess_citations("La chaîne zlib est absente [ETAT.md:29]", SOURCE)["status"] == "abstained"


def test_link_reference_and_two_separate_claims():
    answer = "`MaxWalkSpeed` absent [ETAT.md:27](ETAT.md:27).\n`zlib` absent [ETAT.md:30](ETAT.md:30)."
    result = assess_citations(answer, SOURCE)
    assert [x["status"] for x in result["citations"]] == ["review", "abstained"]
    assert result["citations"][0]["other_lines"] == [28]


def test_source_identity_and_invalid_ranges_are_preserved():
    assert assess_citations("`zlib` [OTHER.md:29]", SOURCE)["citations"][0]["reason"] == "source_line_missing"
    assert assess_citations("`zlib` [ETAT.md:30-27]", SOURCE)["citations"][0]["reason"] == "invalid_or_large_range"
    with pytest.raises(ValueError):
        assess_citations("x", SOURCE + [SOURCE[0]])


def test_negation_is_not_semantically_certified():
    # Lexical presence cannot prove whether the claim reverses the source.
    assert assess_citations("`zlib` est présent [ETAT.md:30]", SOURCE)["status"] == "abstained"
