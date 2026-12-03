"""Planning declarations do not attest a test, a cause or a completed mission."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest

from tiberium_ai import probe_planning
from tiberium_ai.agent_recipes.__main__ import main as recipe_main
from tiberium_ai.execution_profiles import digest
from tiberium_ai.probe_planning import (
    advise_two_observation_probes, continue_binary_probe_chain, follow_two_probe_advice,
    plan_observation_probes, probe_planning_report, probe_replay_report, review_binary_probe_result,
)

from test_observation_review import observation, probe, request, requirement


NOW = 1000


def model(value, **changes):
    result = {"schema": "parcimonia.probe-planning-model/v1",
              "task_id": value["task_id"], "task_revision": value["task_revision"],
              "revision": "authored-1", "observation_request_sha256": digest(value),
              "cost_unit": "authored-unit", "hypothesis_ids": ["a", "b", "c", "d"],
              "probes": [probe_model(row["id"]) for row in value["probes"]]}
    result.update(changes)
    return result


def probe_model(identifier, **changes):
    result = {"id": identifier, "estimated_cost": 1, "unmodelled_outcome_possible": False,
              "outcomes": [{"id": "x", "hypothesis_ids": ["a", "b"]},
                           {"id": "y", "hypothesis_ids": ["c", "d"]}]}
    result.update(changes)
    return result


def missing(*probes):
    return request(observations=[], probes=list(probes or (probe(),)))


def plan(value, declaration=None, **changes):
    return plan_observation_probes(value, model(value) if declaration is None else declaration,
                                   now=NOW, **changes)


def test_one_useful_current_probe_is_a_proposal_never_an_execution():
    value = missing()
    declaration = model(value)
    original = deepcopy((value, declaration))
    result = plan(value, declaration)
    assert result["status"] == "proposed"
    assert result["next_probe"]["id"] == "read-server"
    assert result["next_probe"]["worst_case_remaining_hypotheses"] == 2
    assert result["next_probe"]["worst_case_eliminated_hypotheses"] == 2
    assert result["frontier_probe_ids"] == ["read-server"]
    assert result["observation_review"]["status"] == "needs_observation"
    assert result["model_trust"] == "host_declared_not_independently_verified"
    assert result["measured_savings"] is None
    for name in ("auto_act_allowed", "reservation_performed", "execution_performed"):
        assert result[name] is False
    assert (value, declaration) == original
    assert json.loads(json.dumps(result)) == result
    unsigned = {key: value for key, value in result.items() if key != "report_sha256"}
    assert result["report_sha256"] == digest(unsigned)
    assert result["observation_review_sha256"] == digest(result["observation_review"])


def binary_trial(value, measured, **changes):
    declaration = model(value, probes=[probe_model("read-server", outcomes=[
        {"id": "pass", "hypothesis_ids": ["b"]},
        {"id": "fail", "hypothesis_ids": ["a", "c", "d"]},
    ])])
    planning = plan(value, declaration)
    receipt = {"schema": "parcimonia.binary-probe-receipt/v1", "plan_sha256": planning["report_sha256"],
               "probe_id": "read-server", "observation": measured}
    receipt.update(changes)
    return declaration, planning, receipt


@pytest.mark.parametrize(("outcome", "remaining", "readiness"), [
    ("pass", ["b"], "ready"), ("fail", ["a", "c", "d"], "blocked"),
])
def test_binary_result_narrows_declared_hypotheses_and_preserves_readiness(outcome, remaining, readiness):
    value = missing()
    measured = observation(observed_at=NOW + 1, outcome=outcome)
    declaration, planning, receipt = binary_trial(value, measured)
    original = deepcopy((value, declaration, receipt))
    reviewed = review_binary_probe_result(
        value, declaration, receipt, expected_plan_sha256=planning["report_sha256"], planned_at=NOW, now=NOW + 2,
    )
    assert reviewed["status"] == "narrowed" and reviewed["outcome"] == outcome
    assert reviewed["remaining_hypothesis_ids"] == remaining
    assert reviewed["excluded_hypothesis_ids"] == sorted(set("abcd") - set(remaining))
    assert reviewed["observation_review"]["status"] == readiness
    assert reviewed["auto_act_allowed"] is False
    assert reviewed["receipt_sha256"] == digest(receipt)
    assert reviewed["report_sha256"] == digest({k: v for k, v in reviewed.items() if k != "report_sha256"})
    assert (value, declaration, receipt) == original


@pytest.mark.parametrize(("changes", "reviewed_at", "reason"), [
    ({"outcome": "unknown"}, NOW + 2, None),
    ({"input_sha256": "b" * 64}, NOW + 2, "input_sha256_mismatch"),
    ({}, NOW + 62, "observation_stale"),
    ({}, NOW, "observation_future"),
])
def test_binary_result_preserves_every_hypothesis_without_current_proof(changes, reviewed_at, reason):
    value = missing()
    measured = observation(**{"observed_at": NOW + 1, **changes})
    declaration, planning, receipt = binary_trial(value, measured)
    reviewed = review_binary_probe_result(
        value, declaration, receipt, expected_plan_sha256=planning["report_sha256"],
        planned_at=NOW, now=reviewed_at,
    )
    assert reviewed["status"] == "undetermined" and reviewed["outcome"] is None
    assert reviewed["remaining_hypothesis_ids"] == list("abcd") and reviewed["excluded_hypothesis_ids"] == []
    assert reviewed["observation_review"]["status"] == "needs_observation"
    if reason is not None:
        assert reason in reviewed["observation_review"]["rejected"][0]["reasons"]


def test_binary_result_rejects_rebinding_and_malformed_receipts():
    value = missing()
    measured = observation(observed_at=NOW + 1)
    declaration, planning, receipt = binary_trial(value, measured)
    options = dict(expected_plan_sha256=planning["report_sha256"], planned_at=NOW, now=NOW + 2)
    for wrong, message in (
        ({"plan_sha256": "0" * 64}, "exact plan"),
        ({"probe_id": "other"}, "proposed probe"),
        ({"observation": {**measured, "observed_at": NOW}}, "after the plan"),
        ({"observation": {**measured, "requirement_id": "other"}}, "observed requirement"),
        ({"outcome": "fail"}, "fields"),
    ):
        with pytest.raises(ValueError, match=message):
            review_binary_probe_result(value, declaration, {**receipt, **wrong}, **options)
    with pytest.raises(ValueError, match="exact plan"):
        review_binary_probe_result(value, declaration, receipt, **options, max_estimated_cost=0)


def test_binary_result_rejects_unbound_branch_names_or_multi_requirement_probes():
    value = missing()
    measured = observation(observed_at=NOW + 1)
    declaration = model(value)
    planning = plan(value, declaration)
    receipt = {"schema": "parcimonia.binary-probe-receipt/v1", "plan_sha256": planning["report_sha256"],
               "probe_id": "read-server", "observation": measured}
    with pytest.raises(ValueError, match="pass and fail branches"):
        review_binary_probe_result(value, declaration, receipt, expected_plan_sha256=planning["report_sha256"],
                                   planned_at=NOW, now=NOW + 2)
    value = missing(probe(requirement_ids=["connected", "position"]))
    value["requirements"].append(requirement("position"))
    declaration, planning, receipt = binary_trial(value, measured)
    with pytest.raises(ValueError, match="single-requirement"):
        review_binary_probe_result(value, declaration, receipt, expected_plan_sha256=planning["report_sha256"],
                                   planned_at=NOW, now=NOW + 2)


def test_probe_recipes_are_offline_and_replay_the_pinned_plan(tmp_path, capsys, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("The probe recipes must not instantiate a model backend.")

    monkeypatch.setattr("tiberium_ai.agent_recipes.__main__.TypeSafeBackend", forbidden)
    value = missing()
    measured = observation(observed_at=NOW + 1, outcome="fail")
    declaration, planning, receipt = binary_trial(value, measured)
    data = {"observation_request": value, "planning_model": declaration, "now": NOW}
    path = tmp_path / "input.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert recipe_main(["probe-plan", "--input", str(path)]) == 0
    assert json.loads(capsys.readouterr().out) == {"result": planning, "calls": 0}
    result_data = {**data, "now": NOW + 2, "receipt": receipt, "planned_at": NOW,
                   "expected_plan_sha256": planning["report_sha256"]}
    path.write_text(json.dumps(result_data), encoding="utf-8")
    assert recipe_main(["probe-result", "--input", str(path)]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["calls"] == 0 and output["result"]["status"] == "narrowed"
    assert output["result"]["observation_review"]["status"] == "blocked"
    path.write_text(json.dumps({**result_data, "report_detail": "compact"}), encoding="utf-8")
    assert recipe_main(["probe-result", "--input", str(path)]) == 0
    compact = json.loads(capsys.readouterr().out)["result"]
    assert compact == probe_replay_report(output["result"], "compact")
    assert compact["plan_sha256"] == planning["report_sha256"]
    assert compact["outcome"] == "fail" and "next_plan" not in compact
    expected = ["--expect-report-sha256", compact["full_report_sha256"]]
    assert recipe_main(["probe-result", "--input", str(path), *expected]) == 0
    assert json.loads(capsys.readouterr().out) == {"result": compact, "calls": 0}
    path.write_text(json.dumps({**result_data, "now": NOW + 3}), encoding="utf-8")
    assert recipe_main(["probe-result", "--input", str(path), *expected]) == 2
    assert json.loads(capsys.readouterr().out) == {"error": "report_sha256_mismatch", "calls": 0}
    assert recipe_main(["probe-result", "--allow-network", "--input", str(path)]) == 2
    assert json.loads(capsys.readouterr().out)["error"] == "ValueError"
    path.write_text(json.dumps({**result_data, "expected_plan_sha256": "0" * 64}), encoding="utf-8")
    assert recipe_main(["probe-result", "--input", str(path)]) == 2
    assert json.loads(capsys.readouterr().out)["error"] == "ValueError"

    value, declaration, first = _two_step_chain()
    chain_data = {"observation_request": value, "planning_model": declaration, "trials": [first], "now": NOW + 2}
    path.write_text(json.dumps(chain_data), encoding="utf-8")
    assert recipe_main(["probe-continue", "--input", str(path)]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["calls"] == 0 and output["result"]["next_plan"]["next_probe"]["id"] == "read-position"
    assert recipe_main(["probe-continue", "--allow-network", "--input", str(path)]) == 2
    assert json.loads(capsys.readouterr().out)["error"] == "ValueError"


def _trial(proposal, measured):
    digest_value = proposal["report_sha256"]
    return {
        "planned_at": proposal["reviewed_at"],
        "expected_plan_sha256": digest_value,
        "receipt": {"schema": "parcimonia.binary-probe-receipt/v1", "plan_sha256": digest_value,
                    "probe_id": proposal["next_probe"]["id"], "observation": measured},
    }


def _two_step_chain():
    value = missing(probe(), probe("read-position", requirement_ids=["position"], estimated_latency_ms=10))
    value["requirements"] = [requirement(max_age_seconds=10), requirement("position"), requirement("inventory")]
    declaration = model(value, probes=[
        probe_model("read-server", estimated_cost=0, outcomes=[
            {"id": "pass", "hypothesis_ids": ["a", "b"]}, {"id": "fail", "hypothesis_ids": ["c", "d"]},
        ]),
        probe_model("read-position", outcomes=[
            {"id": "pass", "hypothesis_ids": ["a", "c"]}, {"id": "fail", "hypothesis_ids": ["b", "d"]},
        ]),
    ])
    first = _trial(plan(value, declaration), observation("read-server-result", observed_at=NOW + 1))
    return value, declaration, first


def test_chain_uses_narrowed_hypotheses_and_rechecks_prior_evidence():
    value, declaration, first = _two_step_chain()
    initial = deepcopy((value, declaration, first))
    pending = continue_binary_probe_chain(value, declaration, [first], now=NOW + 2)
    assert pending["status"] == "proposed" and pending["remaining_hypothesis_ids"] == ["a", "b"]
    assert pending["next_plan"]["next_probe"]["id"] == "read-position"
    assert pending["next_plan"]["next_probe"]["hypothesis_count"] == 2
    second = _trial(pending["next_plan"], observation("position-result", requirement_id="position", observed_at=NOW + 3))
    complete = continue_binary_probe_chain(value, declaration, [first, second], now=NOW + 4)
    assert complete["status"] == "one_hypothesis_remaining" and complete["remaining_hypothesis_ids"] == ["a"]
    assert complete["reviewed_trials"] == complete["applied_trials"] == 2
    assert complete["observation_review"]["status"] == "needs_observation"
    assert complete["next_plan"] is None and complete["auto_act_allowed"] is False
    expired = continue_binary_probe_chain(value, declaration, [first, second], now=NOW + 12)
    assert expired["status"] == "undetermined" and expired["remaining_hypothesis_ids"] == list("abcd")
    assert expired["submitted_trials"] == 2 and expired["reviewed_trials"] == 1 and expired["applied_trials"] == 0
    assert expired["next_plan"] is None and expired["excluded_hypothesis_ids"] == []
    assert (value, declaration, first) == initial


def test_chain_retains_a_failed_requirement_and_refuses_a_lost_plan_binding():
    value, declaration, first = _two_step_chain()
    failed = {**first, "receipt": {**first["receipt"], "observation": {**first["receipt"]["observation"],
                                                                    "outcome": "fail"}}}
    report = continue_binary_probe_chain(value, declaration, [failed], now=NOW + 2)
    assert report["status"] == "blocked" and report["remaining_hypothesis_ids"] == ["c", "d"]
    assert report["next_plan"] is None
    with pytest.raises(ValueError, match="exact plan"):
        continue_binary_probe_chain(value, declaration, [{**first, "expected_plan_sha256": "0" * 64}], now=NOW + 2)


def _two_probe_advice_fixture():
    value = missing(probe(estimated_latency_ms=1),
                    probe("read-position", requirement_ids=["position"], estimated_latency_ms=1),
                    probe("read-inventory", requirement_ids=["inventory"], estimated_latency_ms=1))
    value["requirements"] = [requirement(), requirement("position"), requirement("inventory")]
    hypotheses = list("abcdef")
    partitions = ("abc", "abcd", "abef")
    declaration = model(value, hypothesis_ids=hypotheses, probes=[
        probe_model(candidate["id"], outcomes=[
            {"id": "pass", "hypothesis_ids": list(passed)},
            {"id": "fail", "hypothesis_ids": sorted(set(hypotheses) - set(passed))},
        ])
        for candidate, passed in zip(value["probes"], partitions, strict=True)
    ])
    bounds = {"max_total_estimated_cost": 2, "max_total_estimated_latency_ms": 2}
    return value, declaration, bounds


def test_two_probe_advice_keeps_a_failed_branch_and_honors_cumulative_caps(tmp_path, capsys):
    value, declaration, bounds = _two_probe_advice_fixture()
    report = advise_two_observation_probes(value, declaration, now=NOW, **bounds)
    assert report["immediate_frontier_probe_ids"] == ["read-server"]
    assert report["best_from_immediate_frontier"]["worst_remaining_hypotheses"] == 3
    assert report["best_score"] == {"worst_remaining_hypotheses": 2,
                                    "estimated_total_cost": 2, "estimated_total_latency_ms": 2}
    assert report["status"] == "needs_preference"
    assert report["first_probe_options"] == [
        {"probe_id": "read-inventory", "after_pass_probe_ids": ["read-position", "read-server"]},
        {"probe_id": "read-position", "after_pass_probe_ids": ["read-inventory"]},
    ]
    assert report["auto_act_allowed"] is False
    tight = advise_two_observation_probes(value, declaration, now=NOW, **{**bounds, "max_total_estimated_cost": 1})
    assert tight["first_probe_options"] == [{"probe_id": "read-server", "after_pass_probe_ids": [None]}]

    blocked = {**value, "observations": [observation(outcome="fail", observed_at=NOW - 1)]}
    rebound = {**declaration, "observation_request_sha256": digest(blocked)}
    stopped = advise_two_observation_probes(blocked, rebound, now=NOW, **bounds)
    assert stopped["status"] == "blocked" and stopped["best_score"] is None

    path = tmp_path / "input.json"
    path.write_text(json.dumps({"observation_request": value, "planning_model": declaration, "now": NOW, **bounds}),
                    encoding="utf-8")
    assert recipe_main(["probe-advise-two", "--input", str(path)]) == 0
    assert json.loads(capsys.readouterr().out) == {"result": report, "calls": 0}
    compact_input = {**json.loads(path.read_text(encoding="utf-8")), "report_detail": "compact"}
    path.write_text(json.dumps(compact_input), encoding="utf-8")
    assert recipe_main(["probe-advise-two", "--input", str(path)]) == 0
    compact = json.loads(capsys.readouterr().out)["result"]
    assert compact == probe_planning_report(report, "compact")
    assert compact["first_probe_options"] == report["first_probe_options"]
    assert compact["report_sha256"] == report["report_sha256"]
    assert recipe_main(["probe-advise-two", "--allow-network", "--input", str(path)]) == 2
    assert json.loads(capsys.readouterr().out)["error"] == "ValueError"


def test_follow_two_probe_advice_binds_both_choices_and_rechecks_prior_evidence(tmp_path, capsys):
    value, declaration, bounds = _two_probe_advice_fixture()
    advice = advise_two_observation_probes(value, declaration, now=NOW, **bounds)
    compact = probe_planning_report(advice, "compact")
    selection = {**bounds, "expected_advice_sha256": compact["report_sha256"], "advised_at": compact["reviewed_at"],
                 "first_probe_id": "read-inventory", "after_pass_probe_id": "read-position"}
    initial = follow_two_probe_advice(value, declaration, selection, [], now=NOW)
    plan = initial["next_plan"]
    assert plan["next_probe"]["id"] == "read-inventory"
    first = _trial(plan, observation("inventory", requirement_id="inventory", observed_at=NOW + 1))
    with pytest.raises(ValueError, match="exact plan"):
        follow_two_probe_advice(value, declaration, {**selection, "after_pass_probe_id": "read-server"}, [first],
                                now=NOW + 2)
    with pytest.raises(ValueError, match="exact advice"):
        follow_two_probe_advice(value, declaration, {**selection, "expected_advice_sha256": "0" * 64}, [], now=NOW)

    pending = follow_two_probe_advice(value, declaration, selection, [first], now=NOW + 2)
    assert pending["next_plan"]["next_probe"]["id"] == "read-position"
    second = _trial(pending["next_plan"], observation("position", requirement_id="position", observed_at=NOW + 3))
    complete = follow_two_probe_advice(value, declaration, selection, [first, second], now=NOW + 4)
    assert complete["status"] == "horizon_reached" and complete["remaining_hypothesis_ids"] == ["a", "b"]
    assert complete["applied_trials"] == 2 and complete["observation_review"]["status"] == "needs_observation"
    assert complete["next_plan"] is None and not complete["auto_act_allowed"]
    repeated = follow_two_probe_advice(value, declaration, selection, [first, first, second, first], now=NOW + 4)
    assert repeated["status"] == complete["status"]
    assert repeated["observation_review"] == complete["observation_review"]
    assert repeated["reviewed_trial_sha256s"] == complete["reviewed_trial_sha256s"]
    assert repeated["submitted_trials"] == 4 and repeated["applied_trials"] == repeated["duplicate_trials"] == 2
    with pytest.raises(ValueError, match="horizon"):
        follow_two_probe_advice(value, declaration, selection,
                                [first, {**first, "expected_plan_sha256": "0" * 64}, second], now=NOW + 4)
    expired = follow_two_probe_advice(value, declaration, selection, [first, second], now=NOW + 62)
    assert expired["status"] == "undetermined" and expired["applied_trials"] == 0
    assert expired["remaining_hypothesis_ids"] == list("abcdef") and len(expired["reviewed_trial_sha256s"]) == 1
    failed = {**first, "receipt": {**first["receipt"], "observation": {**first["receipt"]["observation"],
                                                                      "outcome": "fail"}}}
    stopped = follow_two_probe_advice(value, declaration, selection, [failed, second], now=NOW + 4)
    assert stopped["status"] == "blocked" and stopped["remaining_hypothesis_ids"] == ["c", "d"]
    assert stopped["applied_trials"] == 1 and stopped["next_plan"] is None

    path = tmp_path / "input.json"
    path.write_text(json.dumps({"observation_request": value, "planning_model": declaration, "selection": selection,
                               "trials": [first, second], "now": NOW + 4}), encoding="utf-8")
    assert recipe_main(["probe-follow-two", "--input", str(path)]) == 0
    assert json.loads(capsys.readouterr().out) == {"result": complete, "calls": 0}
    assert recipe_main(["probe-follow-two", "--allow-network", "--input", str(path)]) == 2
    assert json.loads(capsys.readouterr().out)["error"] == "ValueError"


def test_coverage_objective_requests_a_second_proof_even_when_diagnosis_is_tied():
    value, _, _ = _two_step_chain()
    value["requirements"] = value["requirements"][:2]
    declaration = model(value, probes=[
        probe_model("read-server", outcomes=[
            {"id": "pass", "hypothesis_ids": ["a", "b"]}, {"id": "fail", "hypothesis_ids": ["c", "d"]},
        ]),
        probe_model("read-position", outcomes=[
            {"id": "pass", "hypothesis_ids": ["a", "c"]}, {"id": "fail", "hypothesis_ids": ["b", "d"]},
        ]),
    ])
    bounds = {"max_total_estimated_cost": 2, "max_total_estimated_latency_ms": 20}
    diagnose = advise_two_observation_probes(value, declaration, now=NOW, **bounds)
    assert diagnose == advise_two_observation_probes(value, declaration, now=NOW, objective="diagnose", **bounds)
    assert diagnose["first_probe_options"] == [{"probe_id": "read-server", "after_pass_probe_ids": [None]}]
    cover = advise_two_observation_probes(value, declaration, now=NOW, objective="verify_requirements", **bounds)
    assert cover["best_score"]["worst_remaining_hypotheses"] == diagnose["best_score"]["worst_remaining_hypotheses"]
    assert cover["best_score"]["remaining_requirements_after_pass"] == 0
    tight = advise_two_observation_probes(value, declaration, now=NOW, objective="verify_requirements",
                                          **{**bounds, "max_total_estimated_cost": 1})
    assert tight["best_score"]["remaining_requirements_after_pass"] == 1
    selection = {**bounds, "expected_advice_sha256": cover["report_sha256"], "advised_at": NOW,
                 "objective": "verify_requirements", "first_probe_id": "read-server",
                 "after_pass_probe_id": "read-position"}
    start = follow_two_probe_advice(value, declaration, selection, [], now=NOW)
    first = _trial(start["next_plan"], observation("connection", observed_at=NOW + 1))
    after_pass = follow_two_probe_advice(value, declaration, selection, [first], now=NOW + 2)
    second = _trial(after_pass["next_plan"], observation("position", requirement_id="position", observed_at=NOW + 3))
    completed = follow_two_probe_advice(value, declaration, selection, [first, second], now=NOW + 4)
    assert completed["status"] == "ready" and completed["remaining_hypothesis_ids"] == ["a"]
    wrong_objective = {**selection, "objective": "diagnose"}
    with pytest.raises(ValueError, match="exact advice"):
        follow_two_probe_advice(value, declaration, wrong_objective, [first], now=NOW + 4)


def test_coverage_confirms_after_one_hypothesis_and_reopens_a_contradicted_model():
    value = missing(probe(), probe("read-position", requirement_ids=["position"], estimated_latency_ms=3))
    value["requirements"] = [requirement(), requirement("position")]
    branches = [{"id": "pass", "hypothesis_ids": ["a"]}, {"id": "fail", "hypothesis_ids": ["b"]}]
    declaration = model(value, hypothesis_ids=["a", "b"], probes=[
        probe_model("read-server", estimated_cost=1, outcomes=branches),
        probe_model("read-position", estimated_cost=2, outcomes=branches),
    ])
    bounds = {"max_total_estimated_cost": 3, "max_total_estimated_latency_ms": 5}
    objective = "verify_requirements"
    advice = advise_two_observation_probes(value, declaration, now=NOW, objective=objective, **bounds)
    assert advice["best_score"]["remaining_requirements_after_pass"] == 0
    selection = {**bounds, "expected_advice_sha256": advice["report_sha256"], "advised_at": NOW,
                 "objective": objective, "first_probe_id": "read-server", "after_pass_probe_id": "read-position"}
    start = follow_two_probe_advice(value, declaration, selection, [], now=NOW)
    first = _trial(start["next_plan"], observation("connection", observed_at=NOW + 1))
    pending = follow_two_probe_advice(value, declaration, selection, [first], now=NOW + 2)
    assert pending["remaining_hypothesis_ids"] == ["a"]
    assert pending["observation_review"]["status"] == "needs_observation"
    plan = pending["next_plan"]
    assert plan["verification_only"] and plan["next_probe"]["id"] == "read-position"
    assert plan["next_probe"]["worst_case_eliminated_hypotheses"] == 0
    measured = observation("position", requirement_id="position", observed_at=NOW + 3)
    second = _trial(plan, measured)
    result = follow_two_probe_advice(value, declaration, selection, [first, second], now=NOW + 4)
    assert result["status"] == "ready" and result["remaining_hypothesis_ids"] == ["a"]
    contradiction = _trial(plan, {**measured, "outcome": "fail"})
    blocked = follow_two_probe_advice(value, declaration, selection, [first, contradiction], now=NOW + 4)
    assert blocked["status"] == "blocked" and blocked["model_conflict"]
    assert blocked["remaining_hypothesis_ids"] == ["a", "b"] and blocked["next_plan"] is None
    incompatible = _trial(plan, {**measured, "outcome": "fail", "input_sha256": "0" * 64})
    unproved = follow_two_probe_advice(value, declaration, selection, [first, incompatible], now=NOW + 4)
    assert unproved["status"] == "undetermined" and "model_conflict" not in unproved
    assert unproved["remaining_hypothesis_ids"] == ["a"]

    legacy_advice = advise_two_observation_probes(value, declaration, now=NOW, objective=objective,
                                                 _allow_confirmation=False, **bounds)
    legacy_selection = {**selection, "expected_advice_sha256": legacy_advice["report_sha256"],
                        "after_pass_probe_id": None}
    legacy = follow_two_probe_advice(value, declaration, legacy_selection, [], now=NOW)
    legacy_first = _trial(legacy["next_plan"], observation("legacy-connection", observed_at=NOW + 1))
    legacy_done = follow_two_probe_advice(value, declaration, legacy_selection, [legacy_first], now=NOW + 2)
    assert legacy_done["status"] == "one_hypothesis_remaining" and legacy_done["next_plan"] is None


def _coverage_chain_fixture():
    names = ("connected", "position", "inventory")
    value = missing(*(probe(name, requirement_ids=[name], estimated_latency_ms=index)
                      for index, name in enumerate(names, 1)))
    value["requirements"] = [requirement(name) for name in names]
    branches = [{"id": "pass", "hypothesis_ids": ["a"]}, {"id": "fail", "hypothesis_ids": ["b"]}]
    declaration = model(value, hypothesis_ids=["a", "b"], probes=[
        probe_model(name, estimated_cost=index, outcomes=branches)
        for index, name in enumerate(names, 1)
    ])
    return value, declaration


def test_coverage_chain_confirms_until_all_requirements_are_met(tmp_path, capsys):
    value, declaration = _coverage_chain_fixture()
    options = {"objective": "verify_requirements", "max_estimated_cost": 3, "max_estimated_latency_ms": 3}
    trials = []
    for index, identifier in enumerate(("connected", "position", "inventory")):
        report = continue_binary_probe_chain(value, declaration, trials, now=NOW + index * 2, **options)
        assert report["status"] == "proposed" and report["applied_trials"] == index
        assert report["observation_review"]["status"] == "needs_observation"
        plan = report["next_plan"]
        assert plan["next_probe"]["id"] == identifier
        assert plan.get("verification_only", False) == (index > 0)
        measured = observation(identifier, requirement_id=identifier, observed_at=NOW + index * 2 + 1)
        trials.append(_trial(plan, measured))

    ready = continue_binary_probe_chain(value, declaration, trials, now=NOW + 6, **options)
    assert ready["status"] == "ready" and ready["applied_trials"] == 3 and ready["next_plan"] is None
    expired = continue_binary_probe_chain(value, declaration, trials, now=NOW + 62, **options)
    assert expired["status"] == "undetermined" and expired["applied_trials"] == 0
    assert expired["reviewed_trials"] == 1 and expired["remaining_hypothesis_ids"] == ["a", "b"]
    blocked = continue_binary_probe_chain(value, declaration,
                                          [*trials[:2], _trial(plan, {**measured, "outcome": "fail"})],
                                          now=NOW + 6, **options)
    assert blocked["status"] == "blocked" and blocked["model_conflict"] and blocked["next_plan"] is None
    assert blocked["excluded_hypothesis_ids"] == []
    with pytest.raises(ValueError, match="exact plan"):
        continue_binary_probe_chain(value, declaration, trials, now=NOW + 6,
                                    max_estimated_cost=3, max_estimated_latency_ms=3)

    path = tmp_path / "input.json"
    path.write_text(json.dumps({"observation_request": value, "planning_model": declaration, "trials": trials,
                               "now": NOW + 6, **options}), encoding="utf-8")
    assert recipe_main(["probe-continue", "--input", str(path)]) == 0
    assert json.loads(capsys.readouterr().out) == {"result": ready, "calls": 0}


def test_coverage_chain_binds_cumulative_cost_and_delays():
    value, declaration = _coverage_chain_fixture()
    options = dict(objective="verify_requirements", max_estimated_cost=3, max_estimated_latency_ms=3,
                   max_total_estimated_cost=5, max_total_estimated_latency_ms=6)
    trials = []
    for index, name in enumerate(("connected", "position")):
        proposed = continue_binary_probe_chain(value, declaration, trials, now=NOW + 2 * index, **options)
        plan = proposed["next_plan"]
        assert plan["chain_budget"]["reviewed_estimates"] == {"cost": index, "latency": index}
        trials.append(_trial(plan, observation(name, requirement_id=name, observed_at=NOW + 2 * index + 1)))

    limited = continue_binary_probe_chain(value, declaration, trials, now=NOW + 4, **options)
    assert limited["status"] == "abstained" and limited["next_plan"] is None
    assert limited["chain_budget"]["remaining_estimates"] == {"cost": 2, "latency": 3}
    assert limited["chain_budget"]["rejected_candidates"] == {"inventory": ["cost_estimate_exceeds_total_cap"]}
    with pytest.raises(ValueError, match="exact plan"):
        continue_binary_probe_chain(value, declaration, trials, now=NOW + 4,
                                    **{**options, "max_total_estimated_cost": 6})
    expired = continue_binary_probe_chain(value, declaration, trials, now=NOW + 62, **options)
    assert expired["status"] == "undetermined" and expired["applied_trials"] == 0
    assert expired["chain_budget"]["reviewed_estimates"] == {"cost": 1, "latency": 1}
    assert not expired["chain_budget"]["all_submitted_receipts_reviewed"]


def test_chain_budget_can_be_raised_without_reissuing_prior_plans(tmp_path, capsys):
    value, declaration = _coverage_chain_fixture()
    scope = {"observation_request": value, "planning_model": declaration, "objective": "verify_requirements",
             "max_total_estimated_cost": 5, "max_total_estimated_latency_ms": 6}
    trials = []
    for index, name in enumerate(("connected", "position")):
        plan = continue_binary_probe_chain(**scope, trials=trials, now=NOW + 2 * index)["next_plan"]
        trials.append(_trial(plan, observation(name, requirement_id=name, observed_at=NOW + 2 * index + 1)))
    limited = continue_binary_probe_chain(**scope, trials=trials, now=NOW + 4)
    assert limited["status"] == "abstained"
    option, = limited["chain_budget"]["revision_options"]
    assert option["probe_id"] == "inventory"
    revision = option["budget_revision"]
    assert revision == {"expected_reviewed_receipts_sha256": limited["chain_budget"]["reviewed_receipts_sha256"],
                        "max_total_estimated_cost": 6}
    raised = continue_binary_probe_chain(**scope, trials=trials, budget_revision=revision, now=NOW + 4)
    assert raised["applied_trials"] == 2 and raised["next_plan"]["next_probe"]["id"] == "inventory"
    assert raised["chain_budget"]["limits"] == {"cost": 6, "latency": 6}
    assert raised["chain_budget"]["reviewed_estimates"] == {"cost": 3, "latency": 3}
    assert raised["chain_budget"]["revisions_sha256"] == digest([digest(revision)])
    assert limited["chain_budget"]["limits"]["cost"] == 5

    third = _trial(raised["next_plan"], observation("inventory", requirement_id="inventory", observed_at=NOW + 5))
    with pytest.raises(ValueError, match="exact plan"):
        continue_binary_probe_chain(**scope, trials=[*trials, third], now=NOW + 6)
    with pytest.raises(ValueError, match="reviewed receipt prefix"):
        continue_binary_probe_chain(**scope, trials=trials, now=NOW + 4,
                                    budget_revision={**revision, "expected_reviewed_receipts_sha256": "0" * 64})
    with pytest.raises(ValueError, match="raise an existing limit"):
        continue_binary_probe_chain(**scope, trials=trials, now=NOW + 4,
                                    budget_revision={**revision, "max_total_estimated_cost": 4})
    trials.append({**third, "budget_revision": revision})
    ready = continue_binary_probe_chain(**scope, trials=trials, now=NOW + 6)
    assert ready["status"] == "ready" and ready["applied_trials"] == 3
    assert ready["chain_budget"]["remaining_estimates"] == {"cost": 0, "latency": 0}
    repeated = continue_binary_probe_chain(**scope, trials=[trials[0], *trials, trials[-1]], now=NOW + 6)
    assert repeated["status"] == ready["status"] and repeated["steps"] == ready["steps"]
    assert repeated["submitted_trials"] == 5 and repeated["duplicate_trials"] == 2
    assert repeated["applied_trials"] == 3 and repeated["chain_budget"] == ready["chain_budget"]
    assert repeated["trials_sha256"] != ready["trials_sha256"]
    changed_plan = {**trials[0], "expected_plan_sha256": "0" * 64, "planned_at": NOW + 2}
    with pytest.raises(ValueError, match="exact plan"):
        continue_binary_probe_chain(**scope, trials=[trials[0], changed_plan], now=NOW + 2)
    expired = continue_binary_probe_chain(**scope, trials=trials, now=NOW + 62)
    assert expired["status"] == "undetermined" and expired["applied_trials"] == 0
    assert expired["chain_budget"]["limits"]["cost"] == 5 and "revisions_sha256" not in expired["chain_budget"]
    repeated_expired = continue_binary_probe_chain(**scope, trials=[trials[0], trials[0], *trials], now=NOW + 62)
    assert repeated_expired["status"] == "undetermined" and repeated_expired["applied_trials"] == 0
    assert repeated_expired["duplicate_trials"] == 2 and repeated_expired["chain_budget"] == expired["chain_budget"]

    path = tmp_path / "input.json"
    path.write_text(json.dumps({**scope, "trials": trials, "now": NOW + 6}), encoding="utf-8")
    assert recipe_main(["probe-continue", "--input", str(path)]) == 0
    assert json.loads(capsys.readouterr().out) == {"result": ready, "calls": 0}


def test_budget_revision_options_round_up_and_leave_unknown_costs_unresolved():
    value, declaration = _coverage_chain_fixture()
    for row, cost in zip(declaration["probes"], (0.1, 0.2, None), strict=True):
        row["estimated_cost"] = cost
    scope = {"observation_request": value, "planning_model": declaration, "objective": "verify_requirements",
             "max_total_estimated_cost": 0.3}
    initial = continue_binary_probe_chain(**scope, trials=[], now=NOW)
    assert "revision_options" not in initial["chain_budget"]
    trial = _trial(initial["next_plan"], observation("connection", observed_at=NOW + 1))
    limited = continue_binary_probe_chain(**scope, trials=[trial], now=NOW + 2)
    assert limited["chain_budget"]["rejected_candidates"]["inventory"] == ["cost_estimate_unknown_under_total_cap"]
    option, = limited["chain_budget"]["revision_options"]
    assert option["probe_id"] == "position"
    assert option["budget_revision"]["max_total_estimated_cost"] == 0.30000000000000004
    resumed = continue_binary_probe_chain(**scope, trials=[trial], now=NOW + 2, budget_revision=option["budget_revision"])
    assert resumed["next_plan"]["next_probe"]["id"] == "position"


def _preference_chain_fixture():
    value, declaration = _coverage_chain_fixture()
    value["probes"][0]["estimated_latency_ms"] = 3
    value["probes"][1]["estimated_latency_ms"] = 1
    value["probes"][2]["estimated_latency_ms"] = 4
    declaration["observation_request_sha256"] = digest(value)
    return value, declaration


def test_chain_preference_binds_the_choice_and_never_admits_a_dominated_probe(tmp_path, capsys):
    value, declaration = _preference_chain_fixture()
    scope = {"observation_request": value, "planning_model": declaration, "objective": "verify_requirements",
             "max_total_estimated_cost": 6}
    frontier = continue_binary_probe_chain(**scope, trials=[], now=NOW)
    assert frontier["status"] == "needs_preference" and frontier["next_plan"] is None
    assert frontier["choice_plan"]["frontier_probe_ids"] == ["connected", "position"]
    assert frontier["choice_plan"]["next_probe"] is None
    with pytest.raises(ValueError, match="admissible frontier"):
        continue_binary_probe_chain(**scope, trials=[], preferred_probe_id="inventory", now=NOW)
    with pytest.raises(ValueError, match="admissible frontier"):
        continue_binary_probe_chain(**{**scope, "max_total_estimated_cost": 1},
                                    trials=[], preferred_probe_id="position", now=NOW)
    chosen = continue_binary_probe_chain(**scope, trials=[], preferred_probe_id="position", now=NOW)
    compact = probe_replay_report(chosen, "compact")
    assert compact["full_report_sha256"] == chosen["report_sha256"]
    assert compact["observation_review"]["requirement_states"] == {
        "connected": "missing", "position": "missing", "inventory": "missing",
    }
    assert len(json.dumps(compact)) < len(json.dumps(chosen))
    plan = compact["next_plan"]
    assert plan["preferred_probe_id"] == plan["next_probe"]["id"] == "position"
    initial_trial = _trial(plan, observation("position", requirement_id="position", observed_at=NOW + 1))
    for changed in (initial_trial, {**initial_trial, "preferred_probe_id": "connected"}):
        with pytest.raises(ValueError, match="exact plan"):
            continue_binary_probe_chain(**scope, trials=[changed], now=NOW + 2)
    first = {**initial_trial, "preferred_probe_id": "position"}
    pending = continue_binary_probe_chain(**scope, trials=[first], now=NOW + 2)
    assert pending["applied_trials"] == 1 and pending["next_plan"]["next_probe"]["id"] == "connected"
    assert pending["remaining_hypothesis_ids"] == ["a"]
    expired = continue_binary_probe_chain(**scope, trials=[first], now=NOW + 62)
    assert expired["status"] == "undetermined" and expired["applied_trials"] == 0
    assert expired["remaining_hypothesis_ids"] == ["a", "b"]

    path = tmp_path / "input.json"
    path.write_text(json.dumps({**scope, "trials": [first], "now": NOW + 2}), encoding="utf-8")
    assert recipe_main(["probe-continue", "--input", str(path)]) == 0
    assert json.loads(capsys.readouterr().out) == {"result": pending, "calls": 0}
    path.write_text(json.dumps({**scope, "trials": [first], "now": NOW + 2, "report_detail": "compact"}),
                    encoding="utf-8")
    assert recipe_main(["probe-continue", "--input", str(path)]) == 0
    assert json.loads(capsys.readouterr().out) == {"result": probe_replay_report(pending, "compact"), "calls": 0}

    compact_frontier = probe_replay_report(frontier, "compact")["choice_plan"]
    assert compact_frontier["report_sha256"] == frontier["choice_plan"]["report_sha256"]
    assert {row["id"] for row in compact_frontier["candidates"]} == {"connected", "position"}


def test_balanced_partition_beats_same_cost_unbalanced_partition():
    value = missing(probe("balanced"), probe("unbalanced"))
    declaration = model(value)
    declaration["probes"][1]["outcomes"] = [
        {"id": "x", "hypothesis_ids": ["a", "b", "c"]}, {"id": "y", "hypothesis_ids": ["d"]}]
    result = plan(value, declaration)
    assert result["next_probe"]["id"] == "balanced"
    assert result["candidates"][1]["worst_case_eliminated_hypotheses"] == 1


def test_tradeoff_needs_preference_without_summing_cost_and_information():
    value = missing(probe("fast", estimated_latency_ms=1), probe("informative", estimated_latency_ms=20))
    declaration = model(value)
    declaration["probes"][0]["outcomes"] = [
        {"id": "x", "hypothesis_ids": ["a", "b", "c"]}, {"id": "y", "hypothesis_ids": ["d"]}]
    result = plan(value, declaration)
    assert result["frontier_probe_ids"] == ["fast", "informative"]
    assert result["status"] == "needs_preference"
    assert result["next_probe"] is None


@pytest.mark.parametrize("unknown", ["cost", "latency", "both"])
def test_unknown_dimensions_are_incomparable_even_when_both_are_unknown(unknown):
    value = missing(probe("a", estimated_latency_ms=None if unknown != "cost" else 1),
                    probe("b", estimated_latency_ms=None if unknown != "cost" else 2))
    declaration = model(value)
    if unknown != "latency":
        for row in declaration["probes"]:
            row["estimated_cost"] = None
    assert plan(value, declaration)["frontier_probe_ids"] == ["a", "b"]


@pytest.mark.parametrize("dimension,limit,reason", [
    ("cost", 0, "cost_estimate_exceeds_cap"),
    ("latency", 0, "latency_estimate_exceeds_cap"),
])
def test_hard_cap_refuses_an_otherwise_useful_probe(dimension, limit, reason):
    result = plan(missing(), **{"max_estimated_" + ("cost" if dimension == "cost" else "latency_ms"): limit})
    assert result["status"] == "abstained"
    assert result["next_probe"] is None
    assert reason in result["candidates"][0]["reasons"]


@pytest.mark.parametrize("dimension", ["cost", "latency"])
def test_unknown_estimate_is_not_zero_under_a_cap(dimension):
    value = missing(probe(estimated_latency_ms=None if dimension == "latency" else 0))
    declaration = model(value)
    if dimension == "cost":
        declaration["probes"][0]["estimated_cost"] = None
    kwargs = {"max_estimated_cost" if dimension == "cost" else "max_estimated_latency_ms": 0}
    result = plan(value, declaration, **kwargs)
    assert result["status"] == "abstained"
    assert dimension + "_estimate_unknown_under_cap" in result["candidates"][0]["reasons"]


def test_explicit_zero_estimates_fit_zero_caps_and_equal_caps_are_inclusive():
    value = missing(probe(estimated_latency_ms=0))
    declaration = model(value)
    declaration["probes"][0]["estimated_cost"] = 0
    assert plan(value, declaration, max_estimated_cost=0, max_estimated_latency_ms=0)["status"] == "proposed"
    assert plan(missing(), max_estimated_cost=1, max_estimated_latency_ms=2)["status"] == "proposed"


def test_large_mixed_int_float_caps_and_dominance_compare_exactly():
    value = missing(probe("a", estimated_latency_ms=10 ** 18),
                    probe("b", estimated_latency_ms=10 ** 18 - 1))
    declaration = model(value)
    declaration["probes"][0]["estimated_cost"] = float(10 ** 18)
    declaration["probes"][1]["estimated_cost"] = 10 ** 18 - 1
    result = plan(value, declaration, max_estimated_latency_ms=10 ** 18 - 1,
                  max_estimated_cost=10 ** 18 - 1)
    assert result["frontier_probe_ids"] == ["b"]
    assert result["candidates"][0]["reasons"] == ["cost_estimate_exceeds_cap", "latency_estimate_exceeds_cap"]
    assert plan(value, declaration)["frontier_probe_ids"] == ["b"]


def test_an_unmodelled_outcome_makes_conditional_metrics_unknown():
    value = missing()
    declaration = model(value)
    declaration["probes"][0]["unmodelled_outcome_possible"] = True
    result = plan(value, declaration)
    row = result["candidates"][0]
    assert row["worst_case_remaining_hypotheses"] is None
    assert row["worst_case_eliminated_hypotheses"] is None
    assert row["reasons"] == ["unmodelled_outcome_possible"]
    assert result["status"] == "abstained"


def test_a_partition_without_discrimination_is_not_useful():
    value = missing()
    declaration = model(value)
    declaration["probes"][0]["outcomes"] = [{"id": "all", "hypothesis_ids": ["a", "b", "c", "d"]}]
    result = plan(value, declaration)
    assert result["candidates"][0]["worst_case_eliminated_hypotheses"] == 0
    assert result["status"] == "abstained"
    assert result["candidates"][0]["reasons"] == ["no_declared_discrimination"]


def test_partial_models_leave_other_declared_probes_visible_and_unselectable():
    value = missing(probe("a"), probe("b"))
    declaration = model(value, probes=[probe_model("b")])
    result = plan(value, declaration)
    assert result["next_probe"]["id"] == "b"
    assert result["candidates"][0]["reasons"] == ["probe_model_missing"]
    assert result["candidates"][0]["estimated_cost"] is None
    assert plan(value, model(value, probes=[]))["status"] == "abstained"


def test_current_failure_blocks_the_plan_even_with_another_unresolved_requirement():
    value = request(requirements=[requirement(), requirement("spawned")],
                    observations=[observation("earlier"), observation("failure", observed_at=NOW, outcome="fail")],
                    probes=[probe(requirement_ids=["spawned"])])
    result = plan(value)
    assert result["status"] == "blocked"
    assert result["next_probe"] is None
    assert result["frontier_probe_ids"] == []
    assert result["observation_review"]["requirements"][0]["state"] == "fail"
    assert result["candidates"][0]["reasons"] == ["observation_blocked"]


def test_ready_reports_suppress_tests_and_stale_reports_require_a_new_observation():
    value = request(probes=[probe()])
    result = plan(value)
    assert result["status"] == "ready"
    assert result["next_probe"] is None
    assert result["candidates"][0]["reasons"] == ["no_unresolved_requirement"]
    value["observations"][0]["observed_at"] = NOW - 61
    assert plan(value)["status"] == "proposed"


@pytest.mark.parametrize("state", ["missing", "unknown", "conflict"])
def test_unresolved_observation_states_are_preserved_without_becoming_pass(state):
    rows = [] if state == "missing" else [observation(outcome="unknown")]
    if state == "conflict":
        rows = [observation("a"), observation("b", outcome="fail")]
    value = missing()
    value["observations"] = rows
    result = plan(value)
    assert result["observation_review"]["requirements"][0]["state"] == state
    assert result["status"] == "proposed"


def test_old_request_binding_and_mismatched_task_or_revision_are_rejected():
    value = missing()
    declaration = model(value)
    value["probes"][0]["estimated_latency_ms"] = 3
    with pytest.raises(ValueError, match="bind"):
        plan(value, declaration)
    for field in ("task_id", "task_revision", "observation_request_sha256"):
        declaration = model(value)
        declaration[field] = "changed"
        with pytest.raises(ValueError, match="bind"):
            plan(value, declaration)


def test_reordering_does_not_change_front_candidates_or_choice():
    value = missing(probe("b"), probe("a"))
    declaration = model(value)
    first = plan(value, declaration)
    value["probes"].reverse()
    declaration["probes"].reverse()
    declaration["hypothesis_ids"].reverse()
    for row in declaration["probes"]:
        row["outcomes"].reverse()
        for outcome in row["outcomes"]:
            outcome["hypothesis_ids"].reverse()
    declaration["observation_request_sha256"] = digest(value)
    second = plan(value, declaration)
    assert first["candidates"] == second["candidates"]
    assert first["frontier_probe_ids"] == second["frontier_probe_ids"] == ["a", "b"]
    assert first["next_probe"] == second["next_probe"] is None


@pytest.mark.parametrize("corruption", ["missing", "overlap", "unknown", "empty", "duplicate_hypothesis",
                                       "duplicate_outcome", "duplicate_model", "unknown_probe"])
def test_invalid_partitions_and_references_are_refused(corruption):
    value = missing()
    declaration = model(value)
    row = declaration["probes"][0]
    if corruption == "missing": row["outcomes"][0]["hypothesis_ids"].pop()
    elif corruption == "overlap": row["outcomes"][0]["hypothesis_ids"].append("c")
    elif corruption == "unknown": row["outcomes"][0]["hypothesis_ids"][0] = "e"
    elif corruption == "empty": row["outcomes"][0]["hypothesis_ids"] = []
    elif corruption == "duplicate_hypothesis": declaration["hypothesis_ids"].append("a")
    elif corruption == "duplicate_outcome": row["outcomes"][1]["id"] = "x"
    elif corruption == "duplicate_model": declaration["probes"].append(deepcopy(row))
    else: row["id"] = "not-in-request"
    with pytest.raises(ValueError):
        plan(value, declaration)


@pytest.mark.parametrize("bad", [True, -1, float("nan"), float("inf"), 10 ** 18 + 1, "1"])
@pytest.mark.parametrize("location", ["cost", "cost_cap", "latency_cap"])
def test_estimates_and_caps_require_bounded_nonboolean_finite_numbers(bad, location):
    value = missing()
    declaration = model(value)
    kwargs = {}
    if location == "cost": declaration["probes"][0]["estimated_cost"] = bad
    else: kwargs["max_estimated_cost" if location == "cost_cap" else "max_estimated_latency_ms"] = bad
    with pytest.raises(ValueError):
        plan(value, declaration, **kwargs)


@pytest.mark.parametrize("corruption", ["schema", "extra_model_field", "extra_probe_field", "extra_outcome_field",
                                       "flag", "label", "cost_unit", "few_hypotheses", "many_hypotheses",
                                       "many_models", "many_outcomes", "too_deep", "too_large"])
def test_closed_bounded_model_rejects_unsupported_fields_and_sizes(corruption):
    value = missing()
    declaration = model(value)
    if corruption == "schema": declaration["schema"] = "another/v1"
    elif corruption == "extra_model_field": declaration["probability"] = 1
    elif corruption == "extra_probe_field": declaration["probes"][0]["probability"] = 1
    elif corruption == "extra_outcome_field": declaration["probes"][0]["outcomes"][0]["probability"] = 1
    elif corruption == "flag": declaration["probes"][0]["unmodelled_outcome_possible"] = 1
    elif corruption == "label": declaration["revision"] = "x\n"
    elif corruption == "cost_unit": declaration["cost_unit"] = "x" * 129
    elif corruption == "few_hypotheses": declaration["hypothesis_ids"] = ["a"]
    elif corruption == "many_hypotheses": declaration["hypothesis_ids"] = [str(i) for i in range(65)]
    elif corruption == "many_models": declaration["probes"] *= 33
    elif corruption == "many_outcomes": declaration["probes"][0]["outcomes"] *= 33
    elif corruption == "too_deep":
        nested = "value"
        for _ in range(33): nested = [nested]
        declaration["unexpected"] = nested
    else: declaration["unexpected"] = "x" * (1024 ** 2)
    with pytest.raises(ValueError):
        plan(value, declaration)


def test_probe_size_bound_skips_encoding_only_when_the_encoded_size_is_guaranteed(monkeypatch):
    encode = probe_planning.canonical_json
    encoded = []

    def record(value):
        encoded.append(value)
        return encode(value)

    monkeypatch.setattr(probe_planning, "MAX_INPUT_BYTES", 100)
    monkeypatch.setattr(probe_planning, "canonical_json", record)
    probe_planning._bounded({"a": [True, None, 1, 1e-300]})
    assert encoded == []

    edge = "a" * 98
    probe_planning._bounded(edge)
    oversized = "\x00" * 17
    with pytest.raises(ValueError, match="exceeds"):
        probe_planning._bounded(oversized)
    with pytest.raises(ValueError, match="finite JSON"):
        probe_planning._bounded({1: "not a string"})
    assert encoded == [edge, oversized, {1: "not a string"}]


def test_shared_nested_input_is_refused_within_a_bounded_process():
    # Twenty-five shared binary levels stay below the structural depth limit,
    # but expanding all occurrences would require millions of node visits.
    # A subprocess deadline keeps a future regression from hanging this suite.
    script = '''
import sys
sys.path.insert(0, sys.argv[1])
from test_probe_planning import missing, model, plan
value = missing()
declaration = model(value)
shared = "x"
for _ in range(25):
    shared = [shared, shared]
declaration["probes"][0]["estimated_cost"] = shared
try:
    plan(value, declaration)
except ValueError:
    print("bounded_refusal")
else:
    raise SystemExit("Expected a bounded input refusal")
'''
    completed = subprocess.run(
        [sys.executable, "-c", script, str(Path(__file__).parent)],
        capture_output=True, text=True, timeout=5,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "bounded_refusal"
