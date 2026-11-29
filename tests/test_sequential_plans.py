import json

import pytest

from tiberium_ai.diagnostics import main
from tiberium_ai.sequential_plans import SCHEMA, review_sequential_plans


def duration(amount, unit="ms"):
    return {"amount": amount, "unit": unit}


def step(ident, *, after=(), requires=None, effects=None, time=1, tokens=1, memory=10):
    return {"id": ident, "after": list(after), "requires": requires or {}, "effects": effects or {},
            "duration": None if time is None else duration(time, "s"),
            "resources": {"tokens": tokens, "vram_mb": memory, "energy_joules": None}}


def request(*alternatives):
    return {"schema": SCHEMA, "task_id": "restore", "initial": {"archive_available": True},
            "goal": {"restored": True}, "limits": {"duration": duration(1, "min"), "tokens": 100,
                                                  "vram_mb": 50, "energy_joules": None},
            "compare_on": ["latency_ms", "tokens"], "preferences": ["tokens", "latency_ms"],
            "alternatives": [{"id": name, "steps": items} for name, items in alternatives]}


def test_fast_plan_cannot_trade_away_hard_constraints_and_pareto_keeps_tradeoffs():
    verify = step("verify", requires={"archive_available": True}, effects={"sealed": True}, time=2, tokens=0, memory=20)
    restore = step("restore", after=("verify",), requires={"sealed": True}, effects={"restored": True}, time=3, tokens=20)
    light = {**restore, "duration": duration(6, "s"), "resources": {**restore["resources"], "tokens": 10}}
    faster = {**restore, "duration": duration(50), "after": ["verify"]}
    large = {**restore, "resources": {**restore["resources"], "vram_mb": 51}}
    report = review_sequential_plans(request(
        ("fast-invalid", [faster, verify]), ("quick", [verify, restore]), ("low-token", [verify, light]),
        ("over-budget", [verify, large]),
    ))
    by_id = {row["id"]: row for row in report["alternatives"]}
    assert by_id["fast-invalid"]["steps"][0]["blocked_dependencies"] == ["verify"]
    assert by_id["over-budget"]["exceeded_limits"] == ["vram_mb"]
    assert by_id["quick"]["estimates"] == {"latency_ms": 5000, "tokens": 20, "vram_mb": 20, "energy_joules": None}
    assert report["front"] == ["low-token", "quick"]
    assert report["preference_order"] == ["low-token", "quick"]
    assert report["auto_act_allowed"] is False


def test_uncertain_stage_propagates_and_known_lower_bound_can_still_block():
    unknown = step("verify", requires={"receipt_seen": True}, effects={"sealed": True}, time=None, tokens=None)
    restore = step("restore", after=("verify",), requires={"sealed": True}, effects={"restored": True}, time=61, tokens=101)
    payload = request(("pending", [unknown, restore]))
    result = review_sequential_plans(payload)["alternatives"][0]
    assert result["status"] == "blocked"
    assert result["exceeded_limits"] == ["tokens", "latency_ms"]
    assert result["steps"][1]["unknown_dependencies"] == ["verify"]
    assert result["unknown_goals"] == ["restored"]


def test_cli_keeps_unknown_resource_off_the_comparison_front(tmp_path, capsys):
    step1 = step("restore", effects={"restored": True}, tokens=None)
    payload = request(("incomplete", [step1]))
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert main(["plans", str(path)]) == 3
    result = json.loads(capsys.readouterr().out)
    assert result["front"] == [] and result["alternatives"][0]["unknown_limits"] == ["tokens"]
    payload["limits"]["tokens"] = None
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert main(["plans", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["incomparable"] == ["incomplete"]


def test_unsupported_units_and_unknown_dependency_are_rejected():
    root = step("restore", effects={"restored": True})
    with pytest.raises(ValueError, match="Duration unit"):
        review_sequential_plans(request(("bad", [{**root, "duration": duration(1, "hours")}])))
    with pytest.raises(ValueError, match="same alternative"):
        review_sequential_plans(request(("bad", [{**root, "after": ["missing"]}])))
