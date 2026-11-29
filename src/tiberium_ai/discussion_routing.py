"""Opt-in lexical advice over a caller-supplied discussion catalog."""

from __future__ import annotations

from collections import Counter, defaultdict
import re
import unicodedata

from .context_selection import MAX_FILES, select_context, validate_documents


SCHEMA = "parcimonia.discussion-routing/v1"
_QUOTED = re.compile(
    r'^[ ]{0,3}(?P<ticks>\x60{3,})(?!\x60)[^\r\n]*(?:\r?\n|$)'
    r'[\s\S]*?(?:^[ ]{0,3}(?P=ticks)\x60*[ \t]*\r?$|\Z)'
    r'|^[ ]{0,3}(?P<tildes>~{3,})(?!~)[^\r\n]*(?:\r?\n|$)'
    r'[\s\S]*?(?:^[ ]{0,3}(?P=tildes)~*[ \t]*\r?$|\Z)'
    r'|^[ ]{0,3}>[^\r\n]*'
    r'|«[^»]*»|“[^”]*”|"[^"\n]*"|\x60{2}[^\x60\n]*\x60{2}|\x60[^\x60\n]*\x60',
    re.MULTILINE,
)
_RELAY_REFUSAL = re.compile(
    r"\bn(?:e\s+|')(?:(?:le|la|les|lui|leur)\s+|l')?"
    r"(?:envoie[zs]?|transmet[st]?|relaie[zs]?|transf[eè]re[zs]?|partage[zs]?)\s+"
    r"(?:pas|plus|jamais|rien)\b"
    r"|\b(?:sans\s+(?:rien\s+)?|(?:merci\s+de\s+)?ne\s+pas\s+)"
    r"(?:envoyer|transmettre|relayer|transf[eé]rer|partager)\b"
    r"|\b(?:do\s+not|don't|never)\s+(?:send|forward|relay|share|transfer)\b",
    re.IGNORECASE,
)


def _unquoted_parts(text: str) -> list[str]:
    parts = []
    start = 0
    for quotation in _QUOTED.finditer(text):
        parts.append(text[start:quotation.start()])
        start = quotation.end()
    return [*parts, text[start:]]


def _words(value: str) -> tuple[str, ...]:
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(char for char in value if not unicodedata.combining(char))
    return tuple(re.findall(r"[^\W_]+", value))


def _entries(values: list[str], *, single_word: bool) -> set[tuple[str, ...]]:
    if not isinstance(values, list) or len(values) > 24:
        raise ValueError("Expected up to 24 aliases or technical terms per discussion.")
    entries = set()
    for value in values:
        if not isinstance(value, str) or len(value) > 128:
            raise ValueError("Invalid catalog entry.")
        words = _words(value)
        if not words or (single_word and len(words) != 1):
            raise ValueError("Expected an alias or a single technical term.")
        entries.add(words)
    return entries


def _matches(parts: list[str], aliases: dict, technical: dict) -> list[dict]:
    alias_lengths = defaultdict(set)
    for values in aliases.values():
        for alias in values:
            alias_lengths[alias[0]].add(len(alias))
    configured = set().union(*aliases.values())
    phrases, query_terms = set(), set()
    for part in parts:
        words = _words(part)
        query_terms.update(words)
        for index, word in enumerate(words):
            for size in alias_lengths.get(word, ()):
                phrase = words[index:index + size]
                if phrase in configured:
                    phrases.add(phrase)
    frequency = Counter(term for values in technical.values() for term in values)
    matches = []
    for ident in sorted(aliases):
        matched_aliases = sorted(" ".join(alias) for alias in aliases[ident] & phrases)
        matched_terms = sorted(term for term in technical[ident] & query_terms
                               if frequency[term] == 1)
        if matched_aliases or len(matched_terms) >= 2:
            matches.append({"id": ident, "aliases": matched_aliases, "terms": matched_terms})
    return matches


def _review_sources(parts: list[str], reason: str, documents: list[dict], eligible: set[str]) -> dict:
    query = "\n".join(parts).strip()
    if not isinstance(documents, list) or len(documents) > MAX_FILES:
        raise ValueError(f"Expected up to {MAX_FILES} review documents.")
    if any(isinstance(doc, dict) and isinstance(doc.get("id"), str)
           and doc["id"] not in eligible for doc in documents):
        raise ValueError("Review document IDs must be eligible discussion IDs.")
    if reason != "insufficient_evidence" or not query:
        validate_documents(documents)
        return {"status": "suppressed", "sources": []}

    selected = select_context(query, documents, top_k=3)["files"]
    sources = [{key: row[key] for key in ("id", "path", "content_sha256", "score")}
               for row in selected]
    return {
        "status": "sources_for_review" if sources else "no_evidence",
        "sources": sources,
    }


def advise_discussion(
    query: str,
    catalog: dict[str, dict[str, list[str]]],
    *,
    review_documents: list[dict] | None = None,
) -> dict:
    """Suggest one discussion from a name or two catalog-specific technical terms.

    The caller curates aliases and terms and supplies only eligible discussions.
    Quote-dependent matches and common explicit relay refusals require review.
    Optional documents add source references after insufficient lexical evidence.
    """
    if not isinstance(query, str) or not query.strip() or len(query.encode("utf-8")) > 16000:
        raise ValueError("Query must contain 1..16000 UTF-8 bytes.")
    if not isinstance(catalog, dict) or len(catalog) > 128:
        raise ValueError("Expected up to 128 discussions.")

    aliases, technical = {}, {}
    for ident, entry in catalog.items():
        if not isinstance(ident, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,159}", ident):
            raise ValueError("Invalid discussion identifier.")
        if not isinstance(entry, dict) or set(entry) != {"aliases", "terms"}:
            raise ValueError("Expected aliases and terms for each discussion.")
        aliases[ident] = _entries(entry["aliases"], single_word=False)
        technical[ident] = {word for (word,) in _entries(entry["terms"], single_word=True)}

    matches = _matches([query], aliases, technical)
    unquoted = _unquoted_parts(query)
    if any(_RELAY_REFUSAL.search(part.replace("’", "'")) for part in unquoted):
        reason = "explicit_relay_refusal"
    elif not matches:
        reason = "insufficient_evidence"
    elif len(matches) > 1:
        reason = "multiple_matches"
    elif len(unquoted) > 1 and {row["id"] for row in _matches(unquoted, aliases, technical)} != {
        matches[0]["id"]
    }:
        reason = "quote_dependent_match"
    else:
        reason = "unique_match"
    proposed = reason == "unique_match"
    result = {"schema": SCHEMA, "status": "proposed" if proposed else "abstain",
              "id": matches[0]["id"] if proposed else None, "reason": reason,
              "matches": matches, "auto_act_allowed": False}
    if review_documents is not None:
        result["review"] = _review_sources(unquoted, reason, review_documents, set(catalog))
    return result
