"""Experimental visibility gate; explicit absence differs from a low score.

Visibility is a caller-supplied observation, not verified visual truth. A
disagreement is preserved and forces review; no project or model is run here.
"""
from __future__ import annotations

import copy
from typing import Any

from .screenshot_scoring import _contract, _text, _validate_evaluated_report
from .verification import hash_input


def gate_visibility(*, contract: dict[str, Any], report: dict[str, Any],
                    visibility: dict[str, Any]) -> dict[str, Any]:
    """Mask scores for not-visible/uncertain elements, retaining original data.

    ``not_visible`` means not identifiable in this image, never absence from
    the scene. This is a safety gate over declared evidence, not a detector.
    """
    _contract(contract)
    tracks={x['id'] for x in contract.get('tracked_elements',[])}
    if not tracks:
        raise ValueError('explicit tracked inventory required')
    if (not isinstance(report,dict) or report.get('kind')!='screenshot_scoring/v1'
            or report.get('status')!='evaluated' or report.get('contract_hash')!=hash_input(contract)):
        raise ValueError('evaluated report must match contract')
    _validate_evaluated_report(contract,report)
    keys={'kind','contract_hash','image_sha256','evaluator_id','evaluator_version','elements'}
    if not isinstance(visibility,dict) or set(visibility)!=keys or visibility['kind']!='visibility_observation/v1':
        raise ValueError('invalid visibility observation')
    if visibility['contract_hash']!=hash_input(contract) or visibility['image_sha256']!=report['screenshot_sha256']:
        raise ValueError('visibility does not match image or contract')
    _text(visibility['evaluator_id'],'visibility evaluator id');_text(visibility['evaluator_version'],'visibility evaluator version')
    entries=visibility['elements']
    if not isinstance(entries,list) or len(entries)!=len(tracks):
        raise ValueError('incomplete visibility inventory')
    by_id={}
    for item in entries:
        if not isinstance(item,dict) or set(item)!={'track_id','visibility','evidence'}:
            raise ValueError('invalid visibility element')
        ident=item['track_id']
        if not isinstance(ident,str) or ident not in tracks or ident in by_id or item['visibility'] not in ('visible','not_visible','uncertain'):
            raise ValueError('invalid visibility identity or state')
        _text(item['evidence'],'visibility evidence');by_id[ident]=item
    result=copy.deepcopy(report);overrides=[]
    for element in result['elements']:
        state=by_id[element['track_id']]
        if state['visibility']=='visible':
            continue
        raw=copy.deepcopy(element)
        for row in element['scores']:
            row['score']=None;row['evidence']=state['evidence'];row['action']=''
        element['observation']=state['evidence'];element['region']='not_identified'
        overrides.append({'track_id':element['track_id'],'visibility':state['visibility'],
                          'raw_element':raw,'visibility_evidence':state['evidence'],
                          'had_numeric_score':any(row['score'] is not None for row in raw['scores'])})
    result['visibility_gate']={'source_report_hash':hash_input(report),'visibility_hash':hash_input(visibility),
                               'note':'Visibility is declared, not authenticated or independently verified.'}
    return {'kind':'visibility_gated_scoring/v1','status':'review_required' if overrides else 'no_visibility_override',
            'report':result,'overrides':overrides,'source_report_hash':hash_input(report),
            'visibility_hash':hash_input(visibility),'auto_act_allowed':False,
            'limitation':'Declared visibility can be wrong; retain raw report and request independent review.'}
