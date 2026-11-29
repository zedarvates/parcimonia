"""Extract bounded verbatim passages from the shortlisted discussion cards."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import deque
from itertools import chain
import re

from .context_selection import terms
from .discussion_routing import _unquoted_parts, advise_discussion


_SENTENCE = re.compile(r"\S.*?(?:(?<=[.!?])(?=[ \t]|$)|$)", re.MULTILINE)
_MAX_LENGTH = 240
_PARAGRAPH_BREAK = re.compile(r"\r?\n[^\S\r\n]*\r?\n")


def _windows(text: str):
    for sentence in _SENTENCE.finditer(text):
        begin = sentence.start()
        end = begin + len(sentence[0].rstrip())
        if end - begin <= _MAX_LENGTH:
            yield begin, end
            continue
        words = list(re.finditer(r"\S+", sentence[0]))
        starts = [word.start() for word in words]
        ends = [word.end() for word in words]
        index = 0
        while index < len(words):
            start = starts[index]
            stop = bisect_right(ends, start + _MAX_LENGTH, lo=index)
            if stop == index:
                index += 1
                continue
            yield begin + start, begin + ends[stop - 1]
            if stop == len(words):
                break
            halfway = bisect_left(starts, start + _MAX_LENGTH // 2, lo=index + 1)
            index = min(stop, halfway)


def _adjacent_sentences(text: str):
    starts = deque()
    previous_end = 0
    for sentence in _SENTENCE.finditer(text):
        begin = sentence.start()
        end = begin + len(sentence[0].rstrip())
        gap = text[previous_end:begin]
        if gap.strip() or _PARAGRAPH_BREAK.search(gap):
            starts.clear()
        previous_end = end
        starts.append(begin)
        while starts and end - starts[0] > _MAX_LENGTH:
            starts.popleft()
        if len(starts) > 1:
            yield starts[0], end


def review_discussion_passages(query: str, catalog: dict, documents: list[dict]) -> dict:
    """Return at most one literal passage per shortlisted card for human review."""
    if not isinstance(documents, list):
        raise ValueError("Review documents must be a list.")
    advice = advise_discussion(query, catalog, review_documents=documents)
    review = advice["review"]
    passages = []
    if review["sources"]:
        by_id = {doc["id"]: doc["text"] for doc in documents}
        wanted = set(terms(" ".join(_unquoted_parts(query))))
        for source in review["sources"]:
            text = by_id[source["id"]]
            best = None
            for start, end in chain(_windows(text), _adjacent_sentences(text)):
                excerpt = text[start:end]
                matched = wanted.intersection(terms(excerpt))
                if matched and (best is None or len(matched) > best[0]):
                    best = len(matched), start, end, excerpt, sorted(matched)[:12]
            if best is not None:
                _, start, end, excerpt, matched_terms = best
                passages.append({**source, "start": start, "end": end, "text": excerpt,
                                 "matched_terms": matched_terms})
    return {
        "schema": "parcimonia.discussion-passages/v1",
        "status": "needs_review" if passages else "abstain",
        "reason": "lexical_passages_found" if passages else (
            "review_suppressed" if review["status"] == "suppressed" else "no_lexical_passage"
        ),
        "passages": passages,
        "auto_act_allowed": False,
    }
