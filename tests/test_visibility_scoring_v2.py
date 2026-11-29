import copy
import pytest
from test_visibility_scoring import CONTRACT_TRACKED, fixture
from tiberium_ai.visibility_scoring_v2 import adjudicate
from tiberium_ai.verification import hash_input

def audit_for(report, visibility='visible', support='supported'):
    return {'kind':'visual_audit/v1','contract_hash':hash_input(CONTRACT_TRACKED),
            'image_sha256':report['screenshot_sha256'],'source_report_hash':hash_input(report),
            'evaluator_id':'second','evaluator_version':'1',
            'elements':[{'track_id':'wall','visibility':visibility,'evidence':'specific observation'}],
            'criteria':[{'criterion_id':c['id'],'support':support,'evidence':'claim observation'} for c in CONTRACT_TRACKED['criteria']]}

def test_visible_second_observation_recovers_zero_and_keeps_disagreement():
    report,first=fixture(0,'uncertain'); before=copy.deepcopy(report)
    result=adjudicate(contract=CONTRACT_TRACKED,report=report,visibility=first,audit=audit_for(report))
    assert report==before and result['report']['elements'][0]['scores'][0]['score']==0
    assert result['status']=='review_required' and result['reservations'][0]['type']=='visibility_disagreement'
    assert not result['auto_act_allowed']

def test_contradictory_visibility_masks_and_preserves_raw():
    report,first=fixture(35,'visible')
    result=adjudicate(contract=CONTRACT_TRACKED,report=report,visibility=first,audit=audit_for(report,'uncertain'))
    assert result['report']['elements'][0]['scores'][0]['score'] is None
    assert any(x['type']=='visibility_masked' and x['raw_element']['scores'][0]['score']==35 for x in result['reservations'])

@pytest.mark.parametrize('support',['uncertain','unsupported'])
def test_unverified_criterion_claim_is_quarantined(support):
    report,first=fixture(10,'visible')
    result=adjudicate(contract=CONTRACT_TRACKED,report=report,visibility=first,audit=audit_for(report,support=support))
    assert all(x['score'] is None for x in result['report']['results'])
    assert all(x['raw_result']['score'] is not None for x in result['reservations'] if x['type']=='criterion_claim_unverified')

def test_stale_or_missing_audit_rejected():
    report,first=fixture(); audit=audit_for(report);audit['source_report_hash']='0'*64
    with pytest.raises(ValueError): adjudicate(contract=CONTRACT_TRACKED,report=report,visibility=first,audit=audit)
    audit=audit_for(report);audit['criteria']=[]
    with pytest.raises(ValueError): adjudicate(contract=CONTRACT_TRACKED,report=report,visibility=first,audit=audit)
