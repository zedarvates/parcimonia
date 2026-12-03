"""Advisory test planning over caller-declared hypothesis partitions.

No test is run here. A partition's worst branch describes only its declared
model; it does not establish exhaustive causes, real test quality, probability
or measured information gain. The existing observation reviewer preserves the
supplied report states, including failures. Explicit ``now`` makes this pure
calculation deterministic; otherwise the existing reviewer reads its clock.
"""
from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from fractions import Fraction
from math import ceil, inf, nextafter

from .decision_json import canonical_digest as digest, canonical_json
from .compute_advisor import fields, number
from .observation_review import NEEDS_OBSERVATION, review_observations


MAX_INPUT_BYTES = 1024 ** 2
MAX_INPUT_NODES = 65536
MODEL_FIELDS = (
    "schema", "task_id", "task_revision", "revision",
    "observation_request_sha256", "cost_unit", "hypothesis_ids", "probes",
)
PROBE_MODEL_FIELDS = (
    "id", "estimated_cost", "unmodelled_outcome_possible", "outcomes",
)


def _label(value, name):
    if (not isinstance(value, str) or not 1 <= len(value) <= 128
            or not value.isprintable() or not value.strip()):
        raise ValueError(f"{name}: bounded nonempty printable label required")


def _bounded(value):
    # Count serialized occurrences, including shared Python objects and keys,
    # before canonical JSON can expand them. Use a conservative encoded upper
    # bound for plain JSON values and byte-exact encoding near the limit.
    pending = [(value, 0)]
    visited = 0
    minimum_bytes = 0
    maximum_bytes = 0
    plain_values = True
    while pending:
        item, depth = pending.pop()
        kind = type(item)
        visited += 1
        minimum_bytes += 1
        if visited > MAX_INPUT_NODES:
            raise ValueError("probe planning input exceeds the traversal budget")
        if depth > 32:
            raise ValueError("probe planning input is nested too deeply")
        if isinstance(item, str):
            if len(item) > MAX_INPUT_BYTES:
                raise ValueError("probe planning input exceeds 1 MiB")
            try:
                minimum_bytes += len(item.encode("utf-8"))
            except UnicodeError:
                raise ValueError("probe planning input must be finite JSON") from None
            # A code point needs at most six bytes including control escapes.
            maximum_bytes += 2 + 6 * len(item)
            plain_values = plain_values and kind is str
        elif item is None or kind is bool:
            maximum_bytes += 5
        elif isinstance(item, (int, float)):
            number(item, "input number")
            maximum_bytes += 32
            plain_values = plain_values and (kind is int or kind is float)
        elif isinstance(item, (dict, list, tuple, Mapping)):
            if len(item) > 256:
                raise ValueError("probe planning collection exceeds 256 entries")
            if kind is dict or isinstance(item, Mapping):
                maximum_bytes += 2 + 2 * len(item)
                pending.extend((key, depth + 1) for key in item)
                pending.extend((child, depth + 1) for child in item.values())
                plain_values = plain_values and kind is dict and all(type(key) is str for key in item)
            else:
                maximum_bytes += 2 + len(item)
                pending.extend((child, depth + 1) for child in item)
                plain_values = plain_values and (kind is list or kind is tuple)
        else:
            plain_values = False
        if minimum_bytes > MAX_INPUT_BYTES:
            raise ValueError("probe planning input exceeds 1 MiB")
    if plain_values and maximum_bytes <= MAX_INPUT_BYTES:
        return
    try:
        encoded = canonical_json(value).encode("utf-8")
    except (TypeError, UnicodeError, ValueError):
        raise ValueError("probe planning input must be finite JSON") from None
    if len(encoded) > MAX_INPUT_BYTES:
        raise ValueError("probe planning input exceeds 1 MiB")


def _ids(value, name, minimum, maximum):
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        raise ValueError(f"{name}: invalid list size")
    for identifier in value:
        _label(identifier, name)
    if len(set(value)) != len(value):
        raise ValueError(f"{name}: duplicate label")
    return set(value)


def _validate_model(model, request, request_hash, *, verification_only=False):
    fields(model, MODEL_FIELDS)
    if model["schema"] != "parcimonia.probe-planning-model/v1":
        raise ValueError("unsupported probe planning model schema")
    for name in ("task_id", "task_revision", "revision", "cost_unit"):
        _label(model[name], name)
    if (model["task_id"] != request["task_id"]
            or model["task_revision"] != request["task_revision"]
            or model["observation_request_sha256"] != request_hash):
        raise ValueError("planning model does not bind the exact observation request")
    hypotheses = _ids(model["hypothesis_ids"], "hypothesis IDs", 1 if verification_only else 2, 64)
    if not isinstance(model["probes"], list) or len(model["probes"]) > 32:
        raise ValueError("at most 32 probe models required")
    known_probes = {probe["id"] for probe in request["probes"]}
    models = {}
    for probe in model["probes"]:
        fields(probe, PROBE_MODEL_FIELDS)
        _label(probe["id"], "probe model ID")
        if probe["id"] in models or probe["id"] not in known_probes:
            raise ValueError("probe model IDs must be unique and declared in the request")
        number(probe["estimated_cost"], "estimated cost", optional=True)
        if type(probe["unmodelled_outcome_possible"]) is not bool:
            raise ValueError("unmodelled outcome flag must be a boolean")
        outcomes = probe["outcomes"]
        if not isinstance(outcomes, list) or not 1 <= len(outcomes) <= 64:
            raise ValueError("a probe requires 1..64 declared outcome groups")
        outcome_ids, partition = set(), set()
        for outcome in outcomes:
            fields(outcome, ("id", "hypothesis_ids"))
            _label(outcome["id"], "outcome ID")
            if outcome["id"] in outcome_ids:
                raise ValueError("duplicate outcome ID")
            outcome_ids.add(outcome["id"])
            group = _ids(outcome["hypothesis_ids"], "outcome hypothesis IDs", 1, 64)
            if group - hypotheses or partition.intersection(group):
                raise ValueError("outcome groups must partition the declared hypotheses")
            partition.update(group)
        if partition != hypotheses:
            raise ValueError("outcome partition must cover every declared hypothesis")
        models[probe["id"]] = probe
    return models


def _frontier_ids(candidates):
    names = ("worst_case_remaining_hypotheses", "estimated_latency_ms", "estimated_cost")
    eligible = [row for row in candidates if row["selectable"]]
    comparable = {}
    for row in eligible:
        score = tuple(row[name] for name in names)
        if None not in score:
            comparable[row["id"]] = score

    # Python compares finite ints and floats without rounding ints to float.
    # Exact rational arithmetic is still needed for cumulative budget sums.
    dominated = {
        identifier
        for identifier, score in comparable.items()
        if any(other != score and all(left <= right for left, right in zip(other, score))
               for other in comparable.values())
    }
    return [row["id"] for row in eligible if row["id"] not in dominated]


def _estimated_number(value):
    return int(value) if value.denominator == 1 else float(value)


def _budget_revision_options(candidates, budget):
    if not budget["receipts"]:
        return []
    prefix = digest(budget["receipts"])
    fields_by_dimension = {"cost": ("estimated_cost", "max_total_estimated_cost"),
                           "latency": ("estimated_latency_ms", "max_total_estimated_latency_ms")}
    options = []
    for row in candidates:
        revision = {"expected_reviewed_receipts_sha256": prefix}
        for dimension, limit in budget["limits"].items():
            estimate_field, limit_field = fields_by_dimension[dimension]
            estimate = row[estimate_field]
            if estimate is None:
                break
            required = budget["spent"][dimension] + Fraction(estimate)
            if required > 10 ** 18:
                break
            if required > Fraction(limit):
                rounded = float(required)
                if Fraction(rounded) < required:
                    rounded = nextafter(rounded, inf)
                # Integers are exact beyond the range of consecutive floats.
                revision[limit_field] = min(ceil(required), rounded)
        else:
            if len(revision) > 1:
                options.append({"probe_id": row["id"], "budget_revision": revision})
    return options


def _chain_budget_report(budget):
    report = {
        "limits": dict(budget["limits"]),
        "reviewed_estimates": {name: _estimated_number(spent) for name, spent in budget["spent"].items()},
        "remaining_estimates": {name: _estimated_number(Fraction(limit) - budget["spent"][name])
                                for name, limit in budget["limits"].items()},
        "reviewed_receipts_sha256": digest(budget["receipts"]),
    }
    if budget["revisions"]:
        report["revisions_sha256"] = digest(budget["revisions"])
    return report


def _revise_chain_budget(budget, revision):
    fields(revision, ("expected_reviewed_receipts_sha256",),
           ("max_total_estimated_cost", "max_total_estimated_latency_ms"))
    if budget is None or not budget["receipts"]:
        raise ValueError("budget revision requires an existing budget and reviewed receipts")
    if revision["expected_reviewed_receipts_sha256"] != digest(budget["receipts"]):
        raise ValueError("budget revision does not bind the reviewed receipt prefix")
    updates = {}
    for name, field in (("cost", "max_total_estimated_cost"), ("latency", "max_total_estimated_latency_ms")):
        if field in revision:
            limit = number(revision[field], "revised estimated " + name)
            if name not in budget["limits"] or Fraction(limit) <= Fraction(budget["limits"][name]):
                raise ValueError("budget revision must raise an existing limit")
            updates[name] = limit
    if not updates:
        raise ValueError("budget revision must raise an existing limit")
    budget["limits"].update(updates)
    budget["revisions"].append(digest(revision))


def plan_observation_probes(observation_request, planning_model, *,
                            max_estimated_latency_ms=None,
                            max_estimated_cost=None, now=None, _verification_only=False, _coverage=False,
                            _chain_budget=None, _preferred_probe_id=None):
    """Propose a test or retain Pareto alternatives from a declared model.

    The request is reviewed afresh by ``review_observations``. The model must
    name that exact request's task, revision and canonical SHA-256; it does not
    authenticate its caller or establish that the hypotheses are exhaustive.
    Each modelled probe declares a complete disjoint partition. Its smallest
    elimination *within that declaration* is N minus the largest outcome group.
    A possible unmodelled outcome makes that metric unknown and unselectable.

    Hard caps compare only supplied estimates and refuse unknown estimates.
    Without caps an unknown cost remains incomparable, never a zero cost.
    A unique Pareto row is a proposal; multiple rows need an explicit preference
    outside this function. Existing failure/ready states suppress new proposals.
    There are no model, file, network, reservation, execution or retry calls.
    """
    _bounded({"observation_request": observation_request, "planning_model": planning_model,
              "max_estimated_latency_ms": max_estimated_latency_ms,
              "max_estimated_cost": max_estimated_cost, "now": now})
    number(max_estimated_latency_ms, "estimated latency cap", optional=True)
    number(max_estimated_cost, "estimated cost cap", optional=True)
    observation_review = review_observations(observation_request, now=now)
    request_hash = digest(observation_request)
    models = _validate_model(planning_model, observation_request, request_hash,
                             verification_only=_verification_only or _coverage)
    unresolved = {row["id"] for row in observation_review["requirements"]
                  if row["state"] in NEEDS_OBSERVATION}
    count = len(planning_model["hypothesis_ids"])
    candidates = []
    confirmation_ids = set()
    for probe in sorted(observation_request["probes"], key=lambda row: row["id"]):
        model = models.get(probe["id"])
        covered = sorted(unresolved.intersection(probe["requirement_ids"]))
        reasons = []
        if not covered:
            reasons.append("no_unresolved_requirement")
        if model is None:
            reasons.append("probe_model_missing")
        elif model["unmodelled_outcome_possible"]:
            reasons.append("unmodelled_outcome_possible")
        if _coverage and model is not None:
            branch_ids = {row["id"] for row in model["outcomes"]}
            if len(probe["requirement_ids"]) != 1 or branch_ids not in ({"pass"}, {"pass", "fail"}):
                reasons.append("coverage_requires_single_requirement_with_pass")
            elif branch_ids == {"pass"}:
                confirmation_ids.add(probe["id"])
        elif _chain_budget is not None and model is not None:
            if len(probe["requirement_ids"]) != 1 or {row["id"] for row in model["outcomes"]} != {"pass", "fail"}:
                reasons.append("binary_chain_requires_single_requirement_and_two_branches")
        worst_remaining = None
        eliminated = None
        if model is not None and not model["unmodelled_outcome_possible"]:
            worst_remaining = max(len(outcome["hypothesis_ids"]) for outcome in model["outcomes"])
            eliminated = count - worst_remaining
            if eliminated == 0 and not (_verification_only or probe["id"] in confirmation_ids):
                reasons.append("no_declared_discrimination")
        cost = model["estimated_cost"] if model is not None else None
        latency = probe["estimated_latency_ms"]
        for estimate, cap, name in ((cost, max_estimated_cost, "cost"),
                                    (latency, max_estimated_latency_ms, "latency")):
            if cap is not None:
                if estimate is None:
                    reasons.append(name + "_estimate_unknown_under_cap")
                elif Fraction(estimate) > Fraction(cap):
                    reasons.append(name + "_estimate_exceeds_cap")
            if _chain_budget is not None and name in _chain_budget["limits"]:
                if estimate is None:
                    reasons.append(name + "_estimate_unknown_under_total_cap")
                elif _chain_budget["spent"][name] + Fraction(estimate) > Fraction(_chain_budget["limits"][name]):
                    reasons.append(name + "_estimate_exceeds_total_cap")
        if observation_review["status"] == "blocked":
            reasons.append("observation_blocked")
        candidates.append({
            "id": probe["id"], "requirement_ids": covered,
            "estimated_latency_ms": latency, "estimated_cost": cost,
            "unmodelled_outcome_possible": model["unmodelled_outcome_possible"] if model else None,
            "hypothesis_count": count,
            "worst_case_remaining_hypotheses": worst_remaining,
            "worst_case_eliminated_hypotheses": eliminated,
            "selectable": not reasons, "reasons": sorted(reasons),
        })
    front = _frontier_ids(candidates)
    if observation_review["status"] in ("blocked", "ready"):
        status = observation_review["status"]
    else:
        status = "abstained" if not front else "proposed" if len(front) == 1 else "needs_preference"
    if _preferred_probe_id is not None:
        _label(_preferred_probe_id, "preferred probe ID")
        if status not in ("proposed", "needs_preference") or _preferred_probe_id not in front:
            raise ValueError("preferred probe is not on the admissible frontier")
        if not _coverage:
            declaration = next(row for row in observation_request["probes"] if row["id"] == _preferred_probe_id)
            branches = {row["id"] for row in models[_preferred_probe_id]["outcomes"]}
            if len(declaration["requirement_ids"]) != 1 or branches != {"pass", "fail"}:
                raise ValueError("preferred probe must support binary receipt review")
        status = "proposed"
    chosen = (_preferred_probe_id or front[0]) if status == "proposed" else None
    selected = next((row for row in candidates if row["id"] == chosen), None)
    result = {
        "schema": "parcimonia.observation-probe-plan/v1", "status": status,
        "task_id": observation_request["task_id"], "task_revision": observation_request["task_revision"],
        "reviewed_at": observation_review["reviewed_at"],
        "observation_request_sha256": request_hash, "planning_model_sha256": digest(planning_model),
        "planning_model_revision": planning_model["revision"],
        "observation_review": observation_review, "observation_review_sha256": digest(observation_review),
        "cost_unit": planning_model["cost_unit"],
        "max_estimated_latency_ms": max_estimated_latency_ms, "max_estimated_cost": max_estimated_cost,
        "candidates": candidates, "frontier_probe_ids": front, "next_probe": selected,
        "selection_method": "declared_worst_branch_and_estimated_latency_cost_pareto",
        "model_trust": "host_declared_not_independently_verified",
        "evidence_trust": observation_review["evidence_trust"],
        "information_gain": "conditional_on_declared_partition_not_measured",
        "auto_act_allowed": False, "reservation_performed": False, "execution_performed": False,
        "measured_savings": None,
    }
    if _coverage:
        result["objective"] = "verify_requirements"
    if _preferred_probe_id is not None:
        result["preferred_probe_id"] = _preferred_probe_id
    if _chain_budget is not None:
        result["chain_budget"] = _chain_budget_report(_chain_budget)
    if _verification_only or (selected is not None and selected["id"] in confirmation_ids):
        result["verification_only"] = True
    result["report_sha256"] = digest(result)
    return result


def review_binary_probe_result(observation_request, planning_model, receipt, *,
                               expected_plan_sha256, planned_at, now=None,
                               max_estimated_latency_ms=None, max_estimated_cost=None,
                               _verification_only=False, _coverage=False, _chain_budget=None,
                               preferred_probe_id=None):
    """Apply a fresh pass/fail observation to a pinned, single-requirement probe.

    The outcome is derived from the observation reviewer, never selected by
    the caller as a separate outcome ID. Remaining hypotheses are conditional
    on the declared partition. A failed requirement still blocks readiness.
    """
    _bounded(receipt)
    fields(receipt, ("schema", "plan_sha256", "probe_id", "observation"))
    if receipt["schema"] != "parcimonia.binary-probe-receipt/v1":
        raise ValueError("unsupported binary probe receipt schema")
    number(planned_at, "plan time")
    plan = plan_observation_probes(
        observation_request, planning_model, max_estimated_latency_ms=max_estimated_latency_ms,
        max_estimated_cost=max_estimated_cost, now=planned_at, _verification_only=_verification_only, _coverage=_coverage,
        _chain_budget=_chain_budget, _preferred_probe_id=preferred_probe_id,
    )
    if expected_plan_sha256 != plan["report_sha256"] or receipt["plan_sha256"] != expected_plan_sha256:
        raise ValueError("binary probe receipt does not bind the exact plan")
    probe = plan["next_probe"]
    if probe is None or receipt["probe_id"] != probe["id"]:
        raise ValueError("binary probe receipt does not name the proposed probe")
    declared = next(row for row in observation_request["probes"] if row["id"] == probe["id"])
    if len(declared["requirement_ids"]) != 1:
        raise ValueError("binary result review requires a single-requirement probe")
    requirement_id, = declared["requirement_ids"]
    model = next(row for row in planning_model["probes"] if row["id"] == probe["id"])
    branches = {row["id"]: row["hypothesis_ids"] for row in model["outcomes"]}
    verification_only = plan.get("verification_only", False)
    if branches.keys() != ({"pass"} if verification_only else {"pass", "fail"}):
        raise ValueError("binary result review requires pass and fail branches")

    observation = receipt["observation"]
    if not isinstance(observation, dict) or observation.get("requirement_id") != requirement_id:
        raise ValueError("observed requirement does not match the proposed probe")
    number(observation.get("observed_at"), "observation time")
    if observation["observed_at"] <= planned_at:
        raise ValueError("observation must be recorded after the plan")
    updated_request = {**observation_request, "observations": [*observation_request["observations"], observation]}
    review = review_observations(updated_request, now=now)
    if review["reviewed_at"] < planned_at:
        raise ValueError("result review cannot predate the plan")
    evidence = next(row for row in review["requirements"] if row["id"] == requirement_id)
    observed = observation["id"] in evidence["observation_ids"]
    usable = observed and evidence["state"] in branches
    conflict = verification_only and observed and evidence["state"] == "fail"
    all_hypotheses = set(planning_model["hypothesis_ids"])
    remaining = set(branches[evidence["state"]]) if usable else all_hypotheses
    result = {
        "schema": "parcimonia.binary-probe-result-review/v1",
        "status": ("model_conflict" if conflict else "undetermined" if not usable
                   else "confirmed" if verification_only else "narrowed"),
        "plan_sha256": expected_plan_sha256, "receipt_sha256": digest(receipt),
        "probe_id": probe["id"], "requirement_id": requirement_id,
        "outcome": evidence["state"] if usable or conflict else None,
        "remaining_hypothesis_ids": sorted(remaining),
        "excluded_hypothesis_ids": sorted(all_hypotheses - remaining),
        "observation_review": review, "observation_review_sha256": digest(review),
        "model_trust": plan["model_trust"], "evidence_trust": review["evidence_trust"],
        "auto_act_allowed": False,
    }
    if _chain_budget is not None:
        result["estimated_cost"] = probe["estimated_cost"]
        result["estimated_latency_ms"] = probe["estimated_latency_ms"]
    result["report_sha256"] = digest(result)
    return result


def _two_probe_options(probes, cost_cap, latency_cap, *, allow_confirmation):
    for first_id, (passed, failed, cost, latency, requirement) in probes.items():
        yield first_id, None, (max(len(passed), len(failed)), cost, latency)
        for second_id, (second_pass, _, second_cost, second_latency, second_requirement) in probes.items():
            if requirement == second_requirement:
                continue
            total_cost, total_latency = cost + second_cost, latency + second_latency
            if total_cost > cost_cap or total_latency > latency_cap:
                continue
            pass_count = len(passed & second_pass)
            fail_count = len(passed) - pass_count
            if pass_count and (fail_count or allow_confirmation):
                yield first_id, second_id, (max(len(failed), pass_count, fail_count), total_cost, total_latency)


def _two_probe_score(score, cover_requirements):
    if score is None:
        return None
    unverified, remaining, cost, latency = score
    result = {
        "worst_remaining_hypotheses": remaining,
        "estimated_total_cost": _estimated_number(cost),
        "estimated_total_latency_ms": _estimated_number(latency),
    }
    if cover_requirements:
        result["remaining_requirements_after_pass"] = unverified
    return result


def advise_two_observation_probes(observation_request, planning_model, *,
                                 max_total_estimated_cost, max_total_estimated_latency_ms, now=None,
                                 objective="diagnose", _allow_confirmation=True):
    """Compare one- and two-probe policies under explicit cumulative limits."""
    if objective not in ("diagnose", "verify_requirements"):
        raise ValueError("unsupported two-probe objective")
    cover_requirements = objective == "verify_requirements"
    allow_confirmation = cover_requirements and _allow_confirmation
    cost_cap = Fraction(number(max_total_estimated_cost, "total estimated cost limit"))
    latency_cap = Fraction(number(max_total_estimated_latency_ms, "total estimated latency limit"))
    immediate = plan_observation_probes(
        observation_request, planning_model, now=now,
        max_estimated_cost=max_total_estimated_cost, max_estimated_latency_ms=max_total_estimated_latency_ms,
    )
    declarations = {probe["id"]: probe for probe in planning_model["probes"]}
    requirements = {probe["id"]: probe["requirement_ids"] for probe in observation_request["probes"]}
    probes = {}
    unverified = sum(row["state"] in NEEDS_OBSERVATION for row in immediate["observation_review"]["requirements"])
    available_slots = 128 - len(observation_request["observations"])
    for candidate in immediate["candidates"]:
        identifier = candidate["id"]
        confirmation = allow_confirmation and candidate["reasons"] == ["no_declared_discrimination"]
        if not (candidate["selectable"] or confirmation) or len(requirements[identifier]) != 1:
            continue
        branches = {row["id"]: set(row["hypothesis_ids"]) for row in declarations[identifier]["outcomes"]}
        if branches.keys() == {"pass", "fail"} or (confirmation and branches.keys() == {"pass"}):
            probes[identifier] = (branches["pass"], branches.get("fail", set()), Fraction(candidate["estimated_cost"]),
                                  Fraction(candidate["estimated_latency_ms"]), requirements[identifier][0])

    best = None
    baseline = None
    choices = {}
    immediate_front = set(immediate["frontier_probe_ids"])
    for first, second, score in _two_probe_options(probes, cost_cap, latency_cap,
                                                   allow_confirmation=allow_confirmation):
        steps = 1 if second is None else 2
        if cover_requirements and available_slots < steps:
            continue
        score = (unverified - steps if cover_requirements else 0, *score)
        if first in immediate_front and (baseline is None or score < baseline):
            baseline = score
        if best is None or score < best:
            best, choices = score, {}
        if score == best:
            choices.setdefault(first, []).append(second)

    status = immediate["status"]
    if status not in ("ready", "blocked"):
        status = "abstained" if not choices else "proposed" if len(choices) == 1 else "needs_preference"
    result = {
        "schema": "parcimonia.two-probe-advice/v1", "status": status, "reviewed_at": immediate["reviewed_at"],
        "observation_request_sha256": immediate["observation_request_sha256"],
        "planning_model_sha256": immediate["planning_model_sha256"],
        "observation_review_sha256": immediate["observation_review_sha256"],
        "immediate_plan_sha256": immediate["report_sha256"], "immediate_frontier_probe_ids": sorted(immediate_front),
        "first_probe_options": [{"probe_id": first, "after_pass_probe_ids": seconds}
                                for first, seconds in choices.items()],
        "best_score": _two_probe_score(best, cover_requirements),
        "best_from_immediate_frontier": _two_probe_score(baseline, cover_requirements),
        "max_total_estimated_cost": max_total_estimated_cost,
        "max_total_estimated_latency_ms": max_total_estimated_latency_ms, "cost_unit": immediate["cost_unit"],
        "auto_act_allowed": False, "model_trust": immediate["model_trust"], "evidence_trust": immediate["evidence_trust"],
    }
    if cover_requirements:
        result.update(objective=objective, requirements_needing_observation=unverified)
    result["report_sha256"] = digest(result)
    return result


def _narrowed_model(model, request, remaining, *, allow_confirmation=False):
    probes = []
    binary_probe_ids = {row["id"] for row in request["probes"] if len(row["requirement_ids"]) == 1}
    for probe in model["probes"]:
        outcomes_ids = {row["id"] for row in probe["outcomes"]}
        supported = outcomes_ids == {"pass", "fail"} or (allow_confirmation and outcomes_ids == {"pass"})
        if probe["id"] not in binary_probe_ids or not supported:
            continue
        outcomes = []
        for row in probe["outcomes"]:
            group = sorted(remaining.intersection(row["hypothesis_ids"]))
            if group:
                outcomes.append({**row, "hypothesis_ids": group})
        probes.append({**probe, "outcomes": outcomes})
    return {**model, "hypothesis_ids": sorted(remaining), "probes": probes,
            "observation_request_sha256": digest(request)}


def _selected_pair_is_offered(advice, first, second):
    return any(row["probe_id"] == first and second in row["after_pass_probe_ids"]
               for row in advice["first_probe_options"])


def _selected_probe_context(request, model, remaining, probe_id, selection_sha256, *, allow_confirmation):
    scoped_request = {**request, "probes": [row for row in request["probes"] if row["id"] == probe_id]}
    scoped_model = _narrowed_model(model, scoped_request, remaining, allow_confirmation=allow_confirmation)
    return scoped_request, {**scoped_model, "revision": selection_sha256}


def _verification_only(context):
    _, model = context
    return any({row["id"] for row in probe["outcomes"]} == {"pass"} for probe in model["probes"])


def _distinct_trials(trials):
    if len(trials) < 2:
        return trials
    unique = {}
    for trial in trials:
        # A change in the plan pin, proof or replay options is a new submission.
        unique.setdefault(digest(trial), trial)
    return list(unique.values())


def follow_two_probe_advice(observation_request, planning_model, selection, trials, *, now=None):
    """Pin one offered policy and replay up to two receipts under that choice."""
    _bounded({"observation_request": observation_request, "planning_model": planning_model,
              "selection": selection, "trials": trials, "now": now})
    fields(selection, ("expected_advice_sha256", "advised_at", "first_probe_id", "after_pass_probe_id",
                       "max_total_estimated_cost", "max_total_estimated_latency_ms"), ("objective",))
    advised_at = number(selection["advised_at"], "advice time")
    first = selection["first_probe_id"]
    _label(first, "first probe ID")
    second = selection["after_pass_probe_id"]
    if second is not None:
        _label(second, "second probe ID")
    probe_ids = (first,) if second is None else (first, second)
    if not isinstance(trials, list) or len(trials) > 32:
        raise ValueError("two-probe replay requires 0..32 submitted trials")
    submitted = trials
    trials = _distinct_trials(submitted)
    if len(trials) > len(probe_ids):
        raise ValueError("receipts exceed the selected policy horizon")
    for trial in trials:
        fields(trial, ("receipt", "expected_plan_sha256", "planned_at"))
        number(trial["planned_at"], "plan time")
    if trials and trials[0]["planned_at"] != advised_at:
        raise ValueError("first plan must use the advice time")

    review = review_observations(observation_request, now=now)
    review_time = review["reviewed_at"]
    if review_time < advised_at:
        raise ValueError("review cannot predate the advice")
    limits = {key: selection[key] for key in ("max_total_estimated_cost", "max_total_estimated_latency_ms")}
    objective = selection.get("objective", "diagnose")
    advice = advise_two_observation_probes(observation_request, planning_model, now=advised_at,
                                          objective=objective, **limits)
    allow_confirmation = objective == "verify_requirements"
    if allow_confirmation and advice["report_sha256"] != selection["expected_advice_sha256"]:
        # A previously offered policy still needs to accept its existing receipts.
        advice = advise_two_observation_probes(observation_request, planning_model, now=advised_at,
                                              objective=objective, _allow_confirmation=False, **limits)
        allow_confirmation = False
    if advice["report_sha256"] != selection["expected_advice_sha256"]:
        raise ValueError("selection does not bind the exact advice")
    if not _selected_pair_is_offered(advice, first, second):
        raise ValueError("selected policy was not offered")

    caps = {"max_estimated_cost": limits["max_total_estimated_cost"],
            "max_estimated_latency_ms": limits["max_total_estimated_latency_ms"]}
    selection_sha256 = digest(selection)
    remaining = set(planning_model["hypothesis_ids"])
    request = observation_request
    status = "horizon_reached"
    next_plan = None
    reviewed = []
    applied = 0
    model_conflict = False
    if not trials and review_time != advised_at:
        fresh_advice = advise_two_observation_probes(observation_request, planning_model, now=review_time,
                                                    objective=objective, _allow_confirmation=allow_confirmation, **limits)
        if not _selected_pair_is_offered(fresh_advice, first, second):
            status = review["status"] if review["status"] in ("ready", "blocked") else "advice_changed"

    if status == "horizon_reached":
        initial_context = _selected_probe_context(request, planning_model, remaining, first, selection_sha256,
                                                  allow_confirmation=allow_confirmation)
        for index, identifier in enumerate(probe_ids):
            context = initial_context if index == 0 else _selected_probe_context(
                request, planning_model, remaining, identifier, selection_sha256, allow_confirmation=allow_confirmation,
            )
            verification_only = allow_confirmation and _verification_only(context)
            if index >= len(trials):
                if len(request["observations"]) == 128:
                    status = "observation_limit_reached"
                    break
                proposed_at = advised_at if index == 0 else review_time
                plan = plan_observation_probes(*context, now=proposed_at, _verification_only=verification_only, **caps)
                status = plan["status"]
                if status == "proposed":
                    next_plan = plan
                break
            trial = trials[index]
            if index == 1:
                first_observation = trials[0]["receipt"]["observation"]
                if trial["planned_at"] < first_observation["observed_at"]:
                    raise ValueError("second plan cannot predate the first observation")
                earlier = review_binary_probe_result(
                    *initial_context, now=trial["planned_at"],
                    _verification_only=allow_confirmation and _verification_only(initial_context), **trials[0], **caps,
                )
                if earlier["status"] not in ("narrowed", "confirmed") or earlier["outcome"] != "pass":
                    raise ValueError("first proof was unusable when the second plan was made")
            checked = review_binary_probe_result(*context, now=review_time,
                                                  _verification_only=verification_only, **trial, **caps)
            review = checked["observation_review"]
            remaining = set(checked["remaining_hypothesis_ids"])
            reviewed.append(checked["report_sha256"])
            if checked["status"] == "undetermined":
                status = "undetermined"
                break
            applied += 1
            if checked["status"] == "model_conflict":
                model_conflict = True
                remaining = set(planning_model["hypothesis_ids"])
            if review["status"] in ("ready", "blocked"):
                status = review["status"]
                break
            if len(remaining) == 1 and (not allow_confirmation or index == len(probe_ids) - 1):
                status = "one_hypothesis_remaining"
                break
            observed = trial["receipt"]["observation"]
            request = {**request, "observations": [*request["observations"], observed]}

    result = {
        "schema": "parcimonia.two-probe-follow/v1", "status": status, "reviewed_at": review_time,
        "advice_sha256": advice["report_sha256"], "selection_sha256": selection_sha256,
        "trials_sha256": digest(submitted), "submitted_trials": len(submitted),
        "reviewed_trial_sha256s": reviewed, "applied_trials": applied,
        "remaining_hypothesis_ids": sorted(remaining), "observation_review": review, "next_plan": next_plan,
        "auto_act_allowed": False, "model_trust": advice["model_trust"], "evidence_trust": review["evidence_trust"],
    }
    if len(submitted) != len(trials):
        result["duplicate_trials"] = len(submitted) - len(trials)
    if model_conflict:
        result["model_conflict"] = True
    result["report_sha256"] = digest(result)
    return result


def continue_binary_probe_chain(observation_request, planning_model, trials, *, now=None,
                                max_estimated_latency_ms=None, max_estimated_cost=None, objective="diagnose",
                                max_total_estimated_cost=None, max_total_estimated_latency_ms=None,
                                preferred_probe_id=None, budget_revision=None):
    """Recheck the receipts since the original plan before proposing another probe."""
    payload = {"observation_request": observation_request, "planning_model": planning_model, "trials": trials}
    if budget_revision is not None:
        payload["budget_revision"] = budget_revision
    _bounded(payload)
    if objective not in ("diagnose", "verify_requirements"):
        raise ValueError("unsupported probe chain objective")
    coverage = objective == "verify_requirements"
    if preferred_probe_id is not None:
        _label(preferred_probe_id, "preferred probe ID")
    requested_limits = {"cost": max_total_estimated_cost, "latency": max_total_estimated_latency_ms}
    limits = {name: number(value, "total estimated " + name) for name, value in requested_limits.items()
              if value is not None}
    budget = {"limits": limits, "spent": dict.fromkeys(limits, Fraction(0)),
              "receipts": [], "revisions": []} if limits else None
    minimum = 0 if coverage or budget is not None or preferred_probe_id is not None else 1
    if not isinstance(trials, list) or not minimum <= len(trials) <= 32:
        if minimum == 0:
            raise ValueError("probe chain requires 0..32 trials")
        raise ValueError("binary probe chain requires 1..32 trials")
    submitted = trials
    trials = _distinct_trials(submitted)
    current_request = observation_request
    current_model = planning_model
    review = review_observations(current_request, now=now)
    review_time = review["reviewed_at"]
    caps = {"max_estimated_latency_ms": max_estimated_latency_ms, "max_estimated_cost": max_estimated_cost,
            "_coverage": coverage, "_chain_budget": budget}
    steps = []
    previous_observed_at = None
    next_plan = None
    choice_plan = None
    applied = 0
    model_conflict = False
    budget_rejections = []
    if not trials:
        if budget_revision is not None:
            raise ValueError("budget revision requires an existing budget and reviewed receipts")
        first_plan = plan_observation_probes(current_request, current_model, now=review_time,
                                             _preferred_probe_id=preferred_probe_id, **caps)
        remaining = set(planning_model["hypothesis_ids"])
    for trial in trials:
        fields(trial, ("receipt", "expected_plan_sha256", "planned_at"), ("preferred_probe_id", "budget_revision"))
        planned_at = number(trial["planned_at"], "plan time")
        if previous_observed_at is not None and planned_at < previous_observed_at:
            raise ValueError("a later plan cannot predate the preceding observation")
        if "budget_revision" in trial:
            _revise_chain_budget(budget, trial["budget_revision"])
        receipt_args = {key: value for key, value in trial.items() if key != "budget_revision"}
        checked = review_binary_probe_result(current_request, current_model, now=review_time, **receipt_args, **caps)
        if budget is not None:
            for name, field in (("cost", "estimated_cost"), ("latency", "estimated_latency_ms")):
                if name in budget["limits"]:
                    budget["spent"][name] += Fraction(checked[field])
            budget["receipts"].append(checked["receipt_sha256"])
        review = checked["observation_review"]
        remaining = set(checked["remaining_hypothesis_ids"])
        steps.append({"report_sha256": checked["report_sha256"], "probe_id": checked["probe_id"],
                      "status": checked["status"], "outcome": checked["outcome"]})
        if checked["status"] == "undetermined":
            status = "undetermined"
            break
        applied += 1
        if checked["status"] == "model_conflict":
            model_conflict = True
            remaining = set(planning_model["hypothesis_ids"])
        if review["status"] in ("ready", "blocked"):
            status = review["status"]
            break
        if len(remaining) == 1 and not coverage:
            status = "one_hypothesis_remaining"
            break
        observed = trial["receipt"]["observation"]
        previous_observed_at = observed["observed_at"]
        current_request = {**current_request, "observations": [*current_request["observations"], observed]}
        current_model = _narrowed_model(planning_model, current_request, remaining, allow_confirmation=coverage)
    else:
        if applied == 32 or len(current_request["observations"]) == 128:
            status = "trial_limit_reached"
        else:
            if budget_revision is not None:
                _revise_chain_budget(budget, budget_revision)
            plan = first_plan if not trials else plan_observation_probes(
                current_request, current_model, now=review_time, _preferred_probe_id=preferred_probe_id, **caps,
            )
            status = plan["status"]
            if budget is not None and status == "abstained":
                budget_rejections = [row for row in plan["candidates"]
                                     if row["reasons"] and all(reason.endswith("_total_cap") for reason in row["reasons"])]
            if not coverage or status == "proposed":
                next_plan = plan
            elif status == "needs_preference":
                choice_plan = plan
    result = {
        "schema": "parcimonia.binary-probe-chain/v1", "status": status, "reviewed_at": review_time,
        "trials_sha256": digest(submitted), "submitted_trials": len(submitted),
        "reviewed_trials": len(steps), "applied_trials": applied,
        "remaining_hypothesis_ids": sorted(remaining),
        "excluded_hypothesis_ids": sorted(set(planning_model["hypothesis_ids"]) - remaining),
        "steps": steps, "observation_review": review, "next_plan": next_plan,
        "model_trust": "host_declared_not_independently_verified", "evidence_trust": review["evidence_trust"],
        "auto_act_allowed": False,
    }
    if len(submitted) != len(trials):
        result["duplicate_trials"] = len(submitted) - len(trials)
    if coverage:
        result["objective"] = objective
    if choice_plan is not None:
        result["choice_plan"] = choice_plan
    if budget is not None:
        result["chain_budget"] = {**_chain_budget_report(budget), "all_submitted_receipts_reviewed": len(steps) == len(trials)}
        if budget_rejections:
            result["chain_budget"]["rejected_candidates"] = {row["id"]: row["reasons"] for row in budget_rejections}
            if options := _budget_revision_options(budget_rejections, budget):
                result["chain_budget"]["revision_options"] = options
    if model_conflict:
        result["model_conflict"] = True
    result["report_sha256"] = digest(result)
    return result


def _compact_probe_plan(plan):
    if plan is None:
        return None
    fields = ("status", "reviewed_at", "report_sha256", "next_probe", "frontier_probe_ids",
              "preferred_probe_id", "verification_only")
    compact = {key: plan[key] for key in fields if key in plan}
    if plan["status"] == "needs_preference":
        frontier = set(plan["frontier_probe_ids"])
        compact["candidates"] = [row for row in plan["candidates"] if row["id"] in frontier]
    if plan["status"] == "abstained":
        compact["rejected_candidates"] = {row["id"]: row["reasons"] for row in plan["candidates"] if row["reasons"]}
    return compact


def _compact_observation_review(review):
    return {
        "status": review["status"],
        "requirement_states": {row["id"]: row["state"] for row in review["requirements"]},
        "attention": {row["id"]: row["reasons"] for row in review["requirements"] if row["reasons"]},
        "rejected": review["rejected"],
    }


def _next_step_report(compact, schema):
    """Keep continuation inputs and decisions, leaving audit detail in the full report."""
    view = deepcopy(compact)
    view["schema"] = schema
    for key in ("trials_sha256", "reviewed_trial_sha256s", "observation_review_sha256", "full_report_schema"):
        view.pop(key, None)
    for step in view.get("steps", ()):
        step.pop("report_sha256", None)
    if "chain_budget" in view:
        view["chain_budget"].pop("revisions_sha256", None)
    plan = view if "next_probe" in view else view.get("next_plan")
    if plan and plan.get("next_probe"):
        probe = plan["next_probe"]
        for key in ("hypothesis_count", "worst_case_remaining_hypotheses",
                    "worst_case_eliminated_hypotheses", "selectable"):
            probe.pop(key, None)
        if plan.get("frontier_probe_ids") == [probe["id"]]:
            del plan["frontier_probe_ids"]
    if "best_score" in view and view.get("best_from_immediate_frontier") == view["best_score"]:
        del view["best_from_immediate_frontier"]
    return view


def probe_planning_report(report, report_detail="full"):
    """Keep the original plan or advice pin in a smaller advisory report."""
    if report_detail == "full":
        return report
    if report_detail not in ("compact", "next_step"):
        raise ValueError("unsupported probe planning report detail")

    fields = ("status", "reviewed_at", "report_sha256", "objective", "cost_unit", "model_trust", "evidence_trust",
              "max_total_estimated_cost", "max_total_estimated_latency_ms", "requirements_needing_observation",
              "first_probe_options", "best_score", "best_from_immediate_frontier", "auto_act_allowed")
    compact = {key: report[key] for key in fields if key in report}
    compact["schema"] = "parcimonia.probe-planning-compact/v1"
    compact["full_report_schema"] = report["schema"]
    if report["schema"] == "parcimonia.observation-probe-plan/v1":
        compact.update(_compact_probe_plan(report))
        compact["observation_review"] = _compact_observation_review(report["observation_review"])
    if report_detail == "next_step":
        return _next_step_report(compact, "parcimonia.probe-planning-next-step/v1")
    return compact


def probe_replay_report(report, report_detail="full"):
    """Project a receipt review or replay into a smaller advisory report."""
    if report_detail == "full":
        return report
    if report_detail not in ("compact", "next_step"):
        raise ValueError("unsupported probe replay report detail")

    fields = ("status", "reviewed_at", "objective", "trials_sha256", "submitted_trials",
              "reviewed_trials", "applied_trials", "duplicate_trials", "remaining_hypothesis_ids",
              "excluded_hypothesis_ids", "steps", "reviewed_trial_sha256s", "chain_budget",
              "advice_sha256", "selection_sha256", "model_conflict", "model_trust", "evidence_trust",
              "auto_act_allowed", "plan_sha256", "receipt_sha256", "probe_id", "requirement_id",
              "outcome", "observation_review_sha256")
    review = report["observation_review"]
    compact = {key: report[key] for key in fields if key in report}
    compact.update({
        "schema": "parcimonia.probe-replay-compact/v1", "full_report_sha256": report["report_sha256"],
        "full_report_schema": report["schema"],
        "observation_review": _compact_observation_review(review),
    })
    compact.setdefault("reviewed_at", review["reviewed_at"])
    for key in ("next_plan", "choice_plan"):
        if key in report:
            compact[key] = _compact_probe_plan(report[key])
    if report_detail == "next_step":
        return _next_step_report(compact, "parcimonia.probe-replay-next-step/v1")
    return compact
