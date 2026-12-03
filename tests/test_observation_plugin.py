"""Exercise observation review through the isolated packaged MCP process."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time
from zipfile import ZipFile

import pytest


from tiberium_ai.execution_profiles import digest
from tiberium_ai.probe_planning import (
    advise_two_observation_probes, continue_binary_probe_chain, follow_two_probe_advice,
    plan_observation_probes, probe_planning_report, probe_replay_report, review_binary_probe_result,
)

from test_probe_planning import (_coverage_chain_fixture, _preference_chain_fixture, _trial,
                                 _two_probe_advice_fixture, _two_step_chain, observation)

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


def exchange(calls, cwd, *, tool="parcimonia_local_observations", launcher=None, protocol="2025-11-25"):
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": protocol, "capabilities": {},
            "clientInfo": {"name": "authored-test", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    ]
    messages.extend({"jsonrpc": "2.0", "id": index, "method": "tools/call",
                     "params": {"name": tool, "arguments": args}}
                    for index, args in enumerate(calls, 3))
    completed = subprocess.run(
        [sys.executable, "-I", "-B", *(launcher or (str(PLUGIN / "server.py"),))], cwd=cwd,
        input="".join(json.dumps(message) + "\n" for message in messages),
        capture_output=True, text=True, encoding="utf-8", timeout=10, check=True)
    assert completed.stderr == ""
    replies = [json.loads(line) for line in completed.stdout.splitlines()]
    assert [reply["id"] for reply in replies] == [1, 2, *range(3, 3 + len(calls))]
    return replies


def test_opt_in_probe_journal_restarts_serializes_and_closes(tmp_path):
    journal = tmp_path / "profile # journal.sqlite"
    tool = "parcimonia_local_probe_journal"
    spec = importlib.util.spec_from_file_location("qualify_release", ROOT / "scripts/qualify_release.py")
    release = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(release)
    # Other tests import vendored modules from the checkout. Interpreter
    # caches are outside the archive, while its declared files remain audited.
    def ignore_bytecode(directory, names):
        if Path(directory).name == "__pycache__":
            return [name for name in names if name.endswith(".pyc")]
        return []

    staged = shutil.copytree(PLUGIN, tmp_path / "plugin-source", ignore=ignore_bytecode)
    _, archive = release.package_plugin(staged, tmp_path)
    with ZipFile(archive) as distribution:
        distribution.extractall(tmp_path / "package")
    packaged = tmp_path / "package" / "parcimonia-local" / "server.py"
    disabled = exchange([], tmp_path, launcher=(str(packaged),))
    assert tool not in {row["name"] for row in disabled[1]["result"]["tools"]}
    assert not journal.exists()

    bootstrap = """
import runpy, sys, time
server, journal, now, frame_limit = sys.argv[1:]
from pathlib import Path
sys.path.insert(0, str(Path(server).parent))
from _vendor import mcp_runtime
if frame_limit:
    mcp_runtime.MAX_MESSAGE = int(frame_limit)
time.time = lambda: int(now)
sys.argv = [server, "--probe-journal", journal]
runpy.run_path(server, run_name="__main__")
"""

    def call(args, now=1000, limit="", database=journal, protocol="2025-11-25"):
        launcher = ("-c", bootstrap, str(packaged), str(database), str(now), limit)
        replies = exchange([args], tmp_path, tool=tool, launcher=launcher, protocol=protocol)
        if not limit:
            assert tool in {row["name"] for row in replies[1]["result"]["tools"]}
        return replies[-1]["result"]

    def rejected_with(result, code, action):
        assert result["isError"]
        error = result["structuredContent"]
        assert error["code"] == code and error["action"] == action
        assert error["auto_act_allowed"] is False
        assert f"[{code}]" in result["content"][0]["text"]

    def saved_trials():
        with closing(sqlite3.connect(journal)) as db:
            return json.loads(db.execute("SELECT checkpoint FROM sessions").fetchone()[0])["trials"]

    request, model = _coverage_chain_fixture()
    scope = {"observation_request": request, "planning_model": model, "objective": "verify_requirements",
             "max_total_estimated_cost": 5, "max_total_estimated_latency_ms": 6}
    session = {"session_id": "862dc31a-8303-4445-a124-08e82afafe2a"}
    opened = call({**session, "scope": scope})["structuredContent"]
    assert call({**session, "scope": scope})["structuredContent"] == opened

    # A writer holding a reservation may change its private transaction.
    # A concurrent reader still sees the last committed checkpoint.
    with closing(sqlite3.connect(journal, isolation_level=None)) as writer:
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("UPDATE sessions SET reference=?", ("not-committed",))
        seen = call({**session, "reference_sha256": opened["reference_sha256"]})
        assert seen["structuredContent"] == opened
        writer.rollback()
    assert saved_trials() == []
    foreign = tmp_path / "foreign.sqlite"
    with closing(sqlite3.connect(foreign)) as db:
        db.execute("CREATE TABLE unrelated (id INTEGER)")
    foreign_bytes = foreign.read_bytes()
    rejected_with(call({**session, "scope": scope}, database=foreign),
                  "journal_incompatible", "restore_in_new_journal")
    assert foreign.read_bytes() == foreign_bytes

    previous = tmp_path / "previous-format.sqlite"
    with closing(sqlite3.connect(previous)) as db:
        db.execute("PRAGMA application_id=1347441218")
        db.execute("PRAGMA user_version=1")
        db.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, checkpoint TEXT, reference TEXT, last_append TEXT)")
        db.execute("INSERT INTO sessions VALUES ('prior', '{}', 'prior-reference', NULL)")
        db.commit()
    previous_bytes = previous.read_bytes()
    rejected_with(call({**session, "scope": scope}, database=previous),
                  "journal_incompatible", "restore_in_new_journal")
    assert previous.read_bytes() == previous_bytes
    plan = opened["report"]["next_plan"]
    measured = observation("first", observed_at=1001)
    trial = _trial(plan, measured)
    step = {**session, "reference_sha256": opened["reference_sha256"], "append_trial": trial}
    rejected = call(step, 1002, "1400")
    assert rejected["isError"] and rejected["structuredContent"]["status"] == "output_budget_exceeded"
    assert saved_trials() == []

    alternative = deepcopy(step)
    alternative["append_trial"]["receipt"]["observation"]["id"] = "other"
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda value: call(value, 1002), (step, alternative)))
    winner, = [index for index, result in enumerate(results) if not result["isError"]]
    accepted = (step, alternative)[winner]
    response = results[winner]["structuredContent"]
    assert saved_trials() == [accepted["append_trial"]]

    # Restart with the exact request, as if the first response was lost.
    assert call(accepted, 1002)["structuredContent"] == response
    assert saved_trials() == [accepted["append_trial"]]
    other_profile = tmp_path / "other-profile.sqlite"
    response_ref = response["reference_sha256"]
    rejected_with(call({**session, "reference_sha256": response_ref}, 1002, database=other_profile),
                  "journal_session_missing", "restore_verified_transcript")
    legacy = call({**session, "reference_sha256": response_ref}, 1002, database=other_profile, protocol="2024-11-05")
    assert legacy["isError"] and "structuredContent" not in legacy
    assert "[journal_session_missing]" in legacy["content"][0]["text"]
    assert not other_profile.exists()
    assert saved_trials() == [accepted["append_trial"]]
    expired = call(accepted, 1062)["structuredContent"]
    assert expired["reference_sha256"] == response["reference_sha256"]
    assert expired["report"]["status"] == "undetermined"
    assert saved_trials() == [accepted["append_trial"]]
    rejected_with(call({**session, "reference_sha256": opened["reference_sha256"], "close": True}),
                  "journal_reference_stale", "use_current_reference")

    plan = response["report"]["next_plan"]
    second = _trial(plan, observation("second", requirement_id="position", observed_at=1003))
    limited = call({**session, "reference_sha256": response_ref, "append_trial": second}, 1004)["structuredContent"]
    assert limited["report"]["status"] == "abstained"
    snapshot = call({**session, "reference_sha256": limited["reference_sha256"], "export": True},
                    1004)["structuredContent"]
    option, = limited["report"]["chain_budget"]["revision_options"]
    revision = option["budget_revision"]
    raised = call({**session, "reference_sha256": limited["reference_sha256"], "budget_revision": revision},
                  1004)["structuredContent"]
    assert raised["reference_sha256"] == limited["reference_sha256"]
    last = _trial(raised["report"]["next_plan"],
                  observation("third", requirement_id="inventory", observed_at=1005))
    last["budget_revision"] = revision
    final = call({**session, "reference_sha256": raised["reference_sha256"], "append_trial": last},
                 1006)["structuredContent"]
    expected = continue_binary_probe_chain(**scope, trials=[accepted["append_trial"], second, last], now=1006)
    assert final["report"] == probe_replay_report(expected, "next_step")
    assert final["report"]["status"] == "ready" and len(saved_trials()) == 3

    # Restore a budget-limited prefix in a fresh journal, then continue it.
    restored_journal = tmp_path / "restored.sqlite"
    history = [accepted["append_trial"], second]
    assert snapshot == {"reference_sha256": limited["reference_sha256"], "transcript": {"scope": scope, "trials": history},
                        "transcript_sha256": digest({"scope": scope, "trials": history}), "auto_act_allowed": False}
    complete_export = {**session, "reference_sha256": final["reference_sha256"], "export": True}
    assert call(complete_export, 1062)["structuredContent"]["transcript"]["trials"] == history + [last]
    rejected_with(call({**complete_export, "reference_sha256": opened["reference_sha256"]}, 1004),
                  "journal_reference_stale", "use_current_reference")
    rejected_with(call({**complete_export, "budget_revision": revision}, 1004), "invalid_arguments", "check_tool_input_schema")
    assert saved_trials() == history + [last]
    restore_args = {**session, **snapshot["transcript"]}
    changed = deepcopy(restore_args)
    changed["trials"][-1]["receipt"]["observation"]["id"] = "different-but-valid"
    assert continue_binary_probe_chain(**scope, trials=changed["trials"], now=1004)["applied_trials"] == 2
    pin = {"expected_transcript_sha256": snapshot["transcript_sha256"]}
    rejected_with(call({**changed, **pin}, 1004, database=restored_journal),
                  "journal_transcript_hash_mismatch", "recover_original_transcript")
    with closing(sqlite3.connect(restored_journal)) as db:
        assert db.execute("SELECT COUNT(*) FROM sqlite_schema WHERE name='sessions'").fetchone() == (0,)
    rejected_with(call(restore_args, 1062, database=restored_journal),
                  "journal_transcript_not_replayed", "review_transcript")
    duplicate = {**restore_args, "trials": [history[0], *history]}
    rejected_with(call(duplicate, 1004, database=restored_journal),
                  "journal_transcript_not_replayed", "review_transcript")
    wrong_plan = deepcopy(restore_args)
    wrong_plan["trials"][-1]["expected_plan_sha256"] = "0" * 64
    rejected_with(call(wrong_plan, 1004, database=restored_journal), "invalid_arguments", "check_tool_input_schema")
    restored = call({**restore_args, **pin}, 1004, database=restored_journal)["structuredContent"]
    assert restored["reference_sha256"] != limited["reference_sha256"]
    assert restored["report"] == limited["report"]
    assert call(restore_args, 1004, database=restored_journal)["structuredContent"] == restored
    rejected_with(call(accepted, 1004, database=restored_journal),
                  "journal_reference_stale", "use_current_reference")
    restored_last = {**session, "reference_sha256": restored["reference_sha256"], "append_trial": last}

    rejected_with(call(restored_last, 1062, database=restored_journal),
                  "journal_receipt_not_replayed", "review_receipt")
    replay = call(restored_last, 1006, database=restored_journal)["structuredContent"]
    assert replay["report"] == final["report"]
    rejected_with(call(restore_args, 1006, database=restored_journal),
                  "journal_session_conflict", "use_current_reference")
    assert call({**session, "reference_sha256": replay["reference_sha256"], "close": True},
                database=restored_journal)["structuredContent"] == {"status": "closed"}

    # Delayed retransmissions of the first accepted request can arrive after
    # later receipts. They see the current verified head without writing.
    with closing(sqlite3.connect(journal)) as db:
        checkpoint = db.execute("SELECT checkpoint FROM sessions").fetchone()[0]
    assert len(json.loads(checkpoint)["accepted_appends"]) == 3
    assert call(accepted, 1006)["structuredContent"] == final
    assert call(dict(reversed(list(accepted.items()))), 1006)["structuredContent"] == final
    modified = deepcopy(accepted)
    modified["append_trial"]["receipt"]["observation"]["id"] = "modified-after-advance"
    assert call(modified, 1006)["isError"]
    late = call(accepted, 1062)["structuredContent"]
    assert late["reference_sha256"] == final["reference_sha256"]
    assert late["report"]["status"] == "undetermined"
    with closing(sqlite3.connect(journal)) as db:
        assert db.execute("SELECT checkpoint FROM sessions").fetchone()[0] == checkpoint
    close = {**session, "reference_sha256": final["reference_sha256"], "close": True}
    assert call(close)["structuredContent"] == {"status": "closed"}
    assert call(close)["structuredContent"] == {"status": "closed"}

    reopened = call({**session, "scope": scope})["structuredContent"]
    assert reopened["reference_sha256"] != opened["reference_sha256"]
    assert call(accepted, 1002)["isError"] and call(close, 1002)["isError"]
    assert saved_trials() == []
    assert call({**session, "reference_sha256": reopened["reference_sha256"], "close": True})[
        "structuredContent"] == {"status": "closed"}
    with closing(sqlite3.connect(journal)) as db:
        assert db.execute("SELECT COUNT(*) FROM sessions").fetchone() == (0,)
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)

def test_packaged_transport_discovers_and_reviews_current_stale_and_failed_reports(tmp_path):
    current = fixture_request()
    stale = deepcopy(current)
    stale["observations"][0]["observed_at"] = 0
    failed = deepcopy(current)
    failed["observations"].append({**failed["observations"][0], "id": "failure",
                                   "observed_at": time.time() - 1, "outcome": "fail"})
    replies = exchange([{"request": value} for value in (current, stale, failed)], tmp_path)
    assert replies[0]["result"]["serverInfo"]["version"] == "0.4.20"
    tools = {tool["name"]: tool for tool in replies[1]["result"]["tools"]}
    assert set(tools) == {"parcimonia_local_plan", "parcimonia_local_hardware",
                          "parcimonia_local_context", "parcimonia_local_observations",
                          "parcimonia_local_screenshot_progress",
                          "parcimonia_local_probe_plan", "parcimonia_local_probe_result",
                          "parcimonia_local_probe_continue",
                          "parcimonia_local_probe_advise_two", "parcimonia_local_probe_follow_two",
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


@pytest.mark.parametrize("detail", ["compact", "next_step"])
def test_packaged_probe_tools_match_library_and_use_host_time(tmp_path, detail):
    observed_request = fixture_request()
    measured, = observed_request["observations"]
    request = {**observed_request, "observations": []}
    model = {
        "schema": "parcimonia.probe-planning-model/v1", "task_id": request["task_id"],
        "task_revision": request["task_revision"], "revision": "fixture/1",
        "observation_request_sha256": digest(request), "cost_unit": "fixture",
        "hypothesis_ids": ["recovered", "down"],
        "probes": [{"id": "read-server", "estimated_cost": 0, "unmodelled_outcome_possible": False,
                    "outcomes": [{"id": "pass", "hypothesis_ids": ["recovered"]},
                                 {"id": "fail", "hypothesis_ids": ["down"]}]}],
    }
    inputs = {"observation_request": request, "planning_model": model, "max_estimated_cost": 0}
    first = exchange([inputs, {**inputs, "report_detail": detail}, {**inputs, "now": 1}],
                     tmp_path, tool="parcimonia_local_probe_plan")
    plan = first[2]["result"]["structuredContent"]
    assert plan["status"] == "proposed" and plan["auto_act_allowed"] is False
    assert plan == plan_observation_probes(**inputs, now=plan["reviewed_at"])
    compact = first[3]["result"]["structuredContent"]
    assert compact == probe_planning_report(plan_observation_probes(**inputs, now=compact["reviewed_at"]), detail)
    assert compact["next_probe"]["id"] == plan["next_probe"]["id"]
    assert first[4]["result"]["isError"]
    catalog = {row["name"]: row for row in first[1]["result"]["tools"]}
    assert catalog["parcimonia_local_probe_result"]["annotations"]["readOnlyHint"]
    assert "now" not in catalog["parcimonia_local_probe_result"]["inputSchema"]["properties"]
    assert detail in catalog["parcimonia_local_probe_result"]["inputSchema"]["properties"]["report_detail"]["enum"]

    receipt = {"schema": "parcimonia.binary-probe-receipt/v1", "plan_sha256": compact["report_sha256"],
               "probe_id": "read-server", "observation": {**measured, "outcome": "fail", "observed_at": time.time()}}
    arguments = {**inputs, "receipt": receipt, "expected_plan_sha256": compact["report_sha256"],
                 "planned_at": compact["reviewed_at"]}
    alien = {**receipt, "observation": {**receipt["observation"], "input_sha256": "b" * 64}}
    compact_input = {**arguments, "receipt": alien, "report_detail": detail}
    replies = exchange([arguments, {**arguments, "receipt": alien}, compact_input,
                        {**arguments, "expected_plan_sha256": "0" * 64}], tmp_path, tool="parcimonia_local_probe_result")
    actual, unavailable = (reply["result"]["structuredContent"] for reply in replies[2:4])
    assert actual == review_binary_probe_result(**arguments, now=actual["observation_review"]["reviewed_at"])
    assert actual["remaining_hypothesis_ids"] == ["down"] and actual["observation_review"]["status"] == "blocked"
    assert unavailable["status"] == "undetermined" and unavailable["excluded_hypothesis_ids"] == []
    compact_result = replies[4]["result"]["structuredContent"]
    expected = review_binary_probe_result(**{**arguments, "receipt": alien}, now=compact_result["reviewed_at"])
    assert compact_result == probe_replay_report(expected, detail)
    assert compact_result["observation_review"]["rejected"][0]["reasons"] == ["input_sha256_mismatch"]
    assert replies[5]["result"]["isError"]

    trial = {key: arguments[key] for key in ("receipt", "expected_plan_sha256", "planned_at")}
    chain = {**inputs, "trials": [trial]}
    request, model, expired = _two_step_chain()
    stale_chain = {"observation_request": request, "planning_model": model, "trials": [expired]}
    replies = exchange([chain, stale_chain, {**chain, "report_detail": detail},
                        {**chain, "now": plan["reviewed_at"]}, {**chain, "trials": []}],
                       tmp_path, tool="parcimonia_local_probe_continue")
    tool = next(row for row in replies[1]["result"]["tools"] if row["name"] == "parcimonia_local_probe_continue")
    assert tool["annotations"]["readOnlyHint"] and not tool["annotations"]["idempotentHint"]
    assert "now" not in tool["inputSchema"]["properties"]
    for reply, replay in zip(replies[2:4], (chain, stale_chain)):
        report = reply["result"]["structuredContent"]
        assert report == continue_binary_probe_chain(**replay, now=report["reviewed_at"])
        assert report["auto_act_allowed"] is False
    blocked, stale = (reply["result"]["structuredContent"] for reply in replies[2:4])
    assert blocked["status"] == "blocked" and blocked["remaining_hypothesis_ids"] == ["down"]
    assert stale["status"] == "undetermined" and stale["remaining_hypothesis_ids"] == list("abcd")
    compact_chain = replies[4]["result"]["structuredContent"]
    expected_chain = continue_binary_probe_chain(**chain, now=compact_chain["reviewed_at"])
    assert compact_chain == probe_replay_report(expected_chain, detail)
    assert compact_chain["full_report_sha256"] == expected_chain["report_sha256"]
    assert all(reply["result"]["isError"] for reply in replies[5:])


@pytest.mark.parametrize("detail", ["compact", "next_step"])
def test_packaged_two_probe_advice_and_selection_use_host_time(tmp_path, detail):
    request, model, bounds = _two_probe_advice_fixture()
    scope = {"observation_request": request, "planning_model": model}
    arguments = {**scope, **bounds, "objective": "verify_requirements"}
    messages = exchange([arguments, {**arguments, "report_detail": detail}, {**arguments, "now": 1}], tmp_path,
                        tool="parcimonia_local_probe_advise_two")
    advice = messages[2]["result"]["structuredContent"]
    assert advice == advise_two_observation_probes(**arguments, now=advice["reviewed_at"])
    compact_advice = messages[3]["result"]["structuredContent"]
    assert compact_advice == probe_planning_report(
        advise_two_observation_probes(**arguments, now=compact_advice["reviewed_at"]), detail,
    )
    assert advice["status"] == compact_advice["status"] == "needs_preference" and messages[4]["result"]["isError"]
    tools = {item["name"]: item for item in messages[1]["result"]["tools"]}
    follow = tools["parcimonia_local_probe_follow_two"]
    assert follow["annotations"]["readOnlyHint"] and not follow["annotations"]["idempotentHint"]
    assert "now" not in follow["inputSchema"]["properties"]
    assert follow["inputSchema"]["properties"]["trials"]["maxItems"] == 32
    selection = {**bounds, "expected_advice_sha256": compact_advice["report_sha256"],
                 "advised_at": compact_advice["reviewed_at"],
                 "first_probe_id": "read-inventory", "after_pass_probe_id": "read-position",
                 "objective": "verify_requirements"}
    bind = {**scope, "selection": selection, "trials": []}
    messages = exchange([bind, {**bind, "report_detail": detail}, {**bind, "now": 1},
                         {**bind, "selection": {**selection, "expected_advice_sha256": "0" * 64}}],
                        tmp_path, tool="parcimonia_local_probe_follow_two")
    plan = messages[2]["result"]["structuredContent"]
    assert plan == follow_two_probe_advice(**bind, now=plan["reviewed_at"])
    assert plan["next_plan"]["next_probe"]["id"] == "read-inventory" and not plan["auto_act_allowed"]
    compact = messages[3]["result"]["structuredContent"]
    assert compact == probe_replay_report(follow_two_probe_advice(**bind, now=compact["reviewed_at"]), detail)
    assert compact["next_plan"]["report_sha256"] == plan["next_plan"]["report_sha256"]
    assert all(message["result"]["isError"] for message in messages[4:])


def test_packaged_coverage_chain_can_start_without_receipts(tmp_path):
    request, model = _coverage_chain_fixture()
    scope = {"observation_request": request, "planning_model": model, "trials": []}
    coverage = {**scope, "objective": "verify_requirements", "max_total_estimated_cost": 5}
    replies = exchange([coverage, scope, {**coverage, "now": 1}], tmp_path, tool="parcimonia_local_probe_continue")
    report = replies[2]["result"]["structuredContent"]
    assert report == continue_binary_probe_chain(**coverage, now=report["reviewed_at"])
    assert report["next_plan"]["next_probe"]["id"] == "connected" and not report["auto_act_allowed"]
    assert report["chain_budget"]["remaining_estimates"] == {"cost": 5}
    assert all(reply["result"]["isError"] for reply in replies[3:])


def test_packaged_chain_reports_tradeoffs_and_accepts_a_frontier_choice(tmp_path):
    request, model = _preference_chain_fixture()
    scope = {"observation_request": request, "planning_model": model, "trials": [], "objective": "verify_requirements"}
    chosen = {**scope, "preferred_probe_id": "position"}
    replies = exchange([scope, chosen, {**scope, "preferred_probe_id": "inventory"}], tmp_path,
                       tool="parcimonia_local_probe_continue")
    frontier = replies[2]["result"]["structuredContent"]
    plan = replies[3]["result"]["structuredContent"]
    assert frontier["choice_plan"]["frontier_probe_ids"] == ["connected", "position"]
    assert plan == continue_binary_probe_chain(**chosen, now=plan["reviewed_at"])
    assert plan["next_plan"]["next_probe"]["id"] == "position"
    assert replies[4]["result"]["isError"]


def test_observation_code_and_package_inventory_match():
    sources = json.loads((PLUGIN / "SOURCES.json").read_text())
    for name in ("observation_review.py", "reconnection_review.py", "resources.py", "sequential_plans.py"):
        source = ROOT / "src" / "tiberium_ai" / name
        vendor_path = "_vendor/" + name
        assert source.read_bytes() == (PLUGIN / vendor_path).read_bytes()
        assert sources[vendor_path]["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    source = (ROOT / "src/tiberium_ai/probe_planning.py").read_bytes()
    expected = source.replace(b"from .local_compute import fields, number",
                              b"from .compute_advisor import fields, number")
    assert (PLUGIN / "_vendor/probe_planning.py").read_bytes() == expected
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
