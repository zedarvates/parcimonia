"""Keep disputed restorations provisional until independently reviewed."""
import copy
from typing import Any
from .visibility_decision_v2 import decide_adjudicated


def hold_disputed_restorations(*, contract: dict[str, Any], adjudication: dict[str, Any]) -> dict[str, Any]:
    # Validate the input and compute the original decision before modifying a copy.
    original_decision = decide_adjudicated(contract=contract, adjudication=adjudication)
    result = copy.deepcopy(adjudication)
    prior = {row['track_id']: row for row in result['prior_gate']['report']['elements']}
    disputes = {row['track_id'] for row in result['reservations']
                if row.get('type') == 'visibility_disagreement'
                and row.get('first') in ('not_visible', 'uncertain') and row.get('second') == 'visible'}
    alternatives = []
    for index, row in enumerate(result['report']['elements']):
        if row['track_id'] in disputes:
            alternatives.append({'track_id': row['track_id'], 'provisional_visible_element': copy.deepcopy(row)})
            result['report']['elements'][index] = copy.deepcopy(prior[row['track_id']])
    result['status'] = 'review_required' if alternatives else result['status']
    return {'kind':'conservative_visibility/v1', 'adjudication': result,
            'decision': decide_adjudicated(contract=contract, adjudication=result),
            'provisional_restorations': alternatives, 'previous_decision': original_decision,
            'auto_act_allowed': False,
            'limitation': 'A disputed visible element may remain unscored until independent review.'}
