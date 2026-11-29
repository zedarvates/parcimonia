"""Experimental adjudication of visibility and unsupported criterion claims.

The supplied second observation is evidence, not an authenticated visual fact.
No model calls or side effects are performed here.
"""
from __future__ import annotations

import copy
from typing import Any

from .screenshot_scoring import _contract, _text, _validate_evaluated_report
from .verification import hash_input
from .visibility_scoring import gate_visibility


def adjudicate(*, contract: dict[str, Any], report: dict[str, Any],
               visibility: dict[str, Any], audit: dict[str, Any]) -> dict[str, Any]:
    """Cross-check visibility; quarantine unsubstantiated criterion conclusions.

    A second visible observation can recover a previously masked score, but a
    disagreement remains a review reservation and is never proof of visibility.
    The claim audit is fallible and scoped to the exact original report.
    """
    _contract(contract)
    first = gate_visibility(contract=contract, report=report, visibility=visibility)
    keys = {'kind', 'contract_hash', 'image_sha256', 'source_report_hash',
            'evaluator_id', 'evaluator_version', 'elements', 'criteria'}
    if not isinstance(audit, dict) or set(audit) != keys or audit['kind'] != 'visual_audit/v1':
        raise ValueError('invalid visual audit')
    if (audit['contract_hash'] != hash_input(contract)
            or audit['image_sha256'] != report['screenshot_sha256']
            or audit['source_report_hash'] != hash_input(report)):
        raise ValueError('audit does not match contract, image and source report')
    _text(audit['evaluator_id'], 'audit evaluator id')
    _text(audit['evaluator_version'], 'audit evaluator version')
    def inventory(rows, expected, key, value_key, allowed):
        if not isinstance(rows, list) or len(rows) != len(expected):
            raise ValueError('incomplete audit inventory')
        result = {}
        for row in rows:
            if not isinstance(row, dict) or set(row) != {key, value_key, 'evidence'}:
                raise ValueError('invalid audit entry')
            ident = row[key]
            if not isinstance(ident, str) or ident not in expected or ident in result or row[value_key] not in allowed:
                raise ValueError('invalid audit identity or state')
            _text(row['evidence'], 'audit evidence')
            result[ident] = row
        return result
    tracks = {x['id'] for x in contract['tracked_elements']}
    criteria = {x['id'] for x in contract['criteria']}
    second = inventory(audit['elements'], tracks, 'track_id', 'visibility', {'visible', 'not_visible', 'uncertain'})
    claims = inventory(audit['criteria'], criteria, 'criterion_id', 'support', {'supported', 'unsupported', 'uncertain'})
    prior = {x['track_id']: x for x in visibility['elements']}
    effective = copy.deepcopy(first['report'])
    original = {x['track_id']: x for x in report['elements']}
    reservations = []
    for index, element in enumerate(effective['elements']):
        ident = element['track_id']; before = prior[ident]['visibility']; after = second[ident]['visibility']
        if before != after:
            reservations.append({'type': 'visibility_disagreement', 'track_id': ident,
                                 'first': before, 'second': after, 'evidence': second[ident]['evidence']})
        # A specific second observation can rescue a visible target; the original
        # score remains provisional and the disagreement still requires review.
        if after == 'visible':
            effective['elements'][index] = copy.deepcopy(original[ident])
        elif before == 'visible':
            raw = copy.deepcopy(element)
            for score in element['scores']:
                score.update(score=None, evidence=second[ident]['evidence'], action='')
            element.update(observation=second[ident]['evidence'], region='not_identified')
            reservations.append({'type': 'visibility_masked', 'track_id': ident, 'raw_element': raw})
    for row in effective['results']:
        verdict = claims[row['id']]
        if verdict['support'] != 'supported':
            raw = copy.deepcopy(row)
            row.update(score=None, evidence='Criterion claim requires visual review: ' + verdict['evidence'], action='')
            reservations.append({'type': 'criterion_claim_unverified', 'criterion_id': row['id'],
                                 'support': verdict['support'], 'raw_result': raw})
    _validate_evaluated_report(contract, effective)
    return {'kind': 'visibility_adjudication/v2', 'status': 'review_required' if reservations or first['overrides'] else 'no_reservations',
            'report': effective, 'prior_gate': first, 'reservations': reservations,
            'source_report_hash': hash_input(report), 'audit_hash': hash_input(audit),
            'auto_act_allowed': False,
            'limitation': 'Both visual observations and claim verdicts may be wrong; preserved scores are provisional.'}
