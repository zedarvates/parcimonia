"""Explicit local vision run: python examples/screenshot_scoring_demo.py SCREENSHOT MODEL [REFERENCE]."""
import json
from pathlib import Path
import sys

from tiberium_ai.local_chat import chat_completion
from tiberium_ai.screenshot_scoring import decide, evaluate_screenshot

contract = {"objective": "Rendu de jeu photoréaliste", "style": "Réaliste naturel",
            "criteria": [
                {"id": "global", "scope": "global", "question": "Le rendu global paraît-il photoréaliste ?", "threshold": 80},
                {"id": "element", "scope": "element", "question": "Cet élément visible paraît-il photoréaliste ?", "threshold": 75},
            ]}

if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        raise SystemExit(__doc__)
    model = sys.argv[2]
    report = evaluate_screenshot(contract=contract, screenshot=Path(sys.argv[1]).read_bytes(),
        reference=Path(sys.argv[3]).read_bytes() if len(sys.argv) == 4 else None,
        evaluator_id=model, evaluator_version="caller-declared",
        vision=lambda messages: chat_completion(model=model, messages=messages,
            request_schema_version=2, max_tokens=2048))
    print(json.dumps({"contract": contract, "report": report, "decision": decide(contract=contract, current=report)}, ensure_ascii=False, indent=2))
