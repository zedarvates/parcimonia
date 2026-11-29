"""Deterministic verifiers that recompute a claimed decision.

Split out of the decision_adapter monolith. Each verifier recomposes the
decision from its recorded inputs instead of trusting the caller's claim:
two-stage, scored, and the schema conformance of a recorded response.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..reflex import (
    InjectedReflexBackend,
    ReflexEngine,
    ReflexKind,
    ReflexQuestion,
)
from ..verification import VerifierRegistry
from ._shared import (
    DECISION_VERIFIER_ID,
    DECISION_VERIFIER_VERSION,
    REQUEST_SCHEMA_VERSION,
    SCHEMA_VERIFIER_ID,
    SCHEMA_VERIFIER_VERSION,
    SCORED_VERIFIER_ID,
    SCORED_VERIFIER_VERSION,
    _question_from_record,
)
from .core import DecisionRecord, DecisionRequest
from .scored import compose_scored, plan_scored_stages
from .two_stage import compose_two_stage, plan_two_stage


def two_stage_verifier(payload: Any) -> bool:
    """Accept a claimed decision only if recomposition reproduces it.

    A malformed payload raises, which the verifier registry reports as an
    abstention. A well-formed payload whose recomposition is undetermined, or
    whose claim disagrees with it, is rejected.
    """
    if not isinstance(payload, Mapping) or set(payload) != {
        "question",
        "max_stage_options",
        "choices",
        "claimed_winner",
    }:
        raise ValueError(
            "payload must contain exactly question, max_stage_options, choices "
            "and claimed_winner."
        )
    question = _question_from_record(payload["question"])
    plan = plan_two_stage(question, max_stage_options=payload["max_stage_options"])
    try:
        decision = compose_two_stage(question, plan, payload["choices"])
    except ValueError:
        # The payload is well formed and the claim contradicts it: that is a
        # rejection, not a reason to abstain.
        return False
    if not decision.determined:
        return False
    return decision.winner == payload["claimed_winner"]


def register_decision_verifiers(registry: VerifierRegistry) -> None:
    """Register the deterministic recomposition verifier under its identity."""
    if not isinstance(registry, VerifierRegistry):
        raise TypeError("registry must be a VerifierRegistry instance.")
    registry.register(DECISION_VERIFIER_ID, DECISION_VERIFIER_VERSION, two_stage_verifier)
    registry.register(SCORED_VERIFIER_ID, SCORED_VERIFIER_VERSION, scored_verifier)
    registry.register(SCHEMA_VERIFIER_ID, SCHEMA_VERIFIER_VERSION, schema_verifier)


def scored_verifier(payload: Any) -> bool:
    """Accept a claimed choice only if the recorded scores still support it.

    The payload is well formed by construction, so a claim that is outside the
    declared options, or outside the finalists recomputed from the recorded
    scores, is rejected. Only a structurally invalid payload raises.
    """
    expected = {
        "question",
        "finalists",
        "max_questions_per_call",
        "scores",
        "claimed_winner",
    }
    if not isinstance(payload, Mapping) or set(payload) != expected:
        raise ValueError(f"payload must contain exactly {sorted(expected)}.")
    question = _question_from_record(payload["question"])
    plan = plan_scored_stages(
        question,
        finalists=payload["finalists"],
        max_questions_per_call=payload["max_questions_per_call"],
    )
    claimed_winner = payload["claimed_winner"]
    if claimed_winner is not None and not isinstance(claimed_winner, str):
        raise ValueError("claimed_winner must be a string or null.")
    try:
        decision = compose_scored(question, plan, payload["scores"], claimed_winner)
    except ValueError:
        return False
    return decision.determined


_REQUEST_PAYLOAD_FIELDS = frozenset(
    {"schema_version", "request_id", "state", "state_age_ms", "questions", "backend"}
)


def _reflex_question_from_payload(item: Any) -> ReflexQuestion:
    if not isinstance(item, Mapping) or set(item) != {
        "name",
        "kind",
        "instructions",
        "criteria",
    }:
        raise ValueError(
            "a recorded question must contain exactly name, kind, instructions "
            "and criteria."
        )
    kind = item["kind"]
    if not isinstance(kind, str):
        raise ValueError("a recorded question kind must be a string.")
    try:
        reflex_kind = ReflexKind(kind)
    except ValueError as exc:
        raise ValueError(f"unknown question kind {kind!r}.") from exc
    return ReflexQuestion(
        name=item["name"],
        kind=reflex_kind,
        instructions=item["instructions"],
        criteria=item["criteria"],
    )


def _request_from_payload(payload: Any) -> DecisionRequest:
    """Rebuild a request from the envelope a backend received.

    The budget is not part of that envelope, so a rebuilt request carries none:
    it answers shape and identity questions, not admissibility ones.
    """
    if not isinstance(payload, Mapping) or set(payload) != _REQUEST_PAYLOAD_FIELDS:
        raise ValueError(
            f"request must contain exactly {sorted(_REQUEST_PAYLOAD_FIELDS)}."
        )
    if payload["schema_version"] != REQUEST_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported request schema_version; expected {REQUEST_SCHEMA_VERSION}."
        )
    raw_questions = payload["questions"]
    if not isinstance(raw_questions, list) or not raw_questions:
        raise ValueError("request.questions must be a non-empty list.")
    backend = payload["backend"]
    backend_id = None
    backend_version = None
    if backend is not None:
        if not isinstance(backend, Mapping) or set(backend) != {
            "backend_id",
            "backend_version",
        }:
            raise ValueError(
                "request.backend must carry exactly backend_id and backend_version."
            )
        backend_id = backend["backend_id"]
        backend_version = backend["backend_version"]
    return DecisionRequest(
        request_id=payload["request_id"],
        state=payload["state"],
        questions=tuple(_reflex_question_from_payload(item) for item in raw_questions),
        state_age_ms=payload["state_age_ms"],
        backend_id=backend_id,
        backend_version=backend_version,
    )


def schema_verifier(payload: Any) -> bool:
    """Accept a recorded response only if it fits the request it answers.

    This is conformance, not correctness: a well-typed answer can still be the
    wrong answer, which is a calibration failure rather than a schema one. A
    structurally invalid payload raises. A response that misses an answer,
    carries an extra one, or breaks the declared shape is rejected.
    """
    if not isinstance(payload, Mapping) or set(payload) != {"request", "answers"}:
        raise ValueError("payload must contain exactly request and answers.")
    request = _request_from_payload(payload["request"])
    answers = payload["answers"]
    if not isinstance(answers, Mapping):
        raise ValueError("answers must be a mapping of question name to answer.")
    if set(answers) != {question.name for question in request.questions}:
        return False
    engine = ReflexEngine(
        InjectedReflexBackend(
            answers={
                str(name): dict(answer)
                for name, answer in answers.items()
                if isinstance(answer, Mapping)
            },
            latin_only=False,
        )
    )
    try:
        engine.evaluate(request.state, list(request.questions))
    except (KeyError, TypeError, ValueError):
        return False
    return True


def schema_payload(request: DecisionRequest, record: DecisionRecord) -> dict[str, Any]:
    """Build the payload the schema verifier expects."""
    if not isinstance(request, DecisionRequest):
        raise TypeError("request must be a DecisionRequest instance.")
    if not isinstance(record, DecisionRecord):
        raise TypeError("record must be a DecisionRecord instance.")
    return {
        "request": request.to_payload(),
        "answers": {str(name): dict(answer) for name, answer in record.answers.items()},
    }
