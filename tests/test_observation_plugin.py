"""Exercise observation review through the isolated packaged MCP process."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

import pytest


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "parcimonia-local"


def fixture_request():
    requirement = {"id": "connected", "source_id": "authored-server",
                   "source_revision": "build-1", "input_sha256": "a" * 64,
                   "verifier_id": "authored-connection", "verifier_version": "1",
                   "max_age_seconds": 60}
    observation = {key: value for key, value in requirement.items()
                   if key not in ("id", "max_age_seconds")}
    observation.update(id="current", requirement_id="connected", task_id="reconnect",
                       task_revision="attempt-1", observed_at=time.time() - 2, outcome="pass")
    return {"task_id": "reconnect", "task_revision": "attempt-1",
            "requirements": [requirement], "observations": [observation],
            "probes": [{"id": "read-server", "requirement_ids": ["connected"],
                        "estimated_latency_ms": None}]}


def exchange(calls, cwd, *, tool="parcimonia_local_observations"):
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-11-25", "capabilities": {},
            "clientInfo": {"name": "authored-test", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    ]
    messages.extend({"jsonrpc": "2.0", "id": index, "method": "tools/call",
                     "params": {"name": tool, "arguments": args}}
                    for index, args in enumerate(calls, 3))
    completed = subprocess.run(
        [sys.executable, "-I", "-B", str(PLUGIN / "server.py")], cwd=cwd,
        input="".join(json.dumps(message) + "\n" for message in messages),
        capture_output=True, text=True, encoding="utf-8", timeout=10, check=True)
    assert completed.stderr == ""
    replies = [json.loads(line) for line in completed.stdout.splitlines()]
    assert [reply["id"] for reply in replies] == [1, 2, *range(3, 3 + len(calls))]
    return replies


def test_packaged_transport_discovers_and_reviews_current_stale_and_failed_reports(tmp_path):
    current = fixture_request()
    stale = deepcopy(current)
    stale["observations"][0]["observed_at"] = 0
    failed = deepcopy(current)
    failed["observations"].append({**failed["observations"][0], "id": "failure",
                                   "observed_at": time.time() - 1, "outcome": "fail"})
    replies = exchange([{"request": value} for value in (current, stale, failed)], tmp_path)
    assert replies[0]["result"]["serverInfo"]["version"] == "0.4.5"
    tools = {tool["name"]: tool for tool in replies[1]["result"]["tools"]}
    assert set(tools) == {"parcimonia_local_plan", "parcimonia_local_hardware",
                          "parcimonia_local_context", "parcimonia_local_observations",
                          "parcimonia_local_screenshot_progress",
                          "parcimonia_local_reconnect", "parcimonia_local_sequential_plans"}
    schema = tools["parcimonia_local_observations"]["inputSchema"]
    assert schema["required"] == ["request"]
    assert schema["additionalProperties"] is False
    results = [reply["result"]["structuredContent"] for reply in replies[2:]]
    assert [result["status"] for result in results] == ["ready", "needs_observation", "blocked"]
    assert results[1]["next_probe"]["id"] == "read-server"
    assert results[1]["next_probe"]["estimated_latency_ms"] is None
    assert results[2]["requirements"][0]["observation_ids"] == ["failure"]
    for result in results:
        assert result["auto_act_allowed"] is False
        assert result["evidence_trust"] == "host_reported_not_independently_attested"


@pytest.mark.parametrize("change", ["wrong_revision", "conflict", "boolean_time", "extra_action"])
def test_packaged_tool_preserves_negative_evidence_and_survives_invalid_calls(tmp_path, change):
    value = fixture_request()
    if change == "wrong_revision":
        value["observations"][0]["task_revision"] = "another-attempt"
    elif change == "conflict":
        value["observations"].append({**value["observations"][0], "id": "contradiction",
                                      "outcome": "fail"})
    elif change == "boolean_time":
        value["observations"][0]["observed_at"] = True
    else:
        value["execute"] = "untrusted data, never execute"
    replies = exchange([{"request": value}, {"request": fixture_request()}], tmp_path)
    result = replies[2]["result"]
    if change in ("boolean_time", "extra_action"):
        assert result["isError"] is True
    else:
        report = result["structuredContent"]
        assert report["status"] == "needs_observation"
        assert report["requirements"][0]["state"] == (
            "missing" if change == "wrong_revision" else "conflict")
    assert replies[3]["result"]["structuredContent"]["status"] == "ready"


def test_observation_code_and_package_inventory_match():
    sources = json.loads((PLUGIN / "SOURCES.json").read_text())
    for name in ("observation_review.py", "reconnection_review.py", "resources.py", "sequential_plans.py"):
        source = ROOT / "src" / "tiberium_ai" / name
        vendor_path = "_vendor/" + name
        assert source.read_bytes() == (PLUGIN / vendor_path).read_bytes()
        assert sources[vendor_path]["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    inventory = json.loads((PLUGIN / "FILES.json").read_text())["files"]
    for name, digest in inventory.items():
        assert hashlib.sha256((PLUGIN / name).read_bytes()).hexdigest() == digest, name
    actual = {str(path.relative_to(PLUGIN)).replace("\\", "/") for path in PLUGIN.rglob("*")
              if path.is_file() and "__pycache__" not in path.parts}
    assert actual == set(inventory) | {"FILES.json"}


def test_packaged_reconnect_tracks_phases_and_never_promotes_incomplete_reports(tmp_path):
    client = {"run_id": "test", "revision_sha256": "a" * 64, "source_sha256": "b" * 64,
              "interrupted": True, "rejoined": True}
    server = {"run_id": "test", "revision_sha256": "c" * 64, "source_sha256": "d" * 64,
              "action_id": "operation", "complete": True, "application_ids": ["application", "application"]}
    action = {"id": "operation", "effect": True}
    first = {"run_id": "test", "action_id": "operation", "client": {**client, "first_action": action},
             "server": server}
    recovered = {**first, "client": {**client, "reconciled_action": action}, "action_phase": "before_interruption"}
    incomplete = {**first, "server": {**server, "complete": False}}
    duplicate = {**first, "server": {**server, "application_ids": ["application", "another"]}}
    invalid = {**first, "server": {**server, "run_id": "another-run"}}
    replies = exchange([{"request": row} for row in (first, incomplete, duplicate, invalid, recovered)],
                       tmp_path, tool="parcimonia_local_reconnect")
    tool = next(tool for tool in replies[1]["result"]["tools"] if tool["name"] == "parcimonia_local_reconnect")
    assert tool["annotations"]["readOnlyHint"] is True
    assert len(tool["inputSchema"]["properties"]["request"]["oneOf"]) == 2
    assert replies[5]["result"]["isError"] is True
    reports = [replies[i]["result"]["structuredContent"] for i in (2, 3, 4, 6)]
    assert [report["status"] for report in reports] == ["observed_once", "unknown", "failure", "observed_once"]
    assert reports[-1]["action_phase"] == "before_interruption"
    assert all(report["auto_act_allowed"] is False and
               report["evidence_trust"] == "host_reported_not_independently_attested" for report in reports)


def test_packaged_sequential_plans_reject_invalid_units_and_preserve_tradeoffs(tmp_path):
    resources = {"tokens": None, "vram_mb": None, "energy_joules": None}

    def alternative(name, ready, time_ms, tokens):
        return {"id": name, "steps": [{
            "id": "restore", "after": [], "requires": {"ready": ready},
            "effects": {"restored": True}, "duration": {"amount": time_ms, "unit": "ms"},
            "resources": {**resources, "tokens": tokens},
        }]}

    request = {"schema": "parcimonia.sequential-plans/v1", "task_id": "restore",
               "initial": {"ready": True}, "goal": {"restored": True},
               "limits": {**resources, "duration": None},
               "compare_on": ["latency_ms", "tokens"], "preferences": [],
               "alternatives": [alternative("blocked", False, 1, 1),
                                alternative("quick", True, 20, 30),
                                alternative("low-token", True, 40, 15)]}
    invalid = deepcopy(request)
    invalid["alternatives"][0]["steps"][0]["duration"]["unit"] = "hours"
    name = "parcimonia_local_sequential_plans"
    replies = exchange([{"request": invalid}, {"request": request}], tmp_path, tool=name)
    tool = next(tool for tool in replies[1]["result"]["tools"] if tool["name"] == name)
    assert tool["annotations"]["readOnlyHint"] is True
    assert replies[2]["result"]["isError"] is True
    report = replies[3]["result"]["structuredContent"]
    assert report["alternatives"][0]["status"] == "blocked"
    assert report["front"] == ["low-token", "quick"]
    assert report["auto_act_allowed"] is False
    assert report["evidence_trust"] == "host_reported_not_independently_attested"
