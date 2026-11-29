"""Generate synthetic reference cases against the existing local Python engine."""
import json
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))
from tiberium_ai.contracts import Task, CandidateRoute
from tiberium_ai.router import ShadowRouter
from tiberium_ai.agent_recipes.core import DecisionSession
from tiberium_ai.agent_recipes.recipes import compact_context, trace_requirements, triage_review
from tiberium_ai.agent_recipes.benchmark import compare_pipelines

cases = []
def add(tool, inputs, expected, fields=None):
    cases.append(dict(tool=tool, input=inputs, expected=expected, fields=fields))

routes = [
    [{"route_id":"rule", "confidence":.96, "estimated_cost":.001}, {"route_id":"llm", "confidence":.99, "estimated_cost":.15}],
    [{"route_id":"unknown", "confidence":.99, "estimated_cost":None}, {"route_id":"known", "confidence":.91, "estimated_cost":.2}],
    [{"route_id":"b", "confidence":.96, "estimated_cost":None}, {"route_id":"a", "confidence":.96, "estimated_cost":None}],
    [{"route_id":"b", "confidence":.96, "estimated_cost":.1}, {"route_id":"a", "confidence":.96, "estimated_cost":.1}],
    [{"route_id":"bad", "confidence":.2, "estimated_cost":0}],
    [{"route_id":"a", "confidence":1, "estimated_cost":0}],
    [],
    [{"route_id":"duplicate", "confidence":1, "estimated_cost":0}, {"route_id":"duplicate", "confidence":1, "estimated_cost":0}],
    [{"route_id":" spaced ", "confidence":1, "estimated_cost":0}],
]
for candidates in routes:
    for risk in ("low", "high"):
        task = Task("parity", "structure", {}, risk_class=risk)
        result = ShadowRouter().propose(task, [CandidateRoute(capability_ids=(), **c) for c in candidates])
        add("parcimonia_route", dict(task={"task_id":"parity", "risk_class":risk}, candidates=candidates, cost_unit="USD"),
            {k:v for k,v in asdict(result).items() if k in ("task_id","selected_route_id","abstained")},
            ["task_id","selected_route_id","abstained"])

blocks = [{"id":"goal","kind":"goal","text":"Préserver 🐱 les instructions."}, {"id":"note","kind":"note","text":"Texte incertain\nconservé.","protected":False}]
for target in (1, 30, 20000):
    inputs = dict(query="reprendre", blocks=blocks, target_chars=target)
    add("parcimonia_context", inputs, compact_context(blocks, DecisionSession(), query=inputs["query"], target_chars=target).data)

reqs = [{"id":"R1", "text":"Refuser une entrée vide"}, {"id":"R2", "text":"Préserver le but"}]
tests = [{"id":"T1","requirement_ids":["R1"],"source":"assert not validate('') # é 🐱","result":"not_run","execution_ref":None}]
add("parcimonia_requirements", dict(requirements=reqs, tests=tests), trace_requirements(reqs, tests, DecisionSession()).data)
for path in ("auth.py", "db.sql", "src/parser.py"):
    changes = [{"path":path,"diff":"-before\n+after"}]
    result = triage_review(changes, DecisionSession()).to_dict()
    add("parcimonia_review", dict(changes=changes), result["data"])

for cost in (None, 0, .05):
    for verified in (False, True):
        for same_input in (False, True):
            baseline = dict(case_id="parity",input_hash="hash",currency="USD",verified=True,total_cost=.1,latency_ms=800)
            candidate = dict(case_id="parity",input_hash="hash" if same_input else "different",currency="USD",verified=verified,total_cost=cost,latency_ms=400)
            result=compare_pipelines(baseline,candidate)
            add("parcimonia_compare",dict(baseline=baseline,candidate=candidate),result,list(result))

destination = Path(__file__).resolve().parents[1] / "tests" / "python-parity.json"
destination.parent.mkdir(exist_ok=True)
destination.write_text(json.dumps(cases, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"Generated {len(cases)} synthetic Python reference cases")
