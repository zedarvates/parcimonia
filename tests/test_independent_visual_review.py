import copy
import pytest
from test_visibility_scoring import CONTRACT_TRACKED, fixture
from test_visibility_scoring_v2 import audit_for
from tiberium_ai.visibility_scoring_v2 import adjudicate
from tiberium_ai.visual_resolution import resolve_visual
from tiberium_ai.independent_visual_review import apply_observation
from tiberium_ai.verification import hash_input

def setup_observation(visibility='visible'):
    report,first=fixture(12,'uncertain')
    adj=adjudicate(contract=CONTRACT_TRACKED,report=report,visibility=first,audit=audit_for(report))
    res=resolve_visual(contract=CONTRACT_TRACKED,adjudication=adj)
    o={'kind':'independent_visual_observation/v1','contract_hash':hash_input(CONTRACT_TRACKED),'image_sha256':report['screenshot_sha256'],
       'resolution_hash':hash_input(res),'observer_id':'separate','observer_version':'1',
       'elements':[{'track_id':'wall','visibility':visibility,'observation':'separate visual observation','region':'left',
                    'scores':[{'id':'material','score':42 if visibility=='visible' else None,'evidence':'observed','action':''}]}],
       'criteria':[{'id':x['id'],'score':68,'evidence':'independent visible evidence','action':''} for x in CONTRACT_TRACKED['criteria']]}
    return res,o

def test_observer_recovers_independent_scores_and_retains_review():
    res,o=setup_observation();before=copy.deepcopy(res)
    result=apply_observation(contract=CONTRACT_TRACKED,resolution=res,observation=o)
    assert res==before and result['report']['elements'][0]['scores'][0]['score']==42
    assert all(r['score']==68 for r in result['report']['results'])
    assert result['report']['evaluator_id']=='separate' and result['report']['evaluator_version']=='1'
    assert result['decision']['decision']=='review' and result['auto_act_allowed'] is False

def test_nonvisible_stays_unknown_and_numeric_refused():
    res,o=setup_observation('not_visible');r=apply_observation(contract=CONTRACT_TRACKED,resolution=res,observation=o)
    assert r['report']['elements'][0]['scores'][0]['score'] is None
    o['elements'][0]['scores'][0]['score']=0
    with pytest.raises(ValueError):apply_observation(contract=CONTRACT_TRACKED,resolution=res,observation=o)

@pytest.mark.parametrize('broken',['same_observer','image','resolution','missing'])
def test_fails_closed_on_bad_provenance(broken):
    res,o=setup_observation()
    if broken=='same_observer':o['observer_id']=res['report']['evaluator_id']
    if broken=='image':o['image_sha256']='0'*64
    if broken=='resolution':o['resolution_hash']='0'*64
    if broken=='missing':o['elements']=[]
    with pytest.raises(ValueError):apply_observation(contract=CONTRACT_TRACKED,resolution=res,observation=o)
