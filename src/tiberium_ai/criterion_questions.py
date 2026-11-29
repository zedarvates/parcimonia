"""Deterministic, evidence-bound question cards for screenshot scoring.

No model, semantic inference, execution or truth certification. The caller
chooses whether and how to send the generated material to another component.
"""
from __future__ import annotations

import math
from typing import Any
from .screenshot_scoring import _contract, _validate_evaluated_report
from .verification import hash_input


def build_cards(*, contract: dict[str, Any], source_report: dict[str, Any], decision: dict[str, Any],
                iteration: int, max_questions: int = 64) -> dict[str, Any]:
    """Use only the caller's questions and decision rows, preserving unknowns."""
    _contract(contract)
    if (not isinstance(source_report,dict) or source_report.get('kind')!='screenshot_scoring/v1'
            or source_report.get('status')!='evaluated' or source_report.get('contract_hash')!=hash_input(contract)):
        raise ValueError("report must match exact contract")
    _validate_evaluated_report(contract,source_report)
    if type(iteration) is not int or iteration < 1 or type(max_questions) is not int or not 1 <= max_questions <= 128:
        raise ValueError("invalid iteration or budget")
    if not isinstance(decision, dict) or decision.get('decision') not in ('continue','review','target_reached'):
        raise ValueError("invalid decision")
    rows=decision.get('progress')
    if not isinstance(rows, list) or len(rows)>1000:
        raise ValueError("invalid progress")
    reservations=decision.get('progress_reservations', [])
    if not isinstance(reservations,list) or any(not isinstance(x,str) or not x.strip() for x in reservations):
        raise ValueError("invalid progress reservations")
    if reservations and decision['decision']!='review':
        raise ValueError("progress reservations require review")
    criteria={c['id']:c for c in contract['criteria']}
    expected=[]
    for item in source_report['results']:
        expected.append((item['id'],None,None,None,item))
    for element in source_report['elements']:
        for item in element['scores']:
            expected.append((item['id'],element.get('track_id'),element['name'],element['region'],item))
    if len(rows)!=len(expected):
        raise ValueError("progress does not cover report")
    used=set()
    cards=[]
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get('id'),str) or row['id'] not in criteria:
            raise ValueError("unknown criterion")
        criterion=criteria[row['id']]
        if row.get('scope')!=criterion['scope'] or row.get('threshold')!=criterion['threshold']:
            raise ValueError("criterion mismatch")
        for key in ('score','previous','delta'):
            value=row.get(key)
            if value is not None and (type(value) not in (int,float) or not math.isfinite(value)):
                raise ValueError("invalid score or delta")
        score=row.get('score')
        if score is not None and not 0 <= score <= 100:
            raise ValueError("invalid score")
        met=row.get('met')
        if met is not None and type(met) is not bool:
            raise ValueError("invalid threshold status")
        if met != (None if score is None else score >= criterion['threshold']):
            raise ValueError("inconsistent threshold status")
        for key in ('evidence','action'):
            if not isinstance(row.get(key),str) or len(row[key])>2000:
                raise ValueError("invalid evidence or action")
        element=row.get('element')
        if element is not None and (not isinstance(element,str) or not element.strip() or len(element)>2000):
            raise ValueError("invalid element")
        matches=[i for i,(key,track,name,region,src) in enumerate(expected) if i not in used
                 and key==row['id'] and track==row.get('track_id') and name==element
                 and region==row.get('region') and all(src[k]==row.get(k) for k in ('score','evidence','action'))]
        if len(matches)!=1:
            raise ValueError("progress does not uniquely match report")
        used.add(matches[0])
        subject=element or ('ensemble de la scène' if criterion['scope']=='global' else 'ensemble des éléments')
        # Variants only alter wording; the literal criterion and subject remain.
        if iteration % 2:
            question=f"Pour {subject} : {criterion['question']}"
        else:
            question=f"{criterion['question']} Élément évalué : {subject}."
        status='unknown' if score is None else ('review_required' if decision['decision']=='review' else 'reported')
        cards.append({'criterion_id':row['id'],'scope':criterion['scope'],'track_id':row.get('track_id'),
                      'subject':subject,'question':question,'status':status,
                      'answer':{'score':score,'threshold':criterion['threshold'],'met':met,
                                'previous':row.get('previous'),'delta':row.get('delta'),
                                'evidence':row['evidence'],'action':row['action']},
                      'match':row.get('match')})
    return {'kind':'criterion_questions/v1','objective':contract['objective'],'style':contract['style'],
            'contract_hash':hash_input(contract),'report_hash':hash_input(source_report),'decision_hash':hash_input(decision),
            'decision':decision['decision'],'reason':decision.get('reason'),
            'progress_reservations':reservations,
            'cards':cards[:max_questions],'omitted_count':max(0,len(cards)-max_questions),
            'limitation':'Questions are templated from supplied criteria; answers are copied from supplied judgments, not verified facts.',
            'auto_act_allowed':False}
