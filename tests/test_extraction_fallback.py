import pytest

from tiberium_ai.extraction_fallback import french_extraction_evidence


@pytest.mark.parametrize("prompt", [
    "Dans le procès-verbal, relève les noms du jury.",
    "Peux-tu me recopier la référence qui figure dans le carnet ?",
    "Relève les identifiants du registre sans les recalculer.",
    "La séance est close. Recense les témoins dans le rapport.",
])
def test_explicit_retrieval_from_a_source(prompt):
    assert french_extraction_evidence(prompt) == "fr-extraction-explicit-action"


def test_question_about_information_stated_in_a_source():
    assert french_extraction_evidence("Quelles dates figurent sur la fiche ?") == "fr-extraction-source-question"


@pytest.mark.parametrize("prompt", [
    "N’extrais pas les dates du registre.",
    "Recopie les noms.",
    "« Relève les dates du rapport. »",
    "Dans le tableau, relève les anomalies.",
    "Relève les titres du dossier puis choisis le plus adapté.",
    "Extrais les horaires du formulaire. Vérifie le total.",
    "Réécris la consigne « extrais les dates du registre » en langage courant.",
    "Dans la liste, choisis les créneaux adaptés et relève les horaires.",
])
def test_abstains_on_ambiguous_negated_or_competing_requests(prompt):
    assert french_extraction_evidence(prompt) is None
