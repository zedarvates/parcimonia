from test_visibility_scoring import CONTRACT_TRACKED, fixture
from test_visibility_scoring_v2 import audit_for
from tiberium_ai.visibility_scoring_v2 import adjudicate
from tiberium_ai.visibility_conservative import hold_disputed_restorations

def test_disputed_restoration_is_provisional_and_preserved():
    report,first=fixture(0,'not_visible')
    v2=adjudicate(contract=CONTRACT_TRACKED,report=report,visibility=first,audit=audit_for(report))
    result=hold_disputed_restorations(contract=CONTRACT_TRACKED,adjudication=v2)
    assert result['adjudication']['report']['elements'][0]['scores'][0]['score'] is None
    assert result['provisional_restorations'][0]['provisional_visible_element']['scores'][0]['score']==0
    assert result['decision']['decision']=='review'
    assert v2['report']['elements'][0]['scores'][0]['score']==0

def test_consensus_visible_zero_retained():
    report,first=fixture(0,'visible')
    v2=adjudicate(contract=CONTRACT_TRACKED,report=report,visibility=first,audit=audit_for(report))
    result=hold_disputed_restorations(contract=CONTRACT_TRACKED,adjudication=v2)
    assert result['adjudication']['report']['elements'][0]['scores'][0]['score']==0
    assert result['provisional_restorations']==[]
