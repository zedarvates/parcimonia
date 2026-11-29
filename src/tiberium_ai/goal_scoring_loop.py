"""Explicit bridge from screenshot question cards to advisory meta-loop state.

No automatic execution, image comparison, authentication or model calls.
"""
from __future__ import annotations

import copy
import re
from typing import Any

from .criterion_questions import build_cards
from .meta_loop import assess, propose
from .verification import hash_input


def observe_step(*, contract: dict[str, Any], report: dict[str, Any],
                 decision: dict[str, Any], procedure: dict[str, Any],
                 history: list[dict[str, Any]], scene_key: str,
                 criterion_id: str, track_id: str | None,
                 review: str, min_improvement: float = 1.0) -> dict[str, Any]:
    """Attach a single scoring observation and generate bounded advice.

    ``scene_key`` and ``review`` are supplied declarations, not verified visual
    correspondence or authenticated review. A review decision can never be
    overridden by a caller's ``clear`` label. The input history is not changed.
    """
    if not isinstance(history,list) or len(history)>=64:
        raise ValueError('invalid history')
    if not isinstance(scene_key,str) or not re.fullmatch(r'[a-f0-9]{64}',scene_key):
        raise ValueError('scene key must be a sha256 declaration')
    if review not in ('clear','conflict','unknown'):
        raise ValueError('invalid review status')
    if not isinstance(procedure,dict) or procedure.get('goal')!=contract.get('objective'):
        raise ValueError('procedure goal must match contract')
    cards=build_cards(contract=contract,source_report=report,decision=decision,iteration=len(history)+1)
    if cards['omitted_count']:
        raise ValueError('question budget insufficient')
    matches=[c for c in cards['cards'] if c['criterion_id']==criterion_id and c['track_id']==track_id]
    if len(matches)!=1:
        raise ValueError('criterion and track must identify one question')
    card=matches[0]
    comparison_key=hash_input({'contract_hash':cards['contract_hash'],'evaluator_id':report['evaluator_id'],
         'evaluator_version':report['evaluator_version'],'reference_sha256':report.get('reference_sha256'),
         'scene_key':scene_key,'criterion_id':criterion_id,'track_id':track_id})
    if any(not isinstance(row,dict) or row.get('comparison_key')!=comparison_key for row in history):
        raise ValueError('history differs from declared comparison')
    if decision['decision']=='review' or decision.get('progress_reservations'):
        # Even a wrongly asserted clear cannot wash away a current review.
        review='conflict' if ('conflict' in str(decision.get('reason','')) or any('conflict' in x for x in decision.get('progress_reservations',[]))) else 'unknown'
    row={'iteration':len(history)+1,'execution_id':hash_input({'iteration':len(history)+1,'report':cards['report_hash'],
         'decision':cards['decision_hash'],'comparison_key':comparison_key}),
         'artifact_sha256':report['screenshot_sha256'],'comparison_key':comparison_key,
         'status':'verified','review':review,'score':card['answer']['score']}
    new_history=copy.deepcopy(history)+[row]
    assessment=assess(new_history,min_improvement=min_improvement,target_score=card['answer']['threshold'])
    proposal=propose(procedure,assessment)
    return {'kind':'goal_scoring_loop.observation/v1','questions':cards,'selected_question':card,
            'history':new_history,'assessment':assessment,'proposal':proposal,
            'limitation':'Images, scene identity and review independence are not verified. Advice does not execute work.',
            'auto_act_allowed':False}
