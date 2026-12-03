"""Compare two-probe policies with the binary loop's stop-on-fail semantics."""
from collections import Counter
import json
from random import Random

from observation_probe_scoring_audit import model_case
from tiberium_ai.execution_profiles import digest
from tiberium_ai.probe_planning import plan_observation_probes


def policies(partitions, costs, latencies, full, max_cost, max_latency):
    """Enumerate one probe or a follow-up when the first passes."""
    for first, passed in enumerate(partitions):
        if costs[first] > max_cost or latencies[first] > max_latency:
            continue
        blocked_count = (full ^ passed).bit_count()
        yield {
            "first": first, "after_pass": None,
            "worst_remaining": max(blocked_count, passed.bit_count()),
            "worst_cost": costs[first], "worst_latency": latencies[first],
        }
        for second, other in enumerate(partitions):
            second_pass = passed & other
            second_fail = passed ^ second_pass
            if not second_pass or not second_fail:
                continue
            cost, latency = costs[first] + costs[second], latencies[first] + latencies[second]
            if cost > max_cost or latency > max_latency:
                continue
            yield {
                "first": first, "after_pass": second,
                "worst_remaining": max(blocked_count, second_pass.bit_count(), second_fail.bit_count()),
                "worst_cost": cost, "worst_latency": latency,
            }


def traces(policy, partitions, costs, latencies, count):
    """Replay each declared hypothesis and report the terminal status."""
    for hypothesis in range(count):
        remaining = (1 << count) - 1
        first, second = policy["first"], policy["after_pass"]
        tested = [first]
        if partitions[first] & (1 << hypothesis) and second is not None:
            tested.append(second)
        outcome = None
        for index in tested:
            outcome = "pass" if partitions[index] & (1 << hypothesis) else "fail"
            remaining = remaining & partitions[index] if outcome == "pass" else remaining & ~partitions[index]
        yield {
            "hypothesis": f"h{hypothesis}", "probes": [f"probe-{index}" for index in tested],
            "last_outcome": outcome,
            "stop": "blocked" if outcome == "fail" else "one_hypothesis" if remaining.bit_count() == 1 else "horizon",
            "remaining": [f"h{index}" for index in range(count) if remaining & (1 << index)],
            "estimated_cost": sum(costs[index] for index in tested),
            "estimated_latency": sum(latencies[index] for index in tested),
        }


def score(policy):
    return policy["worst_remaining"], policy["worst_cost"], policy["worst_latency"]


def describe(policy, partitions, costs, latencies, count):
    evidence = list(traces(policy, partitions, costs, latencies, count))
    for score_key, trace_key in (("worst_remaining", "remaining"), ("worst_cost", "estimated_cost"),
                                 ("worst_latency", "estimated_latency")):
        observed = max(len(row[trace_key]) if trace_key == "remaining" else row[trace_key] for row in evidence)
        if policy[score_key] != observed:
            raise RuntimeError(f"Trace disagrees with {score_key}")
    return {**policy, "traces": evidence}


def audit():
    rng = Random(2604)
    max_cost, max_latency = 5, 7
    counts = Counter({
        "cases": 0, "strictly_fewer_remaining": 0, "strictly_fewer_at_same_or_lower_cost_and_latency": 0,
        "strictly_fewer_after_a_unique_first_choice": 0, "same_remaining_lower_cost_or_latency": 0,
        "same_score": 0,
    })
    witnesses = {}
    for count in (9, 10, 11, 12):
        full = (1 << count) - 1
        for _ in range(250):
            partitions = tuple(rng.sample(range(1, full), 8))
            costs = tuple(rng.randint(1, 4) for _ in partitions)
            latencies = tuple(rng.randint(1, 5) for _ in partitions)
            request, model = model_case(count, partitions)
            for probe, latency in zip(request["probes"], latencies, strict=True):
                probe["estimated_latency_ms"] = latency
            model["observation_request_sha256"] = digest(request)
            for probe, cost in zip(model["probes"], costs, strict=True):
                probe["estimated_cost"] = cost
            immediate = plan_observation_probes(request, model, now=1000,
                                                max_estimated_cost=max_cost, max_estimated_latency_ms=max_latency)
            root_ids = [row["id"] for row in model["probes"]]
            allowed = {root_ids.index(name) for name in immediate["frontier_probe_ids"]}
            options = list(policies(partitions, costs, latencies, full, max_cost, max_latency))
            from_frontier = min((row for row in options if row["first"] in allowed), key=score)
            unrestricted = min(options, key=score)
            counts["cases"] += 1
            difference = from_frontier["worst_remaining"] - unrestricted["worst_remaining"]
            no_extra_resources = (
                unrestricted["worst_cost"] <= from_frontier["worst_cost"]
                and unrestricted["worst_latency"] <= from_frontier["worst_latency"]
            )
            unique = immediate["status"] == "proposed"
            if difference:
                counts["strictly_fewer_remaining"] += 1
                counts["strictly_fewer_at_same_or_lower_cost_and_latency"] += no_extra_resources
                counts["strictly_fewer_after_a_unique_first_choice"] += unique
                categories = ["largest_reduction"]
                if no_extra_resources:
                    categories.append("same_or_lower_cost_and_latency")
                for category in categories:
                    prior = witnesses.get(category)
                    if prior is not None and prior["reduction"] >= difference:
                        continue
                    witnesses[category] = {
                        "reduction": difference, "observation_request": request, "planning_model": model,
                        "first_probe_frontier": immediate["frontier_probe_ids"],
                        "first_probe_plan_sha256": immediate["report_sha256"],
                        "best_from_frontier": describe(from_frontier, partitions, costs, latencies, count),
                        "best_from_all_eligible": describe(unrestricted, partitions, costs, latencies, count),
                    }
            elif score(unrestricted) < score(from_frontier):
                counts["same_remaining_lower_cost_or_latency"] += 1
            else:
                counts["same_score"] += 1
    return {
        "schema": "parcimonia.operational-probe-scoring-audit/v1",
        "corpus": {"seed": 2604, "hypotheses": [9, 10, 11, 12], "probes_per_case": 8,
                   "cases_per_hypothesis_count": 250},
        "policy": {"horizon": 2, "follow_up_after": "pass_only", "max_total_estimated_cost": max_cost,
                   "max_total_estimated_latency_ms": max_latency,
                   "rank_in_order": ["worst_remaining", "worst_estimated_cost", "worst_estimated_latency"]},
        "counts": dict(counts), "witnesses": witnesses,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=True, indent=2))
