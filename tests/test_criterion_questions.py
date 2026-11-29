import copy
import pytest
from tiberium_ai.criterion_questions import build_cards
from tiberium_ai.verification import hash_input

CONTRACT={'objective':'Jeu réaliste sans publicités','style':'Marais naturel','criteria':[
 {'id':'global','scope':'global','question':'La scène paraît-elle naturelle, sans brouillard bleu ?','threshold':80},
 {'id':'material','scope':'element','question':'La matière paraît-elle naturelle ?','threshold':75}]}
def row(key,scope,score,**extra):
 return {'id':key,'scope':scope,'score':score,'threshold':80 if scope=='global' else 75,
         'met':None if score is None else score >= (80 if scope=='global' else 75),
         'previous':None,'delta':None,'evidence':'observation déclarée','action':'',**extra}
DECISION={'decision':'review','reason':'independent_review_conflict_or_uncertainty','progress':[
 row('global','global',60),row('material','element',None,element='mare centrale',track_id='water',region='centre')]}
SOURCE={'kind':'screenshot_scoring/v1','status':'evaluated','contract_hash':hash_input(CONTRACT),
 'screenshot_sha256':'a'*64,'reference_sha256':None,'evaluator_id':'fixture','evaluator_version':'1',
 'results':[{'id':'global','score':60,'evidence':'observation déclarée','action':''},
            {'id':'material','score':None,'evidence':'observation déclarée','action':''}],
 'elements':[{'track_id':'water','name':'mare centrale','region':'centre','observation':'eau',
              'scores':[{'id':'material','score':None,'evidence':'observation déclarée','action':''}]}]}
CONTRACT['tracked_elements']=[{'id':'water','description':'mare centrale'}]
SOURCE['contract_hash']=hash_input(CONTRACT)
DECISION['progress'].insert(1,row('material','element',None))

def cards(**kwargs):
 return build_cards(source_report=SOURCE,**kwargs)

def test_variants_preserve_exact_subject_criterion_and_unknown():
 a=cards(contract=CONTRACT,decision=DECISION,iteration=1)
 b=cards(contract=CONTRACT,decision=DECISION,iteration=2)
 assert a['objective']==CONTRACT['objective'] and a['style']==CONTRACT['style']
 assert CONTRACT['criteria'][0]['question'] in a['cards'][0]['question']
 assert CONTRACT['criteria'][0]['question'] in b['cards'][0]['question']
 assert a['cards'][0]['question'] != b['cards'][0]['question']
 assert a['cards'][2]['subject']=='mare centrale' and a['cards'][2]['status']=='unknown'
 assert a['cards'][2]['answer']['score'] is None and a['cards'][2]['answer']['met'] is None
 assert a['cards'][0]['status']=='review_required' and a['auto_act_allowed'] is False
 assert a['decision_hash']==hash_input(DECISION)

def test_budget_reports_omitted_and_rejects_mismatch():
 assert cards(contract=CONTRACT,decision=DECISION,iteration=1,max_questions=1)['omitted_count']==2
 bad=copy.deepcopy(DECISION);bad['progress'][0]['threshold']=1
 with pytest.raises(ValueError):cards(contract=CONTRACT,decision=bad,iteration=1)
 bad=copy.deepcopy(DECISION);bad['progress'][0]['met']=True
 with pytest.raises(ValueError):cards(contract=CONTRACT,decision=bad,iteration=1)
 bad=copy.deepcopy(DECISION);bad['progress'][0]['score']=float('nan')
 with pytest.raises(ValueError):cards(contract=CONTRACT,decision=bad,iteration=1)
 bad=copy.deepcopy(DECISION);bad['decision']='continue';bad['progress_reservations']=['previous_review_conflict_or_uncertainty']
 with pytest.raises(ValueError):cards(contract=CONTRACT,decision=bad,iteration=1)
 other=copy.deepcopy(CONTRACT);other['objective']='Autre objectif'
 with pytest.raises(ValueError):cards(contract=other,decision=DECISION,iteration=1)
 bad=copy.deepcopy(DECISION);bad['progress'][0]['evidence']='preuve inventée'
 with pytest.raises(ValueError):cards(contract=CONTRACT,decision=bad,iteration=1)
