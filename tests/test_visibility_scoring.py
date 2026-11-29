import copy
import pytest
from test_screenshot_scoring import CONTRACT, evaluate, payload
from tiberium_ai.screenshot_scoring import decide
from tiberium_ai.verification import hash_input
from tiberium_ai.visibility_scoring import gate_visibility

CONTRACT_TRACKED={**CONTRACT,'tracked_elements':[{'id':'wall','description':'wall'}]}

def fixture(score=0,visibility='not_visible'):
    body=payload(element_score=score);body['elements'][0]['track_id']='wall'
    report=evaluate(body,contract=CONTRACT_TRACKED)
    obs={'kind':'visibility_observation/v1','contract_hash':hash_input(CONTRACT_TRACKED),
         'image_sha256':report['screenshot_sha256'],'evaluator_id':'fixture','evaluator_version':'1',
         'elements':[{'track_id':'wall','visibility':visibility,'evidence':'not identifiable in image'}]}
    return report,obs

@pytest.mark.parametrize('visibility',['not_visible','uncertain'])
def test_nonvisible_is_unknown_and_original_score_is_preserved(visibility):
    report,obs=fixture(0,visibility);original=copy.deepcopy(report)
    result=gate_visibility(contract=CONTRACT_TRACKED,report=report,visibility=obs)
    assert report==original
    assert result['report']['elements'][0]['scores'][0]['score'] is None
    assert result['overrides'][0]['raw_element']['scores'][0]['score']==0
    assert result['overrides'][0]['had_numeric_score'] is True
    assert result['status']=='review_required' and result['auto_act_allowed'] is False
    assert decide(contract=CONTRACT_TRACKED,current=result['report'])['reason']=='criteria_unknown'

def test_visible_zero_is_not_reinterpreted_as_absence():
    report,obs=fixture(0,'visible')
    result=gate_visibility(contract=CONTRACT_TRACKED,report=report,visibility=obs)
    assert result['report']['elements'][0]['scores'][0]['score']==0
    assert result['overrides']==[]
    assert decide(contract=CONTRACT_TRACKED,current=result['report'])['decision']=='continue'

def test_stale_or_incomplete_visibility_rejected():
    report,obs=fixture()
    obs['image_sha256']='0'*64
    with pytest.raises(ValueError):gate_visibility(contract=CONTRACT_TRACKED,report=report,visibility=obs)
    report,obs=fixture();obs['elements']=[]
    with pytest.raises(ValueError):gate_visibility(contract=CONTRACT_TRACKED,report=report,visibility=obs)
    report,obs=fixture();obs['elements'][0]['visibility']='absent_from_world'
    with pytest.raises(ValueError):gate_visibility(contract=CONTRACT_TRACKED,report=report,visibility=obs)
