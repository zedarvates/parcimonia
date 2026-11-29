import pytest

from tiberium_ai.screenshot_calibration import apply_independent_review, calibrate_threshold, evaluate_threshold
from tiberium_ai.verification import hash_input


def row(num, group, split, score, annotation):
    return {"image_sha256": f"{num:064x}", "group": group, "split": split, "score": score, "annotation": annotation}


def test_insufficient_examples_do_not_create_threshold():
    rows = [row(1, "a", "train", 72, "defect"), row(2, "b", "test", 80, "defect")]
    assert calibrate_threshold(rows)["status"] == "insufficient_evidence"
    assert evaluate_threshold(rows, threshold=75)["splits"]["test"]["counts"]["false_accept"] == 1


def test_training_candidate_and_heldout_errors_are_separate():
    rows = [row(1,"a","train",40,"defect"), row(2,"a","train",90,"clear"),
            row(3,"b","test",95,"defect"), row(4,"b","test",85,"clear")]
    result = calibrate_threshold(rows)
    assert result["status"] == "experimental"
    assert 40 < result["candidate_threshold"] <= 90
    assert result["validation"]["splits"]["test"]["counts"]["false_accept"] == 1


def test_uncertain_and_unscored_are_not_truth_or_success():
    rows = [row(1,"a","train",90,"uncertain"), row(2,"a","train",None,"defect")]
    stats = evaluate_threshold(rows, threshold=75)["splits"]["train"]["counts"]
    assert stats["uncertain_annotation"] == stats["missing_score"] == 1
    assert stats["defect_detected"] == stats["false_accept"] == 0


def test_group_leak_and_duplicate_image_refused():
    with pytest.raises(ValueError):
        calibrate_threshold([row(1,"same","train",20,"defect"), row(2,"same","test",90,"clear")])
    with pytest.raises(ValueError):
        evaluate_threshold([row(1,"a","train",20,"defect"), row(1,"a","train",90,"clear")], threshold=75)


def test_independent_disagreement_overrides_success_or_continue_and_is_bound():
    report = {"kind":"screenshot_scoring/v1", "status":"evaluated", "screenshot_sha256":"a" * 64}
    review = {"image_sha256":"a" * 64, "report_hash":hash_input(report), "reviewer":"reviewer-1",
              "annotation":"defect", "contradicts_model":True, "evidence":"visible stretching"}
    out = apply_independent_review(report=report, decision={"decision":"continue"}, review=review)
    assert out["decision"] == "review"
    with pytest.raises(ValueError):
        apply_independent_review(report={**report, "screenshot_sha256":"b" * 64}, decision={"decision":"continue"}, review=review)
