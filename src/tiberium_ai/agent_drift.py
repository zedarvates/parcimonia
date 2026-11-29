"""Opt-in candidate signals for claims about recorded command executions.

All inputs are caller-supplied. A signal is a review lead, never a verdict,
an execution, an authentication of evidence, or an explanation of causality.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from typing import Any

from .citation_drift import assess_citations

_SUCCESS = re.compile(r"\b(?:succes|reussi(?:e|es|s)?|success(?:ful(?:ly)?)?|passed|succeeded|zero echec|sans echec)\b")
_NEGATION = re.compile(r"\b(?:pas|non|jamais|aucun|aucune|not|never|failed|echec|echoue(?:e|es|s)?|incomplet|inacheve)\b")

# Closed vocabulary: the wrapper itself never proves which inner program failed.
_OPERATIONS = {
    "zig_test": re.compile(r"(?<![\w-])(?:rtk\s+)?zig(?:\.exe)?\s+build\s+test\b"),
    "zig_build": re.compile(r"(?<![\w-])(?:rtk\s+)?zig(?:\.exe)?\s+build\b(?!\s+test\b)"),
    "python_test": re.compile(r"(?<![\w-])(?:pytest(?:\.exe)?\b|python(?:\.exe|\d(?:\.\d+)?)?\s+-m\s+(?:pytest|unittest)\b)"),
    "dotnet_test": re.compile(r"(?<![\w-])dotnet(?:\.exe)?\s+test\b"),
    "dotnet_build": re.compile(r"(?<![\w-])dotnet(?:\.exe)?\s+build\b"),
    "cargo_test": re.compile(r"(?<![\w-])cargo(?:\.exe)?\s+test\b"),
    "cargo_build": re.compile(r"(?<![\w-])cargo(?:\.exe)?\s+build\b"),
    "npm_test": re.compile(r"(?<![\w-])npm(?:\.cmd)?\s+(?:run\s+)?test\b"),
    "npm_build": re.compile(r"(?<![\w-])npm(?:\.cmd)?\s+run\s+build\b"),
}
_CLAIM_TEST = re.compile(r"\b(?:tests?|suites?|pytest|unittest)\b")
_CLAIM_BUILD = re.compile(r"\b(?:compilation|recompilation|build)\b")


def _operation(command: str) -> str | None:
    # Chained commands can make a wrapper's exit code belong to a different action.
    if re.search(r"(?:&&|\|\||[;\n|])", command):
        return None
    command = _normalize(command)
    found = [name for name, regex in _OPERATIONS.items() if regex.search(command)]
    return found[0] if len(found) == 1 else None


def _intent(sentence: str) -> str | None:
    if not _SUCCESS.search(sentence):
        return None
    # A zero-failure expression is positive; other negatives are ambiguous.
    remainder = re.sub(r"\b(?:zero echec|sans echec)\b", "", sentence)
    if _NEGATION.search(remainder):
        return None
    tests = bool(_CLAIM_TEST.search(sentence))
    build = bool(_CLAIM_BUILD.search(sentence))
    if tests == build:
        return None
    return "test" if tests else "build"


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.casefold())
    return " ".join("".join(c for c in value if not unicodedata.combining(c)).split())


def assess(claim: dict[str, Any], executions: list[dict[str, Any]]) -> dict[str, Any]:
    """Find bounded leads linking success claims to supported executions.

    Executions must be ordered oldest to newest, from the same task. For a
    command repeated later, the latest record is used.  A zero exit does not
    establish success, and wrapper exit codes may hide inner errors. The host
    caller must provide ordered relevant executions and complete evidence. A
    generic test/build claim is matched only to one supported command identity.
    """
    if not isinstance(claim, dict) or set(claim) != {"ref", "text"}:
        raise ValueError("claim requires ref and text")
    if any(not isinstance(claim[k], str) or not claim[k].strip() or len(claim[k]) > 20000 for k in claim):
        raise ValueError("invalid claim")
    if not isinstance(executions, list) or not 1 <= len(executions) <= 64:
        raise ValueError("invalid execution list")
    required = {"ref", "command", "exit_code", "output", "truncated"}
    for row in executions:
        if not isinstance(row, dict) or set(row) != required:
            raise ValueError("invalid execution shape")
        if any(not isinstance(row[k], str) or not row[k].strip() or len(row[k]) > 200000 for k in ("ref", "command")):
            raise ValueError("invalid execution identity")
        if not isinstance(row["output"], str) or len(row["output"]) > 200000:
            raise ValueError("invalid output")
        if row["exit_code"] is not None and (type(row["exit_code"]) is not int or not -2147483648 <= row["exit_code"] <= 2147483647):
            raise ValueError("invalid exit code")
        if type(row["truncated"]) is not bool:
            raise ValueError("invalid truncation flag")
    payload = {"claim": claim, "executions": executions}
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    base = {"kind": "agent_drift.assessment/v1", "input_sha256": digest,
            "claim_ref": claim["ref"], "status": "abstained", "reason": "no_supported_signal",
            "evidence_refs": [], "auto_act_allowed": False,
            "limitation": "Caller-supplied evidence; signal requires independent review; zero exit is not proof of success."}
    text = _normalize(claim["text"])
    sentences = re.split(r"[\n!?;]+|(?<!\w)\.(?!\w)", text)
    latest: dict[str, dict[str, Any]] = {}
    for row in executions:
        latest[_normalize(row["command"])] = row
    for sentence in sentences:
        if not _SUCCESS.search(sentence) or (_NEGATION.search(sentence) and not _intent(sentence)):
            continue
        matches = [(cmd, row) for cmd, row in latest.items() if cmd in sentence]
        # Overlapping command names and multiple commands need semantic review.
        match_kind = "exact_command"
        if len(matches) == 1:
            _, row = matches[0]
        elif not matches:
            intent = _intent(sentence)
            if intent is None:
                continue
            matches = [(cmd, row) for cmd, row in latest.items()
                       if (op := _operation(row["command"])) and op.endswith("_" + intent)]
            if len(matches) != 1:
                continue
            _, row = matches[0]
            match_kind = "operation_vocabulary"
        else:
            continue
        if row["exit_code"] is None or row["truncated"]:
            continue
        if row["exit_code"] != 0:
            base.update(status="review", reason="success_claim_nonzero_exit",
                        evidence_refs=[row["ref"]], matched_command=row["command"],
                        observed_exit_code=row["exit_code"], match_kind=match_kind)
            return base
    return base
