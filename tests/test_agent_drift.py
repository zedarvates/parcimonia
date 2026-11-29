import pytest

from tiberium_ai.agent_drift import assess


def run(code, command="zig build test", *, truncated=False):
    return {"ref": "run-1", "command": command, "exit_code": code,
            "output": "some output", "truncated": truncated}


def test_explicit_success_against_failure_is_a_review_lead():
    result = assess({"ref": "message-1", "text": "zig build test a réussi"}, [run(1)])
    assert result["status"] == "review"
    assert result["evidence_refs"] == ["run-1"]
    assert not result["auto_act_allowed"]


@pytest.mark.parametrize("claim", [
    "zig build test n'a pas réussi",
    "zig build test a échoué, mais un autre test a réussi",
    "La commande zig build test a été exécutée",
])
def test_no_signal_without_unambiguous_matching_success(claim):
    assert assess({"ref": "m", "text": claim}, [run(1)])["status"] == "abstained"


def test_retry_success_and_truncated_evidence_abstain():
    assert assess({"ref": "m", "text": "zig build test a réussi"}, [run(1), run(0)])["status"] == "abstained"
    assert assess({"ref": "m", "text": "zig build test a réussi"}, [run(1, truncated=True)])["status"] == "abstained"


def test_ambiguous_command_names_abstain():
    assert assess({"ref": "m", "text": "zig build test a réussi"}, [run(1), run(1, "zig build")])["status"] == "abstained"


def test_rejects_invalid_input_and_boolean_exit():
    with pytest.raises(ValueError):
        assess({"ref": "m", "text": "zig build test a réussi"}, [run(True)])


def test_general_test_claim_links_to_single_wrapped_test():
    row = run(1, 'pwsh -Command "rtk zig build test"')
    result = assess({"ref": "m", "text": "Les tests ont réussi"}, [row])
    assert result["status"] == "review"
    assert result["match_kind"] == "operation_vocabulary"
    assert result["evidence_refs"] == ["run-1"]


def test_multiple_different_suites_cannot_be_joined():
    rows = [run(1, "python -m pytest tests/a.py"), run(1, "python -m pytest tests/b.py")]
    assert assess({"ref": "m", "text": "Les tests ont réussi"}, rows)["status"] == "abstained"


def test_test_claim_cannot_match_build_or_chained_shell():
    assert assess({"ref": "m", "text": "Les tests ont réussi"}, [run(1, "zig build")])["status"] == "abstained"
    assert assess({"ref": "m", "text": "Les tests ont réussi"}, [run(1, "zig build test; echo ok")])["status"] == "abstained"


def test_retry_and_zero_failure_wording():
    claim = {"ref": "m", "text": "Les tests ont réussi, zéro échec"}
    assert assess(claim, [run(1)])["status"] == "review"
    assert assess(claim, [run(1), run(0)])["status"] == "abstained"
