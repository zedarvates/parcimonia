"""Exercise the packaged candidate over the MCP stdio transport."""
import json
import subprocess
import sys
from pathlib import Path

from tiberium_ai.verification import hash_input

SERVER = Path(__file__).resolve().parents[1] / 'plugins/parcimonia-local/server.py'


def call(args):
    messages = [
        {'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-06-18','capabilities':{},'clientInfo':{'name':'test','version':'1'}}},
        {'jsonrpc':'2.0','method':'notifications/initialized'},
        {'jsonrpc':'2.0','id':2,'method':'tools/list'},
        {'jsonrpc':'2.0','id':3,'method':'tools/call','params':{'name':'parcimonia_local_screenshot_progress','arguments':args}},
    ]
    proc = subprocess.run([sys.executable, '-I', '-B', str(SERVER)], input=''.join(json.dumps(x)+'\n' for x in messages), text=True, capture_output=True, timeout=20, check=True)
    init, catalog, result = [json.loads(x) for x in proc.stdout.splitlines()]
    assert any(x['name'] == 'parcimonia_local_screenshot_progress' for x in catalog['result']['tools'])
    return result['result']


def test_mcp_reviews_supplied_scores_without_auto_execution():
    contract={'objective':'realistic','style':'natural','criteria':[
        {'id':'global','scope':'global','question':'whole image','threshold':80},
        {'id':'shape','scope':'element','question':'shape','threshold':75}]}
    def row(key): return {'id':key,'score':90,'evidence':'visible','action':''}
    report={'kind':'screenshot_scoring/v1','contract_hash':hash_input(contract),'screenshot_sha256':'a'*64,
        'reference_sha256':None,'evaluator_id':'fixture','evaluator_version':'1','status':'evaluated',
        'results':[row('global'),row('shape')], 'elements':[{'name':'wall','region':'left','observation':'wall','scores':[row('shape')]}]}
    result=call({'contract':contract,'current':report})['structuredContent']
    assert result['decision']['reason'] == 'independent_review_required'
    assert result['auto_act_allowed'] is False
    review={'image_sha256':'a'*64,'report_hash':hash_input(report),'reviewer':'reviewer','annotation':'defect','contradicts_model':True,'evidence':'visible defect'}
    out=call({'contract':contract,'current':report,'independent_review':review})['structuredContent']['decision']
    assert out['reason']=='independent_review_conflict_or_uncertainty'
    assert len(out['progress'])==3 and out['tracking']['elements'][0]['name']=='wall'
    review['report_hash']='b'*64
    assert call({'contract':contract,'current':report,'independent_review':review})['isError'] is True
    old={**report,'screenshot_sha256':'b'*64}
    old_review={'image_sha256':'b'*64,'report_hash':hash_input(old),'reviewer':'reviewer',
                'annotation':'uncertain','contradicts_model':False,'evidence':'occluded'}
    result=call({'contract':contract,'current':report,'previous':old,
                 'previous_independent_review':old_review})['structuredContent']['decision']
    assert result['decision']=='review'
    assert result['progress_reservations']==['previous_review_conflict_or_uncertainty']
    assert result['progress'][-1]['delta']==0
