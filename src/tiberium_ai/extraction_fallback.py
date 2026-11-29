"""Advisory recognition of a bounded subset of French extraction requests."""
from __future__ import annotations

import re

from .signature_backends import normalise_text


_QUOTED = re.compile(r'«[^»]*»|“[^”]*”|"[^"]*"|`[^`]*`', re.DOTALL)
_CLAUSE = re.compile(r"[.!?;:\n]+")
_REQUEST = r"(?:(?:merci de|veuillez|peux tu(?: me)?|pourrais tu(?: me)?) )?"
_ACTION = re.compile(
    rf"^{_REQUEST}(extrais|extraire|extrayez|releve[rz]?|recopie[rz]?|"
    r"recense[rz]?|transcris|transcrire|isole[rz]?|enumere[rz]?|liste[rz]?|"
    r"retrouve[rz]?|recupere[rz]?) (?:moi |nous )?(?:le|la|les|l|un|une|des|ce|ces|chaque|uniquement)\b"
)
_QUESTION = re.compile(
    r"^(quel|quelle|quels|quelles) .+\b(figurent?|apparait|apparaissent|"
    r"est (?:indiquee?|mentionnee?)|sont (?:indiquee?s|mentionnee?s))\b"
)
_SOURCE_PREFIX = re.compile(r"^(?:dans|sur|d apres|a partir de|a la lecture de|du|de la|de ce)\b")
_SOURCE = re.compile(
    r"\b(?:dans|sur|d apres|a partir de|a la lecture de|du|des|de) "
    r"(?:(?:le|la|les|l|un|une|ce|cet|cette|ces|son|sa|ses|chaque) )?"
    r"(?:registre|releve|fiche|fichier|journal|rapport|annexe|tableau|liste|"
    r"transcription|retranscription|communique|ordre du jour|lettre|notice|"
    r"carnet|dossier|document|note|facture|proc[e]s verbal|compte rendu|courriel|"
    r"message|bulletin|bordereau|inventaire|texte|page|grille|catalogue|formulaire|"
    r"convention|contrat|planning|devis|avis|plan)(?:s|x)?\b"
)
_COMPETING_ACTION = re.compile(
    rf"(?:^|\b(?:et|puis|ensuite) ){_REQUEST}(?:verifie[rz]?|controle[rz]?|"
    r"confirme[rz]?|valide[rz]?|compare[rz]?|calcule[rz]?|evalue[rz]?|"
    r"choisi[rs]|selectionne[rz]?|decide[rz]?|tranche[rz]?|recommande[rz]?|"
    r"classe[rz]?|trie[rz]?|reformule[rz]?|reorganise[rz]?|reecris|reecrire|"
    r"transforme[rz]?|mets en page|mets en forme|harmonise[rz]?)\b"
)
_DERIVED_OBJECT = re.compile(
    r"\b(?:contradictions?|incoherences?|anomalies?|ecarts?|erreurs?|"
    r"meilleur(?:e|es|s)?|prioritaire(?:s)?|a recommander|a choisir)\b"
)


def french_extraction_evidence(prompt: str) -> str | None:
    """Return a rule ID for retrieving stated information from a named source.

    Use this as a type-only proposal after the primary classifier abstains.
    Ambiguous, competing, and unsupported requests abstain here as well.
    """
    clean = _QUOTED.sub(" ", prompt)
    evidence = None
    for clause in _CLAUSE.split(clean):
        text = normalise_text(clause)
        lead, comma, request = clause.partition(",")
        head = normalise_text(request) if comma and _SOURCE_PREFIX.match(normalise_text(lead)) else text
        if _COMPETING_ACTION.search(head) or _DERIVED_OBJECT.search(head):
            return None
        if _SOURCE.search(text):
            if _ACTION.match(head):
                evidence = "fr-extraction-explicit-action"
            elif _QUESTION.match(head):
                evidence = "fr-extraction-source-question"
    return evidence
