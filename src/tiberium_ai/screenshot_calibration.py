"""Bounded threshold experiments against independent visual annotations.

This module does not infer visual truth or authorize a model's deployment.
"""
from __future__ import annotations

import math
import re
from typing import Any

from .verification import hash_input


def _validate(rows: list[dict[str, Any]]) -> None:
    if not isinstance(rows, list) or not 1 <= len(rows) <= 10000:
        raise ValueError("expected 1 to 10000 annotated observations")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"image_sha256", "group", "split", "score", "annotation"}:
            raise ValueError("invalid observation")
        image = row["image_sha256"]
        if not isinstance(image, str) or not re.fullmatch(r"[0-9a-f]{64}", image) or image in seen:
            raise ValueError("image hashes must be unique SHA-256 strings")
        seen.add(image)
        if not isinstance(row["group"], str) or not row["group"].strip() or len(row["group"]) > 200:
            raise ValueError("group must be nonempty")
        if row["split"] not in ("train", "test") or row["annotation"] not in ("defect", "clear", "uncertain"):
            raise ValueError("invalid split or annotation")
        score = row["score"]
        if score is not None and (type(score) not in (int, float) or not math.isfinite(score) or not 0 <= score <= 100):
            raise ValueError("score must be null or in [0,100]")
    train = {r["group"] for r in rows if r["split"] == "train"}
    test = {r["group"] for r in rows if r["split"] == "test"}
    if train & test:
        raise ValueError("train and test must have disjoint groups")


def evaluate_threshold(rows: list[dict[str, Any]], *, threshold: float) -> dict[str, Any]:
    """Compare accepted quality scores >= threshold with independent labels.

    A defect accepted as clear is a false acceptance, not an accuracy success.
    Uncertain labels and missing scores remain explicit and are not counted.
    """
    _validate(rows)
    if type(threshold) not in (int, float) or not math.isfinite(threshold) or not 0 <= threshold <= 100:
        raise ValueError("invalid threshold")
    result: dict[str, Any] = {"threshold": threshold, "splits": {}}
    for split in ("train", "test"):
        counts = {"defect_detected": 0, "false_accept": 0, "clear_accepted": 0,
                  "false_reject": 0, "uncertain_annotation": 0, "missing_score": 0}
        examples = []
        for row in (r for r in rows if r["split"] == split):
            if row["annotation"] == "uncertain":
                kind = "uncertain_annotation"
            elif row["score"] is None:
                kind = "missing_score"
            elif row["annotation"] == "defect":
                kind = "false_accept" if row["score"] >= threshold else "defect_detected"
            else:
                kind = "clear_accepted" if row["score"] >= threshold else "false_reject"
            counts[kind] += 1
            examples.append({"image_sha256": row["image_sha256"], "outcome": kind})
        n = counts["defect_detected"] + counts["false_accept"]
        result["splits"][split] = {"counts": counts, "defect_recall": counts["defect_detected"] / n if n else None,
                                    "examples": examples}
    return result


def calibrate_threshold(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Find a candidate using only training groups; report untouched test.

    Both classes are required in train AND test. Select the threshold with best
    balanced accuracy on train; ties prefer fewer false accepts, then the lower
    threshold. This is an experiment, not statistical certification.
    """
    _validate(rows)
    for split in ("train", "test"):
        labels = {r["annotation"] for r in rows if r["split"] == split and r["score"] is not None}
        if not {"defect", "clear"} <= labels:
            return {"status": "insufficient_evidence", "reason": "both_classes_required_per_split",
                    "candidate_threshold": None, "validation": None}
    choices = []
    train_scores = {float(r["score"]) for r in rows if r["split"] == "train" and r["score"] is not None}
    candidates = {0.0, 100.0} | train_scores | {math.nextafter(value, math.inf) for value in train_scores if value < 100}
    for threshold in sorted(candidates):
        stats = evaluate_threshold(rows, threshold=threshold)["splits"]["train"]["counts"]
        defects = stats["defect_detected"] + stats["false_accept"]
        clear = stats["clear_accepted"] + stats["false_reject"]
        balanced = (stats["defect_detected"] / defects + stats["clear_accepted"] / clear) / 2
        choices.append((balanced, -stats["false_accept"], -threshold, threshold))
    threshold = max(choices)[-1]
    return {"status": "experimental", "reason": "requires_independent_replication",
            "candidate_threshold": threshold, "validation": evaluate_threshold(rows, threshold=threshold)}


def apply_independent_review(*, report: dict[str, Any], decision: dict[str, Any],
                             review: dict[str, Any]) -> dict[str, Any]:
    """Escalate a decision using an explicitly supplied review bound to a report.

    This checks bindings and records a reviewer's declared contradiction. It
    neither authenticates the reviewer nor decides whether prose is true.
    """
    required = {"image_sha256", "report_hash", "reviewer", "annotation", "contradicts_model", "evidence"}
    if not isinstance(report, dict) or report.get("kind") != "screenshot_scoring/v1" or report.get("status") != "evaluated":
        raise ValueError("evaluated screenshot report required")
    if not isinstance(decision, dict) or decision.get("decision") not in ("continue", "review", "target_reached"):
        raise ValueError("invalid decision")
    if not isinstance(review, dict) or set(review) != required:
        raise ValueError("invalid review")
    if review["image_sha256"] != report.get("screenshot_sha256") or review["report_hash"] != hash_input(report):
        raise ValueError("review must match the image and exact report")
    if (not isinstance(review["reviewer"], str) or not review["reviewer"].strip()
            or not isinstance(review["evidence"], str) or not review["evidence"].strip()
            or review["annotation"] not in ("defect", "clear", "uncertain")
            or type(review["contradicts_model"]) is not bool):
        raise ValueError("invalid review content")
    result = dict(decision)
    if review["contradicts_model"] or review["annotation"] == "uncertain" or (review["annotation"] == "defect" and decision["decision"] == "target_reached"):
        result.update(decision="review", reason="independent_review_conflict_or_uncertainty")
    result["independent_review"] = dict(review)
    return result
