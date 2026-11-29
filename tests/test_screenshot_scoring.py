import json
import struct
import binascii

import pytest
from tiberium_ai.verification import hash_input

from tiberium_ai.screenshot_scoring import decide, evaluate_screenshot, iterate_screenshots


HEADER = b"IHDR" + struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
PNG = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + HEADER + struct.pack(">I", binascii.crc32(HEADER))
CONTRACT = {"objective": "Jeu réaliste", "style": "Photo naturelle", "criteria": [
    {"id": "overall", "scope": "global", "question": "Rendu global ?", "threshold": 80},
    {"id": "material", "scope": "element", "question": "Matériau réaliste ?", "threshold": 75},
]}


def payload(global_score=90, element_score=50):
    def row(key, score):
        return {"id": key, "score": score, "evidence": "visible", "action": "améliorer"}
    return {"results": [row("overall", global_score), row("material", 90)],
            "elements": [{"name": "mur", "region": "gauche", "observation": "pierre",
                          "scores": [row("material", element_score)]}]}


def evaluate(data, *, contract=CONTRACT, reference=None, status="completed", version="1", screenshot=PNG):
    return evaluate_screenshot(contract=contract, screenshot=screenshot, reference=reference,
        evaluator_id="fixture", evaluator_version=version,
        vision=lambda messages: {"status": status, "content": json.dumps(data)})


def review_for(report, annotation="clear", contradicts=False):
    return {"image_sha256":report["screenshot_sha256"], "report_hash":hash_input(report),
            "reviewer":"independent", "annotation":annotation, "contradicts_model":contradicts,
            "evidence":"independent visible review"}


def test_element_threshold_overrides_high_global_and_budget():
    report = evaluate(payload())
    decision = decide(contract=CONTRACT, current=report)
    assert decision["decision"] == "continue"
    assert decision["progress"][-1]["met"] is False
    assert decide(contract=CONTRACT, current=report, iteration=4)["reason"] == "iteration_budget_exhausted"


def test_unknown_and_missing_inventory_require_review():
    assert decide(contract=CONTRACT, current=evaluate(payload(element_score=None)))["reason"] == "criteria_unknown"
    empty = payload()
    empty["elements"] = []
    assert decide(contract=CONTRACT, current=evaluate(empty))["reason"] == "no_elements_identified"


def test_comparison_requires_same_contract_reference_and_evaluator():
    old = evaluate(payload(global_score=60, element_score=60))
    new = evaluate(payload(global_score=90, element_score=90), screenshot=PNG + b'changed')
    result = decide(contract=CONTRACT, current=new, previous=old, previous_independent_review=review_for(old))
    assert result["decision"] == "target_reached"
    assert result["comparable"] and result["progress"][0]["delta"] == 30
    assert not decide(contract=CONTRACT, current=evaluate(payload(), version="2"), previous=old)["comparable"]
    assert not decide(contract=CONTRACT, current=evaluate(payload(), reference=PNG), previous=old)["comparable"]


@pytest.mark.parametrize("broken", [True, -1, 101, float("nan")])
def test_invalid_scores_abstain(broken):
    report = evaluate(payload(element_score=broken))
    assert report["status"] == "abstained"
    assert decide(contract=CONTRACT, current=report)["decision"] == "review"


def test_truncated_backend_and_duplicate_criteria_abstain():
    assert evaluate(payload(), status="truncated")["status"] == "abstained"
    data = payload()
    data["results"][1]["id"] = "overall"
    assert evaluate(data)["status"] == "abstained"


def test_request_contains_target_then_reference_and_real_hashes():
    calls = []
    def backend(messages):
        calls.append(messages)
        return {"status": "completed", "content": json.dumps(payload())}
    report = evaluate_screenshot(contract=CONTRACT, screenshot=PNG, reference=PNG,
                                 evaluator_id="fixture", evaluator_version="1", vision=backend)
    assert len(calls[0][0]["content"]) == 3
    assert report["screenshot_sha256"] == report["reference_sha256"]


def test_iteration_calls_host_only_for_failed_threshold_then_stops():
    outputs = iter([payload(element_score=40), payload(element_score=90)])
    calls = []
    result = iterate_screenshots(contract=CONTRACT, initial=PNG, evaluator_id="fixture", evaluator_version="1",
        vision=lambda messages: {"status": "completed", "content": json.dumps(next(outputs))},
        improve=lambda image, decision: calls.append(decision) or image + b'changed', reviewer=review_for)
    assert result["status"] == "target_reached"
    assert len(result["history"]) == 2 and len(calls) == 1


def test_iteration_abstains_without_modification_when_backend_fails():
    result = iterate_screenshots(contract=CONTRACT, initial=PNG, evaluator_id="fixture", evaluator_version="1",
        vision=lambda messages: {"status": "timeout"},
        improve=lambda *_: pytest.fail("must not improve on unknown evaluation"))
    assert result["reason"] == "evaluation_unavailable"


def test_element_progress_and_identical_capture_are_explicit():
    old = evaluate(payload(element_score=40))
    new = evaluate(payload(element_score=70))
    decision = decide(contract=CONTRACT, current=new, previous=old)
    element = decision["progress"][-1]
    assert (element["previous"], element["delta"], element["match"]) == (40, 30, "matched_by_name")
    assert decision["tracking"]["same_capture"] is True
    assert decision["reason"] == "unchanged_capture_requires_review"


def test_same_capture_cannot_turn_score_variation_into_success_or_continue():
    old = evaluate(payload(element_score=40))
    for new_score in (50, 90):
        decision = decide(contract=CONTRACT, current=evaluate(payload(element_score=new_score)), previous=old)
        assert decision["decision"] == "review"
        assert decision["reason"] == "unchanged_capture_requires_review"


def test_iteration_stops_after_unchanged_image_even_if_score_increases():
    outputs = iter([payload(element_score=40), payload(element_score=90)])
    calls = []
    result = iterate_screenshots(contract=CONTRACT, initial=PNG, evaluator_id="fixture", evaluator_version="1",
        vision=lambda messages: {"status": "completed", "content": json.dumps(next(outputs))},
        improve=lambda image, decision: calls.append(decision) or image)
    assert result["status"] == "review"
    assert result["reason"] == "unchanged_capture_requires_review"
    assert len(calls) == 1


def test_duplicate_names_abstain_from_pairing_and_removed_is_not_absence():
    data = payload()
    duplicate = dict(data["elements"][0], region="droite")
    data["elements"].append(duplicate)
    old = evaluate(data)
    new = evaluate(payload(element_score=70))
    decision = decide(contract=CONTRACT, current=new, previous=old)
    assert decision["progress"][-1]["match"] == "ambiguous"
    assert decision["progress"][-1]["delta"] is None
    assert decision["reason"] == "element_tracking_incomplete"
    renamed = payload()
    renamed["elements"][0]["name"] = "arbre"
    decision = decide(contract=CONTRACT, current=evaluate(renamed), previous=new)
    assert decision["tracking"]["missing"][0]["status"] == "not_identified_in_current"
    assert decision["decision"] == "review"


def test_declared_track_id_survives_renaming_and_is_bound_to_contract():
    contract = {**CONTRACT, "tracked_elements": [{"id": "wall", "description": "wall on left"}]}
    first = payload(element_score=40)
    first["elements"][0]["track_id"] = "wall"
    second = payload(element_score=65)
    second["elements"][0].update(track_id="wall", name="stone facade", region="center")
    old, new = evaluate(first, contract=contract), evaluate(second, contract=contract)
    row = decide(contract=contract, current=new, previous=old)["progress"][-1]
    assert (row["track_id"], row["match"], row["delta"]) == ("wall", "matched_by_track_id", 25)


def test_tracked_inventory_missing_duplicated_or_unknown_abstains():
    contract = {**CONTRACT, "tracked_elements": [{"id": "wall", "description": "wall"}]}
    data = payload()
    data["elements"][0]["track_id"] = "unknown"
    assert evaluate(data, contract=contract)["status"] == "abstained"
    data["elements"] = []
    assert evaluate(data, contract=contract)["status"] == "abstained"
    data = payload()
    data["elements"][0]["track_id"] = "wall"
    data["elements"].append(dict(data["elements"][0]))
    assert evaluate(data, contract=contract)["status"] == "abstained"


def test_tracked_unknown_scores_do_not_become_zero_or_progress():
    contract = {**CONTRACT, "tracked_elements": [{"id": "wall", "description": "wall"}]}
    data = payload(element_score=None)
    data["elements"][0]["track_id"] = "wall"
    result = decide(contract=contract, current=evaluate(data, contract=contract))
    assert result["reason"] == "criteria_unknown"
    assert result["progress"][-1]["score"] is None


def test_review_is_bound_and_can_block_target_or_continuation():
    for score in (90, 40):
        report = evaluate(payload(element_score=score))
        review = {"image_sha256":report["screenshot_sha256"], "report_hash":hash_input(report),
                  "reviewer":"independent", "annotation":"defect", "contradicts_model":True,
                  "evidence":"visible defect"}
        out = decide(contract=CONTRACT, current=report, independent_review=review)
        assert out["reason"] == "independent_review_conflict_or_uncertainty"
        review["report_hash"] = "0" * 64
        with pytest.raises(ValueError):
            decide(contract=CONTRACT, current=report, independent_review=review)


def test_required_review_and_loop_do_not_accept_or_continue_on_contradiction():
    report = evaluate(payload(element_score=90))
    assert decide(contract=CONTRACT, current=report, require_independent_review=True)["reason"] == "independent_review_required"
    def reviewer(report):
        return {"image_sha256":report["screenshot_sha256"], "report_hash":hash_input(report),
                "reviewer":"independent", "annotation":"defect", "contradicts_model":True, "evidence":"defect"}
    result = iterate_screenshots(contract=CONTRACT, initial=PNG, evaluator_id="fixture", evaluator_version="1",
        vision=lambda _: {"status":"completed", "content":json.dumps(payload(element_score=40))},
        improve=lambda *_: pytest.fail("review conflict must stop work"), reviewer=reviewer)
    assert result["reason"] == "independent_review_conflict_or_uncertainty"


def test_tampered_report_cannot_hide_element_score():
    report = evaluate(payload(element_score=90))
    report['elements'][0]['scores'] = []
    with pytest.raises(ValueError):
        decide(contract=CONTRACT, current=report)


def test_review_agreement_and_reviewer_failure_preserve_evaluation():
    report = evaluate(payload(element_score=90))
    review = {"image_sha256":report["screenshot_sha256"], "report_hash":hash_input(report),
              "reviewer":"independent", "annotation":"clear", "contradicts_model":False, "evidence":"visible area"}
    assert decide(contract=CONTRACT, current=report, independent_review=review,
                  require_independent_review=True)['decision'] == 'target_reached'
    review['annotation'] = 'uncertain'
    assert decide(contract=CONTRACT, current=report, independent_review=review)['decision'] == 'review'
    def failed_reviewer(_):
        raise RuntimeError('offline')
    result = iterate_screenshots(contract=CONTRACT, initial=PNG, evaluator_id='fixture', evaluator_version='1',
        vision=lambda _: {'status':'completed','content':json.dumps(payload(element_score=40))},
        improve=lambda *_: pytest.fail('review failed'), reviewer=failed_reviewer)
    assert result['reason'] == 'reviewer_error'
    assert result['history'][0]['report']['status'] == 'evaluated'


def test_previous_review_reservations_are_bound_and_propagated():
    old = evaluate(payload(global_score=60, element_score=40))
    new = evaluate(payload(global_score=95, element_score=95), screenshot=PNG+b'new')
    missing = decide(contract=CONTRACT, current=new, previous=old)
    assert (missing['decision'], missing['reason']) == ('review', 'previous_independent_review_missing')
    assert missing['tracking']['previous_review_status'] == 'not_provided'
    conflict = decide(contract=CONTRACT, current=new, previous=old, previous_independent_review=review_for(old, 'defect', True))
    assert conflict['reason'] == 'previous_review_conflict_or_uncertainty'
    assert conflict['progress'][-1]['delta'] == 55
    assert conflict['progress_reservations'] == ['previous_review_conflict_or_uncertainty']
    uncertain = decide(contract=CONTRACT, current=new, previous=old, previous_independent_review=review_for(old, 'uncertain'))
    assert uncertain['decision'] == 'review'
    assert decide(contract=CONTRACT, current=new, previous=old, previous_independent_review=review_for(old))['decision'] == 'target_reached'
    wrong = review_for(old); wrong['report_hash'] = '0'*64
    with pytest.raises(ValueError):
        decide(contract=CONTRACT, current=new, previous=old, previous_independent_review=wrong)
    with pytest.raises(ValueError):
        decide(contract=CONTRACT, current=new, previous_independent_review=review_for(old))


def test_previous_defect_blocks_progress_when_old_scores_claimed_success():
    old = evaluate(payload(global_score=95, element_score=95))
    new = evaluate(payload(global_score=96, element_score=96), screenshot=PNG+b'new')
    result = decide(contract=CONTRACT, current=new, previous=old, previous_independent_review=review_for(old, 'defect'))
    assert result['reason'] == 'previous_review_conflict_or_uncertainty'


def test_missing_elements_still_exposes_previous_reservation():
    old = evaluate(payload(element_score=40))
    data = payload(); data['elements'] = []
    new = evaluate(data, screenshot=PNG+b'new')
    result = decide(contract=CONTRACT, current=new, previous=old,
                    previous_independent_review=review_for(old, 'uncertain'))
    assert result['reason'] == 'no_elements_identified'
    assert result['progress_reservations'] == ['previous_review_conflict_or_uncertainty']
