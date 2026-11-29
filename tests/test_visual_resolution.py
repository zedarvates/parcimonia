from test_visibility_scoring import CONTRACT_TRACKED, fixture
from test_visibility_scoring_v2 import audit_for
from tiberium_ai.visibility_scoring_v2 import adjudicate
from tiberium_ai.visual_resolution import resolve_visual

def test_disputed_zero_is_provisional_and_not_usable():
    report,first=fixture(0,'uncertain')
    adj=adjudicate(contract=CONTRACT_TRACKED,report=report,visibility=first,audit=audit_for(report))
    result=resolve_visual(contract=CONTRACT_TRACKED,adjudication=adj)
    assert result['report']['elements'][0]['scores'][0]['score'] is None
    assert result['provisional_elements'][0]['scores'][0]['score']==0
    assert result['provisional_elements'][0]['usable_for_decision'] is False
    assert result['decision']['decision']=='review' and result['auto_act_allowed'] is False

def test_reverse_disagreement_preserves_raw_hypothesis():
    report,first=fixture(35,'visible')
    adj=adjudicate(contract=CONTRACT_TRACKED,report=report,visibility=first,audit=audit_for(report,'uncertain'))
    result=resolve_visual(contract=CONTRACT_TRACKED,adjudication=adj)
    assert result['provisional_elements'][0]['scores'][0]['score']==35
    assert result['report']['elements'][0]['scores'][0]['score'] is None

def test_all_unverified_global_claims_are_quarantined_with_source():
    report,first=fixture(10,'visible')
    adj=adjudicate(contract=CONTRACT_TRACKED,report=report,visibility=first,audit=audit_for(report))
    result=resolve_visual(contract=CONTRACT_TRACKED,adjudication=adj)
    assert all(row['score'] is None and row['action']=='' for row in result['report']['results'])
    assert all(row['evidence']=='Criterion evidence requires independent review.' for row in result['report']['results'])
    assert result['withheld_criteria']==adj['report']['results']
