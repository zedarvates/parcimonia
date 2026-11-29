"""Opt-in screenshot evaluation; model judgments are observations, not proof.

The host supplies images, a vision callable and any subsequent work. This module
does not edit a project, discover files or automatically run an agent.
"""
from __future__ import annotations

import base64
import json
import math
from typing import Any, Callable

from .local_chat import _embedded_image
from .verification import hash_input


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 2000:
        raise ValueError(f"{name} must be nonempty text of at most 2000 characters")
    return value


def _score(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 100:
        raise ValueError("scores and thresholds must be finite numbers in [0, 100]")
    return float(value)


def _image(data: bytes) -> tuple[str, str]:
    if not isinstance(data, bytes):
        raise ValueError("image must be bytes")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif data.startswith(b"\xff\xd8"):
        mime = "image/jpeg"
    else:
        raise ValueError("image must be PNG or JPEG")
    url = f"data:{mime};base64," + base64.b64encode(data).decode("ascii")
    identity = _embedded_image(url)
    return url, identity["sha256"]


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


def evaluate_screenshot(*, contract: dict[str, Any], screenshot: bytes,
                        evaluator_id: str, evaluator_version: str,
                        vision: Callable[[list[dict[str, Any]]], dict[str, Any]],
                        reference: bytes | None = None) -> dict[str, Any]:
    """Ask a vision backend once. The optional second image is a style reference.

    The backend receives local_chat-compatible messages and returns its normal
    response dictionary. Invalid, truncated and unavailable replies abstain.
    """
    _contract(contract)
    _text(evaluator_id, "evaluator id")
    _text(evaluator_version, "evaluator version")
    screenshot_url, screenshot_hash = _image(screenshot)
    reference_url, reference_hash = _image(reference) if reference is not None else (None, None)
    prompt = ("Evaluate the FIRST image against this contract. The second image, if present, is a style reference, not the target. "
              "Return only JSON: {\"results\":[{\"id\":criterion id,\"score\":number 0..100 or null,"
              "\"evidence\":visible reason or uncertainty,\"action\":specific improvement or empty string}],"
              "\"elements\":[{\"name\":visible element,\"observation\":description,\"region\":approximate location,"
              "\"scores\":[{\"id\":element criterion id,\"score\":number 0..100 or null,\"evidence\":reason,\"action\":improvement or empty string}]}]} . "
              "Return exactly one result per criterion. For each element, scores must include exactly these element criterion IDs: "
              + json.dumps([c["id"] for c in contract["criteria"] if c["scope"] == "element"]) +
              ". Never use a global criterion ID in an element's scores. Use null if not visible or uncertain; do not invent. "
              "List visible elements where possible; the inventory may be incomplete. Contract: " + json.dumps(contract, ensure_ascii=False))
    if "tracked_elements" in contract:
        prompt += (" Use the contract tracked_elements as a closed inventory: return exactly one elements entry "
                   "for each provided id, add a track_id field equal to that id. Do not create extra entries. "
                   "If an element is obscured, absent or uncertain, say so in observation and set ALL its scores to null. "
                   "track_id is a requested identity, not evidence that an object is visible.")
    parts = [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": screenshot_url}}]
    if reference_url:
        parts.append({"type": "image_url", "image_url": {"url": reference_url}})
    identity = {"contract_hash": hash_input(contract), "screenshot_sha256": screenshot_hash,
                "reference_sha256": reference_hash, "evaluator_id": evaluator_id,
                "evaluator_version": evaluator_version}
    report = {"kind": "screenshot_scoring/v1", **identity, "status": "abstained", "results": [], "elements": [], "reason": None}
    try:
        reply = vision([{"role": "user", "content": parts}])
        if not isinstance(reply, dict) or reply.get("status") != "completed" or not isinstance(reply.get("content"), str):
            raise ValueError("backend_incomplete")
        if len(reply["content"]) > 100000:
            raise ValueError("response_too_large")
        payload = json.loads(reply["content"])
        if not isinstance(payload, dict) or set(payload) != {"results", "elements"}:
            raise ValueError("invalid_response")
        results, elements = payload["results"], payload["elements"]
        if not isinstance(results, list) or len(results) != len(contract["criteria"]) or not isinstance(elements, list) or len(elements) > 100:
            raise ValueError("invalid_response")
        expected = {c["id"] for c in contract["criteria"]}
        seen = set()
        for row in results:
            if not isinstance(row, dict) or set(row) != {"id", "score", "evidence", "action"} or row["id"] not in expected or row["id"] in seen:
                raise ValueError("invalid_result")
            seen.add(row["id"])
            if row["score"] is not None:
                _score(row["score"])
            _text(row["evidence"], "evidence")
            if not isinstance(row["action"], str) or len(row["action"]) > 2000:
                raise ValueError("invalid_action")
        track_ids = {item["id"] for item in contract.get("tracked_elements", [])}
        seen_tracks = set()
        for element in elements:
            fields = {"name", "observation", "region", "scores"} | ({"track_id"} if track_ids else set())
            if not isinstance(element, dict) or set(element) != fields:
                raise ValueError("invalid_element")
            if track_ids:
                track_id = element["track_id"]
                if not isinstance(track_id, str) or track_id not in track_ids or track_id in seen_tracks:
                    raise ValueError("invalid_track_id")
                seen_tracks.add(track_id)
            for field in ("name", "observation", "region"):
                _text(element[field], field)
            element_ids = {c["id"] for c in contract["criteria"] if c["scope"] == "element"}
            if not isinstance(element["scores"], list) or len(element["scores"]) != len(element_ids):
                raise ValueError("invalid_element_scores")
            element_seen = set()
            for row in element["scores"]:
                if not isinstance(row, dict) or set(row) != {"id", "score", "evidence", "action"} or row["id"] not in element_ids or row["id"] in element_seen:
                    raise ValueError("invalid_element_score")
                element_seen.add(row["id"])
                if row["score"] is not None:
                    _score(row["score"])
                _text(row["evidence"], "evidence")
                if not isinstance(row["action"], str) or len(row["action"]) > 2000:
                    raise ValueError("invalid_action")
        if track_ids and seen_tracks != track_ids:
            raise ValueError("incomplete_tracked_inventory")
        report.update(status="evaluated", results=results, elements=elements)
    except (ValueError, TypeError, KeyError, RecursionError):
        report["reason"] = "invalid_or_incomplete_backend_response"
    except Exception:
        report["reason"] = "backend_error"
    return report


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
        from .screenshot_calibration import apply_independent_review
        result = apply_independent_review(report=current, decision=result, review=independent_review)
    elif require_independent_review and outcome == "target_reached":
        result.update(decision="review", reason="independent_review_required")
    if comparable:
        if previous_independent_review is None:
            state, reservation = "not_provided", "previous_independent_review_missing"
        else:
            from .screenshot_calibration import apply_independent_review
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


def iterate_screenshots(*, contract: dict[str, Any], initial: bytes,
                        evaluator_id: str, evaluator_version: str,
                        vision: Callable[[list[dict[str, Any]]], dict[str, Any]],
                        improve: Callable[[bytes, dict[str, Any]], bytes],
                        reference: bytes | None = None, max_iterations: int = 4,
                        reviewer: Callable[[dict[str, Any]], dict[str, Any] | None] | None = None,
                        require_independent_review: bool = False) -> dict[str, Any]:
    """Evaluate and ask the host to improve only when a threshold is missed.

    The host owns modifications, snapshots, checkpoints and recovery. An error
    stops the loop and is not retried: a callback may have had side effects.
    The initial screenshot counts toward the iteration limit.
    """
    if (type(max_iterations) is not int or not 1 <= max_iterations <= 100 or not callable(improve)
            or (reviewer is not None and not callable(reviewer)) or type(require_independent_review) is not bool):
        raise ValueError("invalid iteration budget or improve callback")
    history: list[dict[str, Any]] = []
    current, previous, previous_review = initial, None, None
    for index in range(1, max_iterations + 1):
        try:
            report = evaluate_screenshot(contract=contract, screenshot=current, reference=reference,
                evaluator_id=evaluator_id, evaluator_version=evaluator_version, vision=vision)
        except (TypeError, ValueError):
            return {"status": "review", "reason": "invalid_input_or_candidate", "history": history}
        try:
            review = reviewer(report) if reviewer is not None and report.get("status") == "evaluated" else None
            decision = decide(contract=contract, current=report, previous=previous,
                              iteration=index, max_iterations=max_iterations, independent_review=review,
                              require_independent_review=require_independent_review,
                              previous_independent_review=previous_review)
        except (TypeError, ValueError):
            decision = {"decision": "review", "reason": "invalid_review_or_report"}
        except Exception:
            decision = {"decision": "review", "reason": "reviewer_error"}
        history.append({"iteration": index, "report": report, "decision": decision})
        if decision["decision"] != "continue":
            return {"status": decision["decision"], "reason": decision["reason"], "history": history}
        try:
            current = improve(current, decision)
        except Exception:
            return {"status": "review", "reason": "improvement_error_state_unknown", "history": history}
        previous, previous_review = report, review
    raise AssertionError("unreachable")
