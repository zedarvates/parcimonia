"""Opt-in meta-loop pilot: observations, bounded proposals, reversible descriptors.

All observations and reviews are caller declarations. No tool, model, filesystem
or project is executed or changed. Trial/rollback affect JSON descriptors only.
"""
from __future__ import annotations

import copy
import math
import re
from typing import Any

from .verification import hash_input

_HASH = re.compile(r"^[a-f0-9]{64}$")
_STEPS = {
    "format_failures": "Inspecter les réponses brutes, renforcer le schéma demandé et vérifier les champs sans inventer de notes.",
    "unchanged_artifact": "Vérifier que l'étape de modification produit une nouvelle preuve avant de réévaluer.",
    "stagnation": "Formuler une modification ciblée et la vérifier sur des cas comparables avec une revue indépendante.",
    "regression": "Examiner la régression, conserver la meilleure version vérifiée et tester une correction ciblée.",
    "review_conflict": "Examiner la contradiction et demander une revue ou une vue complémentaire avant comparaison.",
}


def _hash(value: Any) -> bool:
    return isinstance(value, str) and bool(_HASH.fullmatch(value))


def _procedure(value: Any) -> None:
    if not isinstance(value, dict) or set(value) != {"goal", "constraints", "steps"}:
        raise ValueError("invalid procedure")
    if not isinstance(value["goal"], str) or not value["goal"].strip() or len(value["goal"]) > 2000:
        raise ValueError("invalid goal")
    for key in ("constraints", "steps"):
        rows = value[key]
        if not isinstance(rows, list) or len(rows) > 32 or any(not isinstance(x, str) or not x.strip() or len(x) > 2000 for x in rows):
            raise ValueError("invalid procedure list")
    if not value["steps"]:
        raise ValueError("empty procedure")


def assess(observations: list[dict[str, Any]], *, min_improvement: float = 1.0,
           target_score: float | None = None) -> dict[str, Any]:
    """Inspect ordered, caller-supplied iteration observations; never infer truth.

    Score stagnation needs a target, 3 distinct artifacts, identical declared
    comparison keys, clear reviews and verified results. Repeating one artifact is a
    separate procedural signal. Two invalid-format attempts are not scores.
    """
    if (not isinstance(observations, list) or not 1 <= len(observations) <= 64 or
        type(min_improvement) not in (int, float) or not math.isfinite(min_improvement) or not 0 <= min_improvement <= 100):
        raise ValueError("invalid observation budget or improvement")
    if target_score is not None and (type(target_score) not in (int,float) or not math.isfinite(target_score) or not 0 <= target_score <= 100):
        raise ValueError("invalid target score")
    required={"iteration", "execution_id", "artifact_sha256", "comparison_key", "status", "review", "score"}
    seen=set()
    for i, row in enumerate(observations, 1):
        if not isinstance(row, dict) or set(row) != required or row["iteration"] != i or type(row["iteration"]) is not int:
            raise ValueError("observations must be contiguous and ordered")
        if not _hash(row["execution_id"]) or row["execution_id"] in seen or not _hash(row["artifact_sha256"]) or not _hash(row["comparison_key"]):
            raise ValueError("invalid or duplicate observation identity")
        seen.add(row["execution_id"])
        if row["status"] not in ("verified", "invalid_format", "backend_error", "unknown") or row["review"] not in ("clear", "conflict", "unknown"):
            raise ValueError("invalid status or review")
        value=row["score"]
        if value is not None and (type(value) not in (int,float) or not math.isfinite(value) or not 0 <= value <= 100):
            raise ValueError("invalid score")
        if row["status"] != "verified" and value is not None:
            raise ValueError("unverified observations cannot carry scores")
    window=observations[-3:]
    signal="insufficient_evidence"
    if any(x["review"]=="conflict" for x in window):
        signal="review_conflict"
    elif len(observations)>=2 and len({x["comparison_key"] for x in observations[-2:]})==1 and all(x["status"]=="invalid_format" for x in observations[-2:]):
        signal="format_failures"
    elif len(observations)>=2 and len({x["comparison_key"] for x in observations[-2:]})==1 and all(x["status"]=="verified" for x in observations[-2:]) and len({x["artifact_sha256"] for x in observations[-2:]})==1:
        signal="unchanged_artifact"
    elif target_score is not None and len(window)==3 and all(x["status"]=="verified" and x["review"]=="clear" and x["score"] is not None for x in window):
        if len({x["comparison_key"] for x in window})==1 and len({x["artifact_sha256"] for x in window})==3:
            if window[-1]["score"] >= target_score:
                signal="target_met_declared"
            elif window[-1]["score"] < max(x["score"] for x in window[:-1]) - min_improvement:
                signal="regression"
            else:
                signal="stagnation" if max(x["score"] for x in window[1:])-window[0]["score"] <= min_improvement else "progress_observed"
    return {"kind":"meta_loop.assessment/v1", "signal":signal, "observation_hash":hash_input(observations),
            "window_execution_ids":[x["execution_id"] for x in window], "min_improvement":float(min_improvement), "target_score":target_score,
            "limitation":"Evidence, reviews and comparability are declared by the caller; no authorization or verified causality.",
            "auto_act_allowed":False}


def propose(procedure: dict[str, Any], assessment: dict[str, Any]) -> dict[str, Any]:
    """Make an inspectable, non-executable proposal, bound to current procedure."""
    _procedure(procedure)
    if not isinstance(assessment, dict) or assessment.get("kind") != "meta_loop.assessment/v1" or not _hash(assessment.get("observation_hash")):
        raise ValueError("invalid assessment")
    signal=assessment.get("signal")
    if signal not in _STEPS:
        return {"status":"abstained", "reason":"no_supported_revision", "auto_act_allowed":False}
    candidate=copy.deepcopy(procedure)
    if len(candidate["steps"])>=32 or _STEPS[signal] in candidate["steps"]:
        return {"status":"abstained", "reason":"budget_or_duplicate", "auto_act_allowed":False}
    candidate["steps"].append(_STEPS[signal]);_procedure(candidate)
    return {"status":"proposed", "signal":signal, "base_hash":hash_input(procedure),
            "observation_hash":assessment["observation_hash"], "candidate":candidate,
            "candidate_hash":hash_input(candidate), "auto_act_allowed":False}


def begin_trial(procedure: dict[str, Any], proposal: dict[str, Any], *, expected_base_hash: str) -> dict[str, Any]:
    """Explicit host invocation: start one descriptor-only trial, never execute it."""
    _procedure(procedure)
    if not isinstance(proposal,dict) or proposal.get("status")!="proposed" or expected_base_hash!=hash_input(procedure) or proposal.get("base_hash")!=expected_base_hash:
        raise ValueError("stale or invalid proposal")
    candidate=proposal.get("candidate");_procedure(candidate)
    if (proposal.get("signal") not in _STEPS or not _hash(proposal.get("observation_hash")) or
        proposal.get("candidate_hash")!=hash_input(candidate) or candidate["goal"]!=procedure["goal"] or
        candidate["constraints"]!=procedure["constraints"] or candidate["steps"]!=procedure["steps"]+[_STEPS[proposal["signal"]]]):
        raise ValueError("proposal changed protected fields or is invalid")
    return {"kind":"meta_loop.trial/v1", "status":"trial", "base":copy.deepcopy(procedure),
            "base_hash":expected_base_hash, "active":copy.deepcopy(candidate), "active_hash":hash_input(candidate),
            "observation_hash":proposal["observation_hash"], "auto_act_allowed":False}


def rollback(trial: dict[str, Any], *, expected_active_hash: str) -> dict[str, Any]:
    """Restore the exact prior descriptor only if the trial has not drifted."""
    if not isinstance(trial,dict) or trial.get("kind")!="meta_loop.trial/v1" or trial.get("status")!="trial":
        raise ValueError("active trial required")
    base,active=trial.get("base"),trial.get("active");_procedure(base);_procedure(active)
    if hash_input(base)!=trial.get("base_hash") or hash_input(active)!=trial.get("active_hash") or expected_active_hash!=trial.get("active_hash"):
        raise ValueError("trial changed; refuse rollback")
    return {"kind":"meta_loop.rollback/v1", "status":"rolled_back", "active":copy.deepcopy(base),
            "active_hash":hash_input(base), "reverted_hash":expected_active_hash,
            "observation_hash":trial["observation_hash"], "auto_act_allowed":False}
