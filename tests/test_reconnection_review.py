import pytest

from tiberium_ai.reconnection_review import review_reconnection


def request():
    return {
        "run_id": "run-1", "action_id": "action-1",
        "client": {"run_id": "run-1", "revision_sha256": "a" * 64, "source_sha256": "b" * 64,
                   "interrupted": True, "rejoined": True,
                   "first_action": {"id": "action-1", "effect": True}},
        "server": {"run_id": "run-1", "revision_sha256": "c" * 64, "source_sha256": "d" * 64,
                   "action_id": "action-1", "complete": True, "application_ids": ["applied-1"]},
    }


@pytest.mark.parametrize(("application_ids", "complete", "status", "server_outcome"), [
    (["applied-1"], True, "observed_once", "once"),
    (["applied-1", "applied-1"], True, "observed_once", "once"),
    (["applied-1"], False, "unknown", "unknown"),
    (["applied-1", "applied-2"], False, "failure", "duplicate"),
    ([], False, "unknown", "unknown"),
    ([], True, "conflict", "absent"),
])
def test_reconnection_review_counts_distinct_applications(application_ids, complete, status, server_outcome):
    payload = request()
    payload["server"].update(application_ids=application_ids, complete=complete)
    review = review_reconnection(payload)
    assert review["status"] == status
    assert review["server_application"] == server_outcome
    assert review["application_ids"] == sorted(set(application_ids))
    assert review["auto_act_allowed"] is False


def test_rejoin_without_action_stays_unknown():
    payload = request()
    payload["action_id"] = None
    payload["client"]["first_action"] = None
    payload["server"].update(action_id=None, complete=False, application_ids=[])
    report = review_reconnection(payload)
    assert report["status"] == "unknown"
    assert report["reasons"] == ["client_effect_unknown", "server_application_unknown"]


def test_failed_client_effect_stays_failure_with_one_server_application():
    payload = request()
    payload["client"]["first_action"]["effect"] = False
    report = review_reconnection(payload)
    assert report["status"] == "failure"
    assert report["reasons"] == ["client_effect_failed"]


def test_review_rejects_cross_run_and_cross_action_evidence():
    for side, key, value in (("server", "run_id", "different"), ("server", "action_id", "different"),
                             ("client", "rejoined", False)):
        payload = request()
        payload[side][key] = value
        with pytest.raises(ValueError):
            review_reconnection(payload)


def test_pending_action_reconciliation_is_distinct_from_new_playable_action():
    payload = request()
    payload["action_phase"] = "before_interruption"
    with pytest.raises(ValueError):
        review_reconnection(payload)
    client = payload["client"]
    client["reconciled_action"] = client.pop("first_action")
    result = review_reconnection(payload)
    assert result["action_phase"] == "before_interruption"
    assert result["status"] == "observed_once"
    client["reconciled_action"]["effect"] = None
    assert review_reconnection(payload)["status"] == "unknown"
