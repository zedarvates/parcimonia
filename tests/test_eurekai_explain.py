import json
from unittest.mock import patch
import pytest

from tiberium_ai import eurekai_explain as api


def report(status="proposed"):
    return dict(schema="parcimonia.local-compute/v1", status=status, objective="latency",
                selected="cpu-json" if status == "proposed" else None, qualified=[],
                rejected=[{"id": "gpu-json", "reasons": ["measurement_missing"]}],
                auto_act_allowed=False)


def response(content, *, model=api.MODEL, finish="stop", calls=None):
    return dict(model=model, choices=[dict(finish_reason=finish,
                                           message=dict(content=content, tool_calls=calls))])


def test_abstention_remains_bound_to_report():
    source = report("abstain")
    answer = dict(etat="abstention", route=None, motif="measurement_missing", auto_act_allowed=False)
    with patch.object(api, "_post", return_value=response(json.dumps(answer))) as post:
        out = api.explain(source, "Quels essais manquent ?", focus="gpu-json")
    assert out["status"] == "verified" and out["explanation"] == answer
    assert out["explanation_source"] == "model"
    assert out["report"] is source and out["execution"] == "not_run" and not out["auto_act_allowed"]
    endpoint, payload = post.call_args.args
    assert endpoint == api.EUREKAI and payload["model"] == api.MODEL


@pytest.mark.parametrize("backend", ["eurekai", "lmstudio"])
def test_general_proposal_does_not_inherit_the_rejected_route_reason(backend):
    source = report()
    source["qualified"] = [{"id": "cpu-json"}]
    with patch.object(api, "_post", side_effect=AssertionError("No inference for a general proposal")) as post:
        result = api.explain(source, "Pourquoi retenir le CPU ?", backend=backend)
    post.assert_not_called()
    assert result["status"] == "verified" and result["explanation_source"] == "deterministic"
    assert result["endpoint"] is None and result["model"] is None
    assert result["report"] is source and result["execution"] == "not_run"
    assert result["explanation"] == {
        "etat": "proposition", "route": "cpu-json", "motif": "mesure_qualifiee", "auto_act_allowed": False,
    }


def test_general_question_cannot_promote_an_abstention_or_unqualified_route():
    with patch.object(api, "_post", side_effect=AssertionError("No inference for an invalid request")):
        with pytest.raises(ValueError, match="rejected route is needed"):
            api.explain(report("abstain"), "Pourquoi aucune proposition ?")
        with pytest.raises(ValueError, match="must be qualified"):
            api.explain(report(), "Pourquoi cette proposition ?")


def test_refuses_changed_routes_duplicate_keys_and_calls():
    correct = '{"etat":"proposition","route":"cpu-json","motif":"measurement_missing","auto_act_allowed":false}'
    cases = [
        response(correct.replace('"cpu-json"', '"gpu-json"')),
        response(correct.replace("false", "true")),
        response(correct.replace("measurement_missing", "measurement_stale_or_future")),
        response(correct.replace('"etat":', '"etat":"proposition","etat":')),
        response(correct, model="lfm3-vl-2b-base"),
        response(correct, calls=[{"id": "execute"}]),
        response(correct, finish="length"),
    ]
    for case in cases:
        with patch.object(api, "_post", return_value=case):
            out = api.explain(report(), "Quels essais manquent ?", focus="gpu-json")
        assert out["status"] == "rejected" and out["explanation"] is None
        assert out["report"]["selected"] == "cpu-json" and out["execution"] == "not_run"


def test_network_failure_preserves_local_proposal():
    with patch.object(api, "_post", side_effect=TimeoutError):
        out = api.explain(report(), "Quels essais manquent ?", focus="gpu-json")
    assert out["status"] == "unavailable" and out["report"]["selected"] == "cpu-json"
    assert out["execution"] == "not_run" and out["requires_agent_review"]


def test_lmstudio_uses_stateless_native_api_with_no_tools():
    source = report("abstain")
    answer = dict(etat="abstention", route=None, motif="measurement_missing", auto_act_allowed=False)
    native = dict(model_instance_id=api.LOCAL_MODEL,
                  output=[{"type": "message", "content": json.dumps(answer)}])
    with patch.object(api, "_post", return_value=native) as post:
        result = api.explain(source, "Quels essais manquent ?", focus="gpu-json", backend="lmstudio")
    assert result["status"] == "verified"
    endpoint, payload = post.call_args.args
    assert endpoint == "http://127.0.0.1:1234/api/v1/chat"
    assert payload["store"] is False and payload["reasoning"] == "off" and payload["integrations"] == []


def mixed_report():
    source = report("abstain")
    source["rejected"][0]["reasons"] = [
        "resources_stale_or_future", "hardware_evidence_mismatch",
        "workload_evidence_mismatch", "measurement_stale_or_future",
    ]
    return source


@pytest.mark.parametrize(("axe", "motif"), [
    ("relevé", "resources_stale_or_future"),
    ("lot", "measurement_stale_or_future"),
    ("machine", "hardware_evidence_mismatch"),
])
def test_axis_keeps_its_own_reasons_without_changing_report(axe, motif):
    source = mixed_report()
    frozen = json.dumps(source)
    answer = dict(etat="abstention", route=None, motif=motif, auto_act_allowed=False)
    with patch.object(api, "_post", return_value=response(json.dumps(answer))) as post:
        result = api.explain(source, "Quel est le problème avec cette preuve ?", focus="gpu-json", axe=axe)
    assert result["status"] == "verified" and result["explanation"] == answer
    assert result["axe"] == axe and result["report"] is source and json.dumps(source) == frozen
    messages = post.call_args.args[1]["messages"]
    assert json.loads(messages[0]["content"].splitlines()[-1])["axe"] == axe
    sent = json.loads(messages[1]["content"].split("Rapport Parcimonia : ", 1)[1])
    expected = {"workload_evidence_mismatch", "measurement_stale_or_future"} if axe == "lot" else {motif}
    assert set(sent["rejected"][0]["reasons"]) == expected


@pytest.mark.parametrize("backend", ["eurekai", "lmstudio"])
def test_valid_report_reason_from_wrong_axis_is_rejected(backend):
    source = mixed_report()
    wrong = json.dumps(dict(etat="abstention", route=None, motif="resources_stale_or_future", auto_act_allowed=False))
    raw = response(wrong) if backend == "eurekai" else dict(
        model_instance_id=api.LOCAL_MODEL, output=[dict(type="message", content=wrong)])
    with patch.object(api, "_post", return_value=raw):
        result = api.explain(source, "Sur quel lot ?", focus="gpu-json", axe="lot", backend=backend)
    assert result["status"] == "rejected" and result["explanation"] is None
    assert result["report"] is source and result["report"]["selected"] is None
    assert result["execution"] == "not_run" and result["auto_act_allowed"] is False


def test_missing_axis_evidence_does_not_borrow_from_another_route():
    source = report("abstain")
    source["rejected"].append({"id": "another", "reasons": ["hardware_evidence_mismatch"]})
    with patch.object(api, "_post", side_effect=AssertionError("No inference without evidence")) as post:
        result = api.explain(source, "Quelle machine ?", focus="gpu-json", axe="machine")
    post.assert_not_called()
    assert result["status"] == "no_axis_evidence" and result["explanation"] is None
    assert result["model"] is None and result["endpoint"] is None and result["report"] is source
    assert result["report"]["selected"] is None and result["execution"] == "not_run"


def test_axis_requires_explicit_valid_value_and_target():
    with patch.object(api, "_post", side_effect=AssertionError("No inference for invalid input")):
        with pytest.raises(ValueError, match="Expected axe"):
            api.explain(report(), "Pourquoi ?", focus="gpu-json", axe=["lot"])
        with pytest.raises(ValueError, match="requires a rejected route"):
            api.explain(report(), "Pourquoi ?", axe="lot")


@pytest.mark.parametrize(("motif", "code"), [
    ("mauvais_fichier", "workload_evidence_mismatch"),
    ("echec_qualite", "quality_gate_not_passed"),
])
def test_explicit_lot_reason_rejects_other_reason(motif, code):
    source = mixed_report()
    source["rejected"][0]["reasons"].append("quality_gate_not_passed")
    other = "quality_gate_not_passed" if motif == "mauvais_fichier" else "workload_evidence_mismatch"
    def answer(reason):
        return response(json.dumps(dict(etat="abstention", route=None, motif=reason, auto_act_allowed=False)))
    with patch.object(api, "_post", return_value=answer(other)):
        result = api.explain(source, "Quel motif ?", focus="gpu-json", axe="lot", motif_lot=motif)
    assert result["status"] == "rejected" and result["report"] is source
    with patch.object(api, "_post", return_value=answer(code)):
        result = api.explain(source, "Quel motif ?", focus="gpu-json", axe="lot", motif_lot=motif)
    assert result["status"] == "verified" and result["explanation"]["motif"] == code


def test_explicit_lot_reason_requires_matching_evidence():
    source = report("abstain")
    with patch.object(api, "_post", side_effect=AssertionError("No model without matching evidence")):
        result = api.explain(source, "Quel fichier ?", focus="gpu-json", axe="lot", motif_lot="mauvais_fichier")
        assert result["status"] == "no_axis_evidence" and result["report"] is source
        with pytest.raises(ValueError):
            api.explain(source, "Pourquoi ?", focus="gpu-json", axe="machine", motif_lot="echec_qualite")
