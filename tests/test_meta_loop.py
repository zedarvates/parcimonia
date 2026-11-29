import copy
import pytest

from tiberium_ai.meta_loop import assess, begin_trial, propose, rollback
from tiberium_ai.verification import hash_input


PROCEDURE={'goal':'visual quality','constraints':['no automatic execution'],'steps':['evaluate screenshot']}


def row(index, score=40, *, status='verified', review='clear', artifact=None, key='a'*64):
    return {'iteration':index,'execution_id':f'{index:064x}','artifact_sha256':artifact or f'{index+10:064x}',
            'comparison_key':key,'status':status,'review':review,'score':score}


def test_real_stagnation_requires_comparability_reviews_and_distinct_artifacts():
    history=[row(1,40),row(2,40.5),row(3,41)]
    assert assess(history,target_score=75)['signal']=='stagnation'
    assert assess(history)['signal']=='insufficient_evidence'
    assert assess([row(1,40),row(2,45),row(3,46)],target_score=75)['signal']=='progress_observed'
    assert assess([row(1,40),row(2,45),row(3,39)],target_score=75)['signal']=='regression'
    assert assess([row(1,100),row(2,100),row(3,100)],target_score=100)['signal']=='target_met_declared'
    assert assess([row(1,40),row(2,40,review='unknown'),row(3,40)])['signal']=='insufficient_evidence'
    assert assess([row(1,40),row(2,40,key='b'*64),row(3,40)])['signal']=='insufficient_evidence'
    assert assess([row(1,40),row(2,40),row(3,40,review='conflict')])['signal']=='review_conflict'


def test_repeated_artifact_and_invalid_format_are_not_numeric_stagnation():
    assert assess([row(1),row(2,artifact=f'{11:064x}')])['signal']=='unchanged_artifact'
    assert assess([row(1,None,status='invalid_format'),row(2,None,status='invalid_format')])['signal']=='format_failures'
    assert assess([row(1,None,status='backend_error'),row(2,None,status='backend_error')])['signal']=='insufficient_evidence'
    with pytest.raises(ValueError): assess([row(1),row(1)])
    with pytest.raises(ValueError): assess([row(1,42,status='invalid_format')])


def test_trial_is_explicit_immutable_and_rollback_checks_exact_head():
    assessment=assess([row(1,None,status='invalid_format'),row(2,None,status='invalid_format')])
    proposal=propose(PROCEDURE,assessment)
    assert proposal['auto_act_allowed'] is False and len(PROCEDURE['steps'])==1
    trial=begin_trial(PROCEDURE,proposal,expected_base_hash=hash_input(PROCEDURE))
    assert trial['active']['goal']==PROCEDURE['goal'] and trial['active']['constraints']==PROCEDURE['constraints']
    restored=rollback(trial,expected_active_hash=trial['active_hash'])
    assert restored['active']==PROCEDURE and restored['active_hash']==hash_input(PROCEDURE)
    with pytest.raises(ValueError): begin_trial(PROCEDURE,proposal,expected_base_hash='0'*64)
    tampered=copy.deepcopy(trial);tampered['active']['steps'].append('unexpected')
    with pytest.raises(ValueError): rollback(tampered,expected_active_hash=trial['active_hash'])
    tampered=copy.deepcopy(proposal);tampered['candidate']['constraints']=[];tampered['candidate_hash']=hash_input(tampered['candidate'])
    with pytest.raises(ValueError): begin_trial(PROCEDURE,tampered,expected_base_hash=hash_input(PROCEDURE))


def test_no_revision_from_insufficient_evidence_and_no_duplicate_step():
    assert propose(PROCEDURE,assess([row(1)]))['status']=='abstained'
    p=propose(PROCEDURE,assess([row(1),row(2),row(3)],target_score=75))
    assert propose(p['candidate'],assess([row(1),row(2),row(3)],target_score=75))['reason']=='budget_or_duplicate'
