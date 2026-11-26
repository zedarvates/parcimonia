"""Review image-bound typed proposals with the existing Reflex contract."""

from __future__ import annotations

from dataclasses import asdict
from hashlib import sha256
from typing import Sequence

from .decision_adapter import _question_payload
from .decision_json import canonical_json
from .local_vision_reply import read_vision_reply
from .reflex import InjectedReflexBackend, ReflexEngine, ReflexKind, ReflexQuestion


SCHEMA = "parcimonia.vision-decisions/v1"


def vision_questions_sha256(questions: Sequence[ReflexQuestion]) -> str:
    if not isinstance(questions, (list, tuple)) or not 1 <= len(questions) <= 20:
        raise ValueError("Expected 1 to 20 typed vision questions.")
    if any(not isinstance(question, ReflexQuestion) for question in questions):
        raise ValueError("Vision questions must be ReflexQuestion objects.")
    if len({item.name for item in questions}) != len(questions):
        raise ValueError("Vision questions must have unique names.")
    contract = [{**_question_payload(question), "option_keys": question.option_keys} for question in questions]
    return sha256(canonical_json(contract).encode("utf-8")).hexdigest()


def review_vision_decisions(request: dict, completion: dict, *, questions: Sequence[ReflexQuestion],
                            image_index: int = 0) -> dict:
    """Review a bounded all-or-uncertain proposal from the local vision worker."""
    fingerprint = vision_questions_sha256(questions)
    image, proposal, reason = read_vision_reply(request, completion, image_index, max_chars=32768)
    report = {"schema": "parcimonia.vision-decision-review/v1", "image_index": image_index,
              "image_sha256": image["sha256"], "questions_sha256": fingerprint,
              "request_sha256": image["request_sha256"],
              "answers": None, "uncalibrated": True, "auto_act_allowed": False}
    if reason is not None:
        status = "unknown" if reason in ("completion_unavailable", "request_binding_missing") else "invalid"
        return {**report, "status": status, "reason": reason}
    fields = {"schema", "image_index", "questions_sha256", "answers"}
    invalid = {**report, "status": "invalid", "reason": "invalid_typed_proposal"}
    if (set(proposal) != fields or proposal["schema"] != SCHEMA
            or type(proposal["image_index"]) is not int or proposal["image_index"] != image_index
            or proposal["questions_sha256"] != fingerprint):
        return invalid
    answers = proposal["answers"]
    if answers is None:
        return {**report, "status": "uncertain", "reason": "model_reported_uncertainty"}
    if not isinstance(answers, dict) or set(answers) != {question.name for question in questions}:
        return invalid
    for question in questions:
        answer = answers[question.name]
        required = {"probabilities", question.kind.value}
        if not isinstance(answer, dict) or not required <= answer.keys() <= required | {"confidence"}:
            return invalid
    engine = ReflexEngine(InjectedReflexBackend(answers=answers, latin_only=False))
    try:
        batch = engine.evaluate({"image_sha256": image["sha256"]}, questions)
    except (TypeError, ValueError):
        return invalid
    if any(answer.kind == ReflexKind.NOUL and abs(answer.noul - answer.probabilities["true"]) > 1e-6
           for answer in batch.answers):
        return invalid
    return {**report, "status": "needs_review", "reason": "model_proposed_decisions",
            "answers": {answer.name: asdict(answer) for answer in batch.answers}}
