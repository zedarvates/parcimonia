"""Validate evidence supplied during an optional discussion review."""

from __future__ import annotations

from .discussion_routing import advise_discussion


def _brief_text(value: object) -> bool:
    return (isinstance(value, str) and 0 < len(value) <= 240 and bool(value.strip())
            and all(char.isprintable() or char in "\r\n\t" for char in value))


def evaluate_discussion_review(query: str, catalog: dict, documents: list[dict], reply: object) -> dict:
    """Recheck the source shortlist, then verify literal presence of a quotation.

    The result identifies a passage for human review. Its relevance and the
    suitability of the proposed destination remain open.
    """
    if not isinstance(documents, list):
        raise ValueError("Review documents must be a list.")
    advice = advise_discussion(query, catalog, review_documents=documents)
    shortlist = {source["id"]: source for source in advice["review"]["sources"]}
    result = {
        "schema": "parcimonia.discussion-review/v1",
        "status": "abstain",
        "reason": "invalid_reply",
        "source": None,
        "missing": None,
        "auto_act_allowed": False,
    }
    if advice["reason"] != "insufficient_evidence":
        return {**result, "reason": "review_suppressed"}
    if not isinstance(reply, dict) or set(reply) != {"id", "quote", "missing"}:
        return result

    ident, quote, missing = reply["id"], reply["quote"], reply["missing"]
    if ident is None and quote is None and _brief_text(missing):
        return {**result, "reason": "missing_information", "missing": missing}
    if not isinstance(ident, str) or not _brief_text(quote) or missing is not None:
        return result
    if ident not in shortlist:
        return {**result, "reason": "source_not_shortlisted"}
    text = next(document["text"] for document in documents if document["id"] == ident)
    start = text.find(quote)
    if start < 0:
        return {**result, "reason": "quotation_not_found"}
    source = {key: shortlist[ident][key] for key in ("id", "path", "content_sha256")}
    return {**result, "status": "needs_review", "reason": "literal_quotation_found",
            "source": {**source, "start": start, "end": start + len(quote)}}
