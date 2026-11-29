"""Propagate visual adjudication reservations into scoring decisions."""
from __future__ import annotations
from typing import Any
from .screenshot_scoring import decide


def decide_adjudicated(*, contract: dict[str, Any], adjudication: dict[str, Any]) -> dict[str, Any]:
    if (not isinstance(adjudication, dict) or adjudication.get('kind') != 'visibility_adjudication/v2'
            or adjudication.get('status') not in ('review_required', 'no_reservations')
            or adjudication.get('auto_act_allowed') is not False
            or not isinstance(adjudication.get('reservations'), list)
            or not isinstance(adjudication.get('prior_gate'), dict)
            or not isinstance(adjudication['prior_gate'].get('overrides'), list)):
        raise ValueError('invalid visibility adjudication')
    base = decide(contract=contract, current=adjudication['report'])
    unresolved = (adjudication['status'] == 'review_required' or bool(adjudication['reservations'])
                  or bool(adjudication['prior_gate']['overrides']))
    return {'decision': 'review' if unresolved else base['decision'],
            'reason': 'visual_audit_reservations' if unresolved else base['reason'],
            'base_decision': base, 'reservations': adjudication['reservations'],
            'auto_act_allowed': False}
