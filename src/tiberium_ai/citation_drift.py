"""Advisory checks for line citations against caller-supplied excerpts.

The comparison is lexical, not semantic; no source or identity is verified.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from typing import Any

_CITATION = re.compile(r"\[([^\[\]\n:]{1,180}):(\d{1,7})(?:[-–](\d{1,7}))?\](?:\([^\n)]{1,240}\))?")
_MARKED = re.compile(r"`([^`\n]{1,120})`|\*\*([^*\n]{1,120})\*\*|[«“\"]([^»”\"\n]{1,120})[»”\"]")
_WORD = re.compile(r"[a-z0-9_][a-z0-9_.-]{2,}")
_COMMON = frozenset("aucune aucun nombre chaine chaines extraites nombre lignes resultat selon document valeur taille recherche trouve trouvee trouvees found absente fichiers fichier type format source aspect constat reference valeur historique nombre informations manquantes".split())


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.casefold())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def assess_citations(answer: str, source_lines: list[dict[str, Any]]) -> dict[str, Any]:
    """Flag marked anchors found elsewhere but absent from the cited lines.

    A flag is a candidate for human review, never a proof of semantic support
    or an authorization. Absent sources, missing anchors and unmarked claims
    abstain. Only the supplied excerpts are searched, not the actual documents.
    """
    if not isinstance(answer, str) or len(answer) > 100_000:
        raise ValueError("invalid answer")
    if not isinstance(source_lines, list) or len(source_lines) > 5000:
        raise ValueError("invalid source lines")
    index: dict[tuple[str, int], str] = {}
    for row in source_lines:
        if not isinstance(row, dict) or set(row) != {"document", "line", "text"}:
            raise ValueError("invalid source line")
        if (not isinstance(row["document"], str) or not row["document"] or len(row["document"]) > 180
                or type(row["line"]) is not int or not 1 <= row["line"] <= 10_000_000
                or not isinstance(row["text"], str) or len(row["text"]) > 20_000):
            raise ValueError("invalid source line value")
        key = (_norm(row["document"]), row["line"])
        if key in index:
            raise ValueError("duplicate source line")
        index[key] = row["text"]
    payload = {"answer": answer, "source_lines": source_lines}
    digest = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    rows = []
    prior_end = 0
    for match in _CITATION.finditer(answer):
        start, end = int(match.group(2)), int(match.group(3) or match.group(2))
        doc = _norm(match.group(1))
        row = {"reference": match.group(0), "start": start, "end": end, "status": "abstained", "reason": "no_distinct_anchor", "anchors": [], "other_lines": []}
        if end < start or end - start > 100:
            row["reason"] = "invalid_or_large_range"
            rows.append(row)
            prior_end = match.end()
            continue
        cited_keys = [(doc, line) for line in range(start, end + 1)]
        if any(key not in index for key in cited_keys):
            row["reason"] = "source_line_missing"
            rows.append(row)
            prior_end = match.end()
            continue
        # A citation attaches only to the preceding local clause, not a whole
        # paragraph or the label of an earlier markdown table cell.
        context = answer[prior_end:match.start()].split("\n")[-1]
        context = re.split(r"[;|]", context)[-1]
        marked = [next(value for value in m.groups() if value is not None) for m in _MARKED.finditer(context)]
        anchors = sorted({word for phrase in marked for word in _WORD.findall(_norm(phrase))
                          if word not in _COMMON and not word.isdigit()})
        cited = _norm(" ".join(index[key] for key in cited_keys))
        mismatches = []
        for anchor in anchors:
            if re.search(r"(?<![a-z0-9_])" + re.escape(anchor) + r"(?![a-z0-9_])", cited):
                continue
            elsewhere = [line for (other_doc, line), content in index.items()
                         if other_doc == doc and line not in range(start, end + 1)
                         and re.search(r"(?<![a-z0-9_])" + re.escape(anchor) + r"(?![a-z0-9_])", _norm(content))]
            if elsewhere:
                mismatches.append((anchor, sorted(elsewhere)))
        if mismatches:
            row.update(status="review", reason="marked_anchor_found_on_other_line",
                       anchors=[a for a, _ in mismatches],
                       other_lines=sorted({line for _, lines in mismatches for line in lines}))
        rows.append(row)
        prior_end = match.end()
    return {"kind": "agent_drift.citations/v1", "input_sha256": digest,
            "status": "review" if any(row["status"] == "review" for row in rows) else "abstained",
            "reason": "candidate_mismatch" if any(row["status"] == "review" for row in rows) else "no_supported_signal",
            "citations": rows, "auto_act_allowed": False,
            "limitation": "Lexical candidate only; source provenance and semantic support are not verified."}
