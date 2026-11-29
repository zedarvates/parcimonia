"""Apply an externally supplied independent visual observation as provisional evidence."""
from __future__ import annotations
import copy
from typing import Any
from .screenshot_scoring import _contract, _text, _validate_evaluated_report, decide
from .verification import hash_input


def apply_observation(*, contract: dict[str, Any], resolution: dict[str, Any], observation: dict[str, Any]) -> dict[str, Any]:
    """Replace image scores with a separate observer's own evidence and scores.

    Caller must establish observer independence: an identifier and hashes bind
    provenance but do not authenticate it. No result authorizes execution.
    """
    _contract(contract)
    if not isinstance(resolution,dict) or resolution.get('kind')!='visual_resolution/v1' or resolution.get('auto_act_allowed') is not False:
        raise ValueError('invalid source resolution')
    report=resolution['report']; _validate_evaluated_report(contract,report)
    required={'kind','contract_hash','image_sha256','resolution_hash','observer_id','observer_version','elements','criteria'}
    if not isinstance(observation,dict) or set(observation)!=required or observation['kind']!='independent_visual_observation/v1':
        raise ValueError('invalid observation')
    if (observation['contract_hash']!=hash_input(contract) or observation['image_sha256']!=report['screenshot_sha256']
            or observation['resolution_hash']!=hash_input(resolution)):
        raise ValueError('observation does not match source')
    _text(observation['observer_id'],'observer id');_text(observation['observer_version'],'observer version')
    if observation['observer_id']==report['evaluator_id']:
        raise ValueError('observer must be distinct from evaluator')
    tracks={x['id'] for x in contract.get('tracked_elements',[])};criteria={x['id'] for x in contract['criteria']}
    def index(rows, ids, key, keys):
        if not isinstance(rows,list) or len(rows)!=len(ids): raise ValueError('incomplete observation')
        result={}
        for row in rows:
            if not isinstance(row,dict) or set(row)!=keys or not isinstance(row[key],str) or row[key] not in ids or row[key] in result:
                raise ValueError('invalid observation identity')
            result[row[key]]=row
        return result
    elements=index(observation['elements'],tracks,'track_id',{'track_id','visibility','observation','region','scores'})
    global_rows=index(observation['criteria'],criteria,'id',{'id','score','evidence','action'})
    out=copy.deepcopy(report)
    for row in out['elements']:
        observed=elements[row['track_id']]
        if observed['visibility'] not in ('visible','not_visible','uncertain'):raise ValueError('invalid visibility')
        _text(observed['observation'],'observation');_text(observed['region'],'region')
        scores=observed['scores']
        if not isinstance(scores,list) or {s.get('id') for s in scores if isinstance(s,dict)}!={s['id'] for s in row['scores']} or len(scores)!=len(row['scores']):
            raise ValueError('invalid element scores')
        if observed['visibility']!='visible' and any(s.get('score') is not None for s in scores):
            raise ValueError('unseen or uncertain element must not have a score')
        row.update(observation=observed['observation'],region=observed['region'],scores=copy.deepcopy(scores))
    out['results']=[copy.deepcopy(global_rows[row['id']]) for row in out['results']]
    # The materialized scores are the observer's, not the source evaluator's.
    # The original evaluator remains available through the source resolution.
    out['evaluator_id']=observation['observer_id']
    out['evaluator_version']=observation['observer_version']
    _validate_evaluated_report(contract,out)
    base=decide(contract=contract,current=out)
    return {'kind':'independent_visual_review/v1','report':out,'decision':{'decision':'review','reason':'observer_attestation_requires_host_review','base_decision':base},
            'source_resolution_hash':hash_input(resolution),'observation_hash':hash_input(observation),'observation':copy.deepcopy(observation),
            'auto_act_allowed':False,'limitation':'Observer identity and independence are caller assertions; scores remain subject to review.'}
