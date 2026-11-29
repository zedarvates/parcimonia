"""Vendored deterministic screenshot decision subset; no image or model access."""
from __future__ import annotations
import hashlib, json, math
from typing import Any

def hash_input(value: Any) -> str:
    """Return the sha256 of the canonical JSON form of `value`."""
    canonical = _canonical(value)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

def _canonical(value: Any) -> str:
    try:
        return json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "input must be JSON-serialisable with finite numbers."
        ) from exc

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

def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 2000:
        raise ValueError(f"{name} must be nonempty text of at most 2000 characters")
    return value

def _score(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 100:
        raise ValueError("scores and thresholds must be finite numbers in [0, 100]")
    return float(value)

def _contract(contract: dict[str, Any]) -> None:
    if not isinstance(contract, dict) or set(contract) not in ({"objective", "criteria", "style"}, {"objective", "criteria", "style", "tracked_elements"}):
        raise ValueError("contract requires objective, criteria and style")
    _text(contract["objective"], "objective")
    _text(contract["style"], "style")
    if "tracked_elements" in contract:
        tracked = contract["tracked_elements"]
        if not isinstance(tracked, list) or not 1 <= len(tracked) <= 30:
            raise ValueError("tracked_elements must contain 1 to 30 entries")
        names = set()
        for item in tracked:
            if not isinstance(item, dict) or set(item) != {"id", "description"}:
                raise ValueError("invalid tracked element")
            key = _text(item["id"], "tracked element id")
            _text(item["description"], "tracked element description")
            if key in names:
                raise ValueError("duplicate tracked element id")
            names.add(key)
    criteria = contract["criteria"]
    if not isinstance(criteria, list) or not 1 <= len(criteria) <= 30:
        raise ValueError("criteria must contain 1 to 30 entries")
    ids = set()
    for criterion in criteria:
        if not isinstance(criterion, dict) or set(criterion) != {"id", "scope", "question", "threshold"}:
            raise ValueError("invalid criterion")
        key = _text(criterion["id"], "criterion id")
        if key in ids or criterion["scope"] not in ("global", "element"):
            raise ValueError("duplicate id or invalid scope")
        ids.add(key)
        _text(criterion["question"], "question")
        _score(criterion["threshold"])
    if not any(c["scope"] == "global" for c in criteria) or not any(c["scope"] == "element" for c in criteria):
        raise ValueError("at least one global and one element criterion are required")

def _validate_evaluated_report(contract: dict[str, Any], report: dict[str, Any]) -> None:
    """Validate caller-supplied report contents before using them as scores."""
    digest = report.get('screenshot_sha256')
    if not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
        raise ValueError('invalid screenshot hash')
    reference = report.get('reference_sha256')
    if reference is not None and (not isinstance(reference, str) or len(reference) != 64 or any(c not in '0123456789abcdef' for c in reference)):
        raise ValueError('invalid reference hash')
    _text(report.get('evaluator_id'), 'evaluator id')
    _text(report.get('evaluator_version'), 'evaluator version')
    criteria = {c['id'] for c in contract['criteria']}
    element_ids = {c['id'] for c in contract['criteria'] if c['scope'] == 'element'}
    tracks = {e['id'] for e in contract.get('tracked_elements', [])}
    def rows(value: Any, expected: set[str]) -> None:
        if not isinstance(value, list) or len(value) != len(expected):
            raise ValueError('invalid report scores')
        seen: set[str] = set()
        for row in value:
            if not isinstance(row, dict) or set(row) != {'id', 'score', 'evidence', 'action'}:
                raise ValueError('invalid report score')
            if row['id'] not in expected or row['id'] in seen:
                raise ValueError('invalid report score id')
            seen.add(row['id'])
            if row['score'] is not None:
                _score(row['score'])
            _text(row['evidence'], 'evidence')
            if not isinstance(row['action'], str) or len(row['action']) > 2000:
                raise ValueError('invalid action')
    rows(report.get('results'), criteria)
    elements = report.get('elements')
    if not isinstance(elements, list) or len(elements) > 100:
        raise ValueError('invalid report elements')
    seen_tracks: set[str] = set()
    for element in elements:
        fields = {'name', 'observation', 'region', 'scores'} | ({'track_id'} if tracks else set())
        if not isinstance(element, dict) or set(element) != fields:
            raise ValueError('invalid report element')
        for field in ('name', 'observation', 'region'):
            _text(element[field], field)
        if tracks:
            track = element['track_id']
            if not isinstance(track, str) or track not in tracks or track in seen_tracks:
                raise ValueError('invalid track id')
            seen_tracks.add(track)
        rows(element['scores'], element_ids)
    if tracks and tracks != seen_tracks:
        raise ValueError('incomplete tracked inventory')

def decide(*, contract: dict[str, Any], current: dict[str, Any],
           previous: dict[str, Any] | None = None, iteration: int = 1,
           max_iterations: int = 4, independent_review: dict[str, Any] | None = None,
           require_independent_review: bool = False,
           previous_independent_review: dict[str, Any] | None = None) -> dict[str, Any]:
    """Compare same-contract judgments and recommend continue, review or stop.

    This advisory decision never performs the work and cannot guarantee that
    two screenshots show the same scene; the caller must ensure comparability.
    """
    _contract(contract)
    if type(require_independent_review) is not bool:
        raise ValueError("require_independent_review must be boolean")
    if type(iteration) is not int or type(max_iterations) is not int or not 1 <= iteration <= max_iterations <= 100:
        raise ValueError("invalid iteration budget")
    if not isinstance(current, dict) or current.get("kind") != "screenshot_scoring/v1" or current.get("contract_hash") != hash_input(contract):
        raise ValueError("current report does not match contract")
    comparable = previous is not None and all(previous.get(k) == current.get(k) for k in
        ("kind", "contract_hash", "reference_sha256", "evaluator_id", "evaluator_version")) and previous.get("status") == "evaluated"
    if previous_independent_review is not None and not comparable:
        raise ValueError("previous review requires a comparable previous report")
    prior = {r["id"]: r for r in previous["results"]} if comparable else {}
    if current.get("status") != "evaluated":
        return {"decision": "review", "reason": "evaluation_unavailable", "progress": [], "comparable": False}
    _validate_evaluated_report(contract, current)
    if comparable:
        _validate_evaluated_report(contract, previous)
    rows = {r["id"]: r for r in current["results"]}
    if set(rows) != {c["id"] for c in contract["criteria"]} or len(rows) != len(current["results"]):
        raise ValueError("invalid current results")
    progress = []
    for criterion in contract["criteria"]:
        row = rows[criterion["id"]]
        score = None if row["score"] is None else _score(row["score"])
        old = prior.get(criterion["id"], {}).get("score")
        old = None if old is None else _score(old)
        progress.append({"id": criterion["id"], "scope": criterion["scope"], "score": score,
                         "threshold": criterion["threshold"], "previous": old,
                         "delta": None if score is None or old is None else score - old,
                         "met": None if score is None else score >= criterion["threshold"],
                         "evidence": row["evidence"], "action": row["action"]})
    # Match only exact normalized names when unique on both sides. A name is
    # not a persistent object identity; movement, grouping and changed labels
    # can make the match misleading even when the text is identical.
    element_criteria = {c["id"]: c for c in contract["criteria"] if c["scope"] == "element"}
    fixed_inventory = "tracked_elements" in contract
    def key(element: dict[str, Any]) -> str:
        return element["track_id"] if fixed_inventory else " ".join(element["name"].casefold().split())
    old_elements = previous.get("elements", []) if comparable else []
    new_elements = current["elements"]
    old_counts = {key(e): sum(key(other) == key(e) for other in old_elements) for e in old_elements}
    new_counts = {key(e): sum(key(other) == key(e) for other in new_elements) for e in new_elements}
    old_unique = {key(e): e for e in old_elements if old_counts[key(e)] == 1}
    tracked = []
    for element in current["elements"]:
        name = key(element)
        match = old_unique.get(name) if new_counts[name] == 1 else None
        match_state = (("matched_by_track_id" if fixed_inventory else "matched_by_name") if match else "ambiguous" if old_counts.get(name, 0) > 1 or new_counts[name] > 1 else "new_or_unmatched") if comparable else "no_comparable_baseline"
        tracked.append({"name": element["name"], "region": element["region"], "match": match_state,
                        "track_id": element.get("track_id"), "previous_region": match["region"] if match else None})
        old_scores = {row["id"]: row for row in match["scores"]} if match else {}
        for row in element["scores"]:
            criterion = element_criteria[row["id"]]
            value = None if row["score"] is None else _score(row["score"])
            old_value = old_scores.get(row["id"], {}).get("score")
            old_value = None if old_value is None else _score(old_value)
            progress.append({"id": row["id"], "scope": "element", "element": element["name"],
                             "track_id": element.get("track_id"),
                             "region": element["region"], "score": value, "threshold": criterion["threshold"],
                             "previous": old_value, "delta": None if value is None or old_value is None else value - old_value,
                             "match": match_state, "met": None if value is None else value >= criterion["threshold"],
                             "evidence": row["evidence"], "action": row["action"]})
    missing = [{"name": e["name"], "region": e["region"], "status": "not_identified_in_current"}
               for e in old_elements if key(e) not in new_counts] if comparable else []
    tracking = {"elements": tracked, "missing": missing,
                "same_capture": current.get("screenshot_sha256") == previous.get("screenshot_sha256") if comparable else None,
                "limitation": "Track IDs are requested labels, not proof of object identity, visibility or scene comparability."}
    if not current["elements"]:
        outcome, reason = "review", "no_elements_identified"
    elif any(r["met"] is None for r in progress):
        outcome, reason = "review", "criteria_unknown"
    elif comparable and (missing or any(item["match"] == "ambiguous" for item in tracked)):
        outcome, reason = "review", "element_tracking_incomplete"
    elif tracking["same_capture"]:
        outcome, reason = "review", "unchanged_capture_requires_review"
    elif all(r["met"] for r in progress):
        outcome, reason = "target_reached", "all_criteria_met"
    elif iteration >= max_iterations:
        outcome, reason = "review", "iteration_budget_exhausted"
    else:
        outcome, reason = "continue", "criteria_below_threshold"
    result = {"decision": outcome, "reason": reason, "progress": progress, "comparable": comparable, "tracking": tracking}
    if independent_review is not None:
        result = apply_independent_review(report=current, decision=result, review=independent_review)
    elif require_independent_review and outcome == "target_reached":
        result.update(decision="review", reason="independent_review_required")
    if comparable:
        if previous_independent_review is None:
            state, reservation = "not_provided", "previous_independent_review_missing"
        else:
            thresholds = {c["id"]: c["threshold"] for c in contract["criteria"]}
            prior_rows = list(previous["results"]) + [r for e in previous["elements"] for r in e["scores"]]
            prior_met = bool(previous["elements"]) and all(r["score"] is not None and r["score"] >= thresholds[r["id"]] for r in prior_rows)
            checked = apply_independent_review(report=previous, decision={"decision": "target_reached" if prior_met else "continue"},
                                               review=previous_independent_review)
            state = "conflict_or_uncertain" if checked["decision"] == "review" else "no_declared_conflict"
            reservation = "previous_review_conflict_or_uncertainty" if state == "conflict_or_uncertain" else None
        result["tracking"]["previous_review_status"] = state
        result["progress_reservations"] = [reservation] if reservation else []
        if reservation and result["decision"] != "review":
            result.update(decision="review", reason=reservation)
    return result
