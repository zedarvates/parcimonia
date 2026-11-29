"""Provisional presentation of visual conflicts, with global claims quarantined.

Experimental and deterministic: this module does not verify visual facts.
"""
from __future__ import annotations

import copy
from typing import Any

from .visibility_conservative import hold_disputed_restorations
from .visibility_decision_v2 import decide_adjudicated


def resolve_visual(*, contract: dict[str, Any], adjudication: dict[str, Any]) -> dict[str, Any]:
    """Expose disputed scores as hypotheses while withholding them from decisions.

    Global model statements and scores are quarantined pending independent
    review: a same-model audit is not independent verification. No raw visual
    assertions from disputed alternatives are repeated as established facts.
    """
    guarded = hold_disputed_restorations(contract=contract, adjudication=adjudication)
    safe = copy.deepcopy(guarded['adjudication'])
    by_track = {}
    for item in guarded['provisional_restorations']:
        by_track[item['track_id']] = item['provisional_visible_element']
    for item in safe['reservations']:
        if item.get('type') == 'visibility_masked':
            by_track[item['track_id']] = item['raw_element']
    hypotheses = []
    for track_id, raw in by_track.items():
        hypotheses.append({'track_id': track_id, 'status': 'provisional_visibility_disputed',
                           'scores': [{'id': row['id'], 'score': row['score']} for row in raw['scores']],
                           'evidence': 'Visibility and visual evidence require independent review.',
                           'usable_for_decision': False})
    withheld = []
    for row in safe['report']['results']:
        withheld.append(copy.deepcopy(row))
        row.update(score=None, evidence='Criterion evidence requires independent review.', action='')
    safe['status'] = 'review_required'
    decision = decide_adjudicated(contract=contract, adjudication=safe)
    assert decision['decision'] == 'review'
    return {'kind': 'visual_resolution/v1', 'report': safe['report'], 'decision': decision,
            'provisional_elements': hypotheses, 'withheld_criteria': withheld,
            'guarded_source': guarded, 'auto_act_allowed': False,
            'limitation': 'Hypotheses can be wrong; independent review is required and criterion coverage is reduced.'}
