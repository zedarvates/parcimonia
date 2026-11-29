import copy
import pytest
from test_screenshot_scoring import CONTRACT, PNG, evaluate, payload, review_for
from tiberium_ai.goal_scoring_loop import observe_step
from tiberium_ai.screenshot_scoring import decide

PROCEDURE={'goal':CONTRACT['objective'],'constraints':['aucune exécution automatique'],'steps':['évaluer']}


def run(report, history=(), **kwargs):
    return observe_step(contract=CONTRACT,report=report,decision=decide(contract=CONTRACT,current=report),
        procedure=PROCEDURE,history=list(history),scene_key=kwargs.pop('scene_key','a'*64),
        criterion_id='overall',track_id=None,review=kwargs.pop('review','clear'),**kwargs)


def test_three_bound_rounds_detect_stagnation_and_emit_question_and_proposal():
    reports=[evaluate(payload(global_score=40,element_score=30),screenshot=PNG+bytes([i])) for i in range(3)]
    history=[]
    for report in reports:
        result=run(report,history);history=result['history']
    assert result['assessment']['signal']=='stagnation'
    assert result['proposal']['status']=='proposed'
    assert result['auto_act_allowed'] is False
    assert CONTRACT['criteria'][0]['question'] in result['selected_question']['question']
    assert result['proposal']['candidate']['goal']==CONTRACT['objective']


def test_review_and_comparison_identity_cannot_be_overridden():
    report=evaluate(payload(global_score=40,element_score=None))
    first=run(report,review='clear')
    assert first['history'][0]['review']=='unknown'
    assert first['assessment']['signal']=='insufficient_evidence'
    with pytest.raises(ValueError):run(report,first['history'],scene_key='b'*64)
    wrong=copy.deepcopy(PROCEDURE);wrong['goal']='unrelated'
    with pytest.raises(ValueError):
        observe_step(contract=CONTRACT,report=report,decision=decide(contract=CONTRACT,current=report),
            procedure=wrong,history=[],scene_key='a'*64,criterion_id='overall',track_id=None,review='clear')


def test_duplicate_artifact_produces_no_claim_of_numeric_stagnation():
    report=evaluate(payload(global_score=40,element_score=30))
    first=run(report);second=run(report,first['history'])
    assert second['assessment']['signal']=='unchanged_artifact'


def test_conflicting_review_is_a_proposal_not_a_cleared_result():
    report=evaluate(payload(global_score=40,element_score=30))
    decision=decide(contract=CONTRACT,current=report,independent_review=review_for(report,'defect',True))
    result=observe_step(contract=CONTRACT,report=report,decision=decision,procedure=PROCEDURE,
        history=[],scene_key='a'*64,criterion_id='overall',track_id=None,review='clear')
    assert result['history'][0]['review']=='conflict'
    assert result['assessment']['signal']=='review_conflict'
    assert result['proposal']['status']=='proposed' and result['auto_act_allowed'] is False
