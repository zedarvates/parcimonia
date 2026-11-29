import pytest
from test_visibility_scoring import CONTRACT_TRACKED, fixture
from test_visibility_scoring_v2 import audit_for
from tiberium_ai.visibility_scoring_v2 import adjudicate
from tiberium_ai.visibility_decision_v2 import decide_adjudicated

def test_recovered_score_still_requires_review():
    report,first=fixture(0,'uncertain')
    result=adjudicate(contract=CONTRACT_TRACKED,report=report,visibility=first,audit=audit_for(report))
    decision=decide_adjudicated(contract=CONTRACT_TRACKED,adjudication=result)
    assert decision['base_decision']['decision']=='continue'
    assert decision['decision']=='review' and decision['reason']=='visual_audit_reservations'
    assert decision['auto_act_allowed'] is False

def test_clean_result_preserves_base_decision_and_invalid_rejected():
    report,first=fixture(0,'visible')
    result=adjudicate(contract=CONTRACT_TRACKED,report=report,visibility=first,audit=audit_for(report))
    assert decide_adjudicated(contract=CONTRACT_TRACKED,adjudication=result)['decision']=='continue'
    result['auto_act_allowed']=True
    with pytest.raises(ValueError):decide_adjudicated(contract=CONTRACT_TRACKED,adjudication=result)
