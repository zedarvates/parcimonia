"""Compare Parcimonia's first choice with optimal abstract binary diagnosis."""
from collections import Counter
from functools import lru_cache
import json
from random import Random

from tiberium_ai.execution_profiles import digest
from tiberium_ai.probe_planning import plan_observation_probes


def worst_depths(full, partitions):
    """Return each first probe's worst depth with optimal follow-up choices."""
    @lru_cache(maxsize=None)
    def optimal(group):
        if group.bit_count() == 1:
            return 0
        feasible = []
        for partition in partitions:
            positive = group & partition
            negative = group ^ positive
            if not positive or not negative:
                continue
            left, right = optimal(positive), optimal(negative)
            if left is not None and right is not None:
                feasible.append(1 + max(left, right))
        return min(feasible, default=None)

    depths = []
    for partition in partitions:
        left, right = optimal(partition), optimal(full ^ partition)
        depths.append(None if left is None or right is None else 1 + max(left, right))
    return depths


def model_case(count, partitions):
    hypotheses = [f"h{index}" for index in range(count)]
    requirements = [
        {"id": f"probe-{index}", "source_id": "audit", "source_revision": "audit/1",
         "input_sha256": digest({"probe": index}), "verifier_id": "audit", "verifier_version": "1",
         "max_age_seconds": 60}
        for index in range(len(partitions))
    ]
    request = {
        "task_id": "scoring-audit", "task_revision": "audit/1",
        "requirements": requirements, "observations": [],
        "probes": [{"id": req["id"], "requirement_ids": [req["id"]], "estimated_latency_ms": 1}
                   for req in requirements],
    }
    probes = []
    for req, partition in zip(requirements, partitions, strict=True):
        groups = {"pass": [], "fail": []}
        for index, name in enumerate(hypotheses):
            outcome = "pass" if partition & (1 << index) else "fail"
            groups[outcome].append(name)
        probes.append({
            "id": req["id"], "estimated_cost": 1, "unmodelled_outcome_possible": False,
            "outcomes": [{"id": outcome, "hypothesis_ids": members} for outcome, members in groups.items()],
        })
    model = {
        "schema": "parcimonia.probe-planning-model/v1", "task_id": request["task_id"],
        "task_revision": request["task_revision"], "revision": "audit/1",
        "observation_request_sha256": digest(request), "cost_unit": "declared-unit",
        "hypothesis_ids": hypotheses, "probes": probes,
    }
    return request, model


def audit():
    rng = Random(2603)
    counts = Counter({
        "cases": 0, "indistinguishable": 0, "needs_preference": 0,
        "tied_choices_have_different_depth": 0, "all_tied_choices_suboptimal": 0,
        "single_choice_optimal": 0, "single_choice_suboptimal": 0,
    })
    for count in (9, 10, 11, 12):
        full = (1 << count) - 1
        for _ in range(250):
            # Use one orientation per split and keep the first hypothesis in PASS.
            partitions = tuple(sorted(rng.sample(range(1, full, 2), 8)))
            depths = worst_depths(full, partitions)
            counts["cases"] += 1
            if all(depth is None for depth in depths):
                counts["indistinguishable"] += 1
                continue
            best = min(depth for depth in depths if depth is not None)
            request, model = model_case(count, partitions)
            plan = plan_observation_probes(request, model, now=1000)
            ids = [row["id"] for row in model["probes"]]
            if plan["status"] == "needs_preference":
                counts["needs_preference"] += 1
                tied_depths = [depths[ids.index(name)] for name in plan["frontier_probe_ids"]]
                if len(set(tied_depths)) > 1:
                    counts["tied_choices_have_different_depth"] += 1
                if min(tied_depths) > best:
                    counts["all_tied_choices_suboptimal"] += 1
                continue
            choice = plan["next_probe"]["id"]
            depth = depths[ids.index(choice)]
            if depth is None:
                raise RuntimeError("A distinguishable partition became indistinguishable")
            if depth == best:
                counts["single_choice_optimal"] += 1
            else:
                counts["single_choice_suboptimal"] += 1
    return {
        "schema": "parcimonia.probe-scoring-audit/v1",
        "corpus": {"seed": 2603, "cases_per_hypothesis_count": 250,
                   "hypothesis_counts": [9, 10, 11, 12], "probes_per_case": 8},
        "counts": dict(counts),
        "objective": "minimum worst-case probe count for abstract hypothesis identification",
        "counterexample": counterexample(),
    }


def counterexample():
    # Keep a concrete witness separate from the seeded sample's frequencies.
    partitions = (1, 51, 67, 145, 161, 273, 469, 475)
    request, model = model_case(9, partitions)
    depths = worst_depths((1 << 9) - 1, partitions)
    plan = plan_observation_probes(request, model, now=1000)
    choice = plan["next_probe"]["id"] if plan["next_probe"] else None
    ids = [row["id"] for row in model["probes"]]
    best = min(depths)
    extra = depths[ids.index(choice)] - best if choice else None
    return {
        "observation_request": request, "planning_model": model, "chosen_probe": choice,
        "plan_sha256": plan["report_sha256"], "extra_probes": extra,
        "optimal_first_probes": [name for name, value in zip(ids, depths, strict=True) if value == best],
        "worst_depth_by_first_probe": dict(zip(ids, depths, strict=True)),
    }


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=True, indent=2))
